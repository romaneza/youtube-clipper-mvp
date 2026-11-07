// Perekam window bawaan app (ScreenCaptureKit).
// Mode:
//   list   -> cetak JSON daftar window yang bisa direkam
//   record -> rekam satu window ke MP4 (fragmented, bisa dibaca saat masih merekam)
//
// Contoh:
//   window_capture list
//   window_capture record --window-id 12345 --out /path/out.mp4 --fps 30 [--no-audio] [--duration 60]

import Foundation
import AVFoundation
import ScreenCaptureKit
import AppKit
import CoreMedia
import CoreGraphics
import AudioToolbox

func emit(_ object: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: object),
          let line = String(data: data, encoding: .utf8) else { return }
    print(line)
    fflush(stdout)
}

func describe(_ error: Error) -> String {
    let ns = error as NSError
    return "\(ns.localizedDescription) (code \(ns.code))"
}

func fail(_ message: String) -> Never {
    emit(["ok": false, "error": message])
    exit(1)
}

func listWindows() -> Never {
    Task {
        do {
            let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
            var items: [[String: Any]] = []
            for window in content.windows {
                guard window.windowLayer == 0 else { continue }
                guard window.frame.width >= 200, window.frame.height >= 120 else { continue }
                let pid = window.owningApplication?.processID ?? 0
                if pid == getpid() { continue }
                items.append([
                    "id": UInt32(window.windowID),
                    "app": window.owningApplication?.applicationName ?? "",
                    "title": window.title ?? "",
                    "width": Int(window.frame.width.rounded()),
                    "height": Int(window.frame.height.rounded()),
                    "pid": Int(pid),
                ])
            }
            items.sort {
                let a = "\($0["app"] as? String ?? "") \($0["title"] as? String ?? "")".lowercased()
                let b = "\($1["app"] as? String ?? "") \($1["title"] as? String ?? "")".lowercased()
                return a < b
            }
            emit(["ok": true, "windows": items])
        } catch {
            emit(["ok": false, "error": describe(error)])
        }
        exit(0)
    }
    dispatchMain()
}

final class StopFlag {
    private let lock = NSLock()
    private var value = false
    func stop() { lock.lock(); value = true; lock.unlock() }
    var stopped: Bool { lock.lock(); defer { lock.unlock() }; return value }
}

final class Recorder: NSObject, SCStreamOutput, SCStreamDelegate {
    private let writer: AVAssetWriter
    private let videoInput: AVAssetWriterInput
    private let adaptor: AVAssetWriterInputPixelBufferAdaptor
    private let audioInput: AVAssetWriterInput?
    private let outURL: URL
    private let flags: StopFlag
    private let startedAt = Date()
    private let targetFPS: Int
    private let filter: SCContentFilter
    private let width: Int
    private let height: Int
    private var sessionStarted = false
    private var frameCount = 0
    private var startPTS: CMTime?
    private var reportedFailure = false
    private var receivedFrames = 0
    private var appendFailures = 0
    private var screenCallbacks = 0
    private var emptyBuffers = 0
    private var audioCallbacks = 0
    // Video dan audio diberi nomor frame sendiri-sendiri supaya PTS-nya linier.
    // PTS asli dari SCK tidak selalu rapi (frame video bisa datang mundur/duplikat),
    // dan PTS audio di sini pecahan dengan timescale 1e9 yang perlu dibulatkan.
    private var videoFrameIndex: Int64 = 0
    private var audioSampleBase: Int64 = 0
    private let videoTimescale: CMTimeScale = 600

    init(window: SCWindow, outURL: URL, fps: Int, audio: Bool, flags: StopFlag) throws {
        self.outURL = outURL
        self.flags = flags
        self.targetFPS = fps

        filter = SCContentFilter(desktopIndependentWindow: window)
        let scale = NSScreen.main?.backingScaleFactor ?? 2
        let sourceWidth = max(2, Int((window.frame.width * scale).rounded()))
        let sourceHeight = max(2, Int((window.frame.height * scale).rounded()))
        let downscale = min(1.0, 1920.0 / Double(sourceWidth))
        width = max(2, (Int(Double(sourceWidth) * downscale) / 2) * 2)
        height = max(2, (Int(Double(sourceHeight) * downscale) / 2) * 2)

        try? FileManager.default.removeItem(at: outURL)
        writer = try AVAssetWriter(outputURL: outURL, fileType: .mp4)

        let bitrate = min(24_000_000, max(4_000_000, Int(Double(width * height) * Double(fps) * 0.1)))
        let videoSettings: [String: Any] = [
            AVVideoCodecKey: AVVideoCodecType.h264,
            AVVideoWidthKey: width,
            AVVideoHeightKey: height,
            AVVideoCompressionPropertiesKey: [
                AVVideoAverageBitRateKey: bitrate,
            ] as [String: Any],
        ]
        videoInput = AVAssetWriterInput(mediaType: .video, outputSettings: videoSettings)
        videoInput.expectsMediaDataInRealTime = true
        adaptor = AVAssetWriterInputPixelBufferAdaptor(
            assetWriterInput: videoInput,
            sourcePixelBufferAttributes: [
                kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
                kCVPixelBufferWidthKey as String: width,
                kCVPixelBufferHeightKey as String: height,
            ]
        )
        guard writer.canAdd(videoInput) else { throw NSError(domain: "capture", code: 1, userInfo: [NSLocalizedDescriptionKey: "Tidak bisa menyiapkan encoder video."]) }
        writer.add(videoInput)

        if audio {
            let audioSettings: [String: Any] = [
                AVFormatIDKey: kAudioFormatMPEG4AAC,
                AVSampleRateKey: 48_000,
                AVNumberOfChannelsKey: 2,
                AVEncoderBitRateKey: 128_000,
            ]
            let input = AVAssetWriterInput(mediaType: .audio, outputSettings: audioSettings)
            input.expectsMediaDataInRealTime = true
            if writer.canAdd(input) {
                writer.add(input)
                audioInput = input
            } else {
                audioInput = nil
            }
        } else {
            audioInput = nil
        }

        super.init()
    }

    func start(audio: Bool) async throws {
        let configuration = SCStreamConfiguration()
        configuration.width = width
        configuration.height = height
        configuration.pixelFormat = kCVPixelFormatType_32BGRA
        configuration.minimumFrameInterval = CMTime(value: 1, timescale: CMTimeScale(targetFPS))
        configuration.queueDepth = 6
        configuration.showsCursor = true
        if audio {
            configuration.capturesAudio = true
            configuration.sampleRate = 48_000
            configuration.channelCount = 2
            configuration.excludesCurrentProcessAudio = true
        }

        let stream = SCStream(filter: filter, configuration: configuration, delegate: self)
        let queue = DispatchQueue(label: "capture.samples", qos: .userInitiated)
        try stream.addStreamOutput(self, type: .screen, sampleHandlerQueue: queue)
        if audio && audioInput != nil {
            try stream.addStreamOutput(self, type: .audio, sampleHandlerQueue: queue)
        }

        guard writer.startWriting() else {
            throw writer.error ?? NSError(domain: "capture", code: 2, userInfo: [NSLocalizedDescriptionKey: "Encoder gagal mulai."])
        }
        emit(["ok": true, "status": "recording", "width": width, "height": height, "audio": audio && audioInput != nil])

        try await stream.startCapture()

        var tick = 0
        while !flags.stopped {
            try await Task.sleep(nanoseconds: 200_000_000)
            tick += 1
            if tick % 5 != 0 { continue }
            emit([
                "ok": true,
                "status": "recording",
                "elapsed": (Date().timeIntervalSince(startedAt) * 10).rounded() / 10,
                "frames": frameCount,
                "received": receivedFrames,
                "failed": appendFailures,
                "callbacks": screenCallbacks,
                "empty": emptyBuffers,
                "audio": audioCallbacks,
            ])
        }

        try await stream.stopCapture()
        videoInput.markAsFinished()
        audioInput?.markAsFinished()
        await withCheckedContinuation { (continuation: CheckedContinuation<Void, Never>) in
            writer.finishWriting { continuation.resume() }
        }
        if writer.status == .failed {
            emit(["ok": false, "error": writer.error.map(describe) ?? "Gagal menulis file."])
            exit(1)
        }
        emit([
            "ok": true,
            "status": "stopped",
            "elapsed": (Date().timeIntervalSince(startedAt) * 10).rounded() / 10,
            "frames": frameCount,
            "file": outURL.path,
        ])
    }

    private func relativePTS(_ sampleBuffer: CMSampleBuffer) -> CMTime {
        let pts = CMSampleBufferGetPresentationTimeStamp(sampleBuffer)
        if startPTS == nil { startPTS = pts }
        guard let start = startPTS else { return .zero }
        return CMTimeSubtract(pts, start)
    }

    /// Abaikan waktu (yang tidak selalu rapi dari SCK) dan pakai nomor frame.
    private func videoTime() -> CMTime {
        let t = CMTimeMultiplyByRatio(CMTime(value: videoFrameIndex, timescale: videoTimescale), multiplier: Int32(videoTimescale), divisor: Int32(targetFPS))
        videoFrameIndex += 1
        return t
    }

    /// Audio memakai sample count sebagai waktu, dihitung dari jumlah sample itu sendiri.
    private func audioTime(frames: Int) -> CMTime {
        let t = CMTime(value: audioSampleBase, timescale: 48_000)
        audioSampleBase += Int64(frames)
        return t
    }

    private func reportAppendFailure() {
        guard !reportedFailure else { return }
        reportedFailure = true
        emit([
            "ok": false,
            "status": "append-failed",
            "writerStatus": writer.status.rawValue,
            "error": writer.error.map(describe) ?? "append ditolak",
            "frames": frameCount,
        ])
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sampleBuffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard !flags.stopped else { return }
        guard CMSampleBufferDataIsReady(sampleBuffer) else { return }

        switch type {
        case .screen:
            screenCallbacks += 1
            guard let buffer = CMSampleBufferGetImageBuffer(sampleBuffer) else { emptyBuffers += 1; return }
            receivedFrames += 1
            if !sessionStarted {
                writer.startSession(atSourceTime: .zero)
                sessionStarted = true
                emit([
                    "ok": true,
                    "status": "first-frame",
                    "bufferWidth": CVPixelBufferGetWidth(buffer),
                    "bufferHeight": CVPixelBufferGetHeight(buffer),
                    "pixelFormat": CVPixelBufferGetPixelFormatType(buffer),
                    "configuredWidth": width,
                    "configuredHeight": height,
                ])
            }
            guard adaptor.pixelBufferPool != nil else {
                reportAppendFailure()
                return
            }
            let pts = videoTime()
            if adaptor.append(buffer, withPresentationTime: pts) {
                frameCount += 1
            } else {
                appendFailures += 1
                reportAppendFailure()
            }
        case .audio:
            audioCallbacks += 1
            guard sessionStarted, let input = audioInput, input.isReadyForMoreMediaData else { return }
            let frames = CMSampleBufferGetNumSamples(sampleBuffer)
            guard frames > 0 else { return }
            var timing = CMSampleTimingInfo(
                duration: CMTime(value: Int64(frames), timescale: 48_000),
                presentationTimeStamp: audioTime(frames: frames),
                decodeTimeStamp: .invalid
            )
            var timed: CMSampleBuffer?
            let status = CMSampleBufferCreateCopyWithNewTiming(
                allocator: kCFAllocatorDefault,
                sampleBuffer: sampleBuffer,
                sampleTimingEntryCount: 1,
                sampleTimingArray: &timing,
                sampleBufferOut: &timed
            )
            if status == noErr, let output = timed {
                input.append(output)
            }
        default:
            break
        }
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        emit(["ok": false, "error": describe(error)])
        flags.stop()
    }
}

func record(windowID: UInt32, outPath: String, fps: Int, audio: Bool, duration: Double?, flags: StopFlag) -> Never {
    signal(SIGINT, SIG_IGN)
    signal(SIGTERM, SIG_IGN)
    let signalQueue = DispatchQueue(label: "capture.signals")
    let sigint = DispatchSource.makeSignalSource(signal: SIGINT, queue: signalQueue)
    sigint.setEventHandler { flags.stop() }
    sigint.resume()
    let sigterm = DispatchSource.makeSignalSource(signal: SIGTERM, queue: signalQueue)
    sigterm.setEventHandler { flags.stop() }
    sigterm.resume()

    Task {
        do {
            let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
            guard let window = content.windows.first(where: { UInt32($0.windowID) == windowID }) else {
                fail("Window tidak ditemukan. Mungkin sudah ditutup.")
            }
            let recorder = try Recorder(window: window, outURL: URL(fileURLWithPath: outPath), fps: fps, audio: audio, flags: flags)
            if let duration {
                Task {
                    try? await Task.sleep(nanoseconds: UInt64(duration * 1_000_000_000))
                    flags.stop()
                }
            }
            try await recorder.start(audio: audio)
        } catch {
            emit(["ok": false, "error": describe(error)])
            exit(1)
        }
        exit(0)
    }
    dispatchMain()
}

let arguments = CommandLine.arguments
let mode = arguments.count > 1 ? arguments[1] : ""

func value(_ name: String) -> String? {
    guard let index = arguments.firstIndex(of: name), index + 1 < arguments.count else { return nil }
    return arguments[index + 1]
}

switch mode {
case "list":
    listWindows()
case "record":
    guard let rawID = value("--window-id"), let windowID = UInt32(rawID), let outPath = value("--out") else {
        fail("Butuh --window-id dan --out.")
    }
    let fps = Int(value("--fps") ?? "30") ?? 30
    let duration = Double(value("--duration") ?? "")
    let audio = !arguments.contains("--no-audio")
    record(windowID: windowID, outPath: outPath, fps: max(1, min(60, fps)), audio: audio, duration: duration, flags: StopFlag())
default:
    fail("Mode tidak dikenal. Gunakan list atau record.")
}
