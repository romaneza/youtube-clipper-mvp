// Launcher MenoClipper.app
//
// Menjalankan backend (FastAPI) dan frontend (Next.js) yang ikut dibundel,
// lalu membuka UI di browser default — seperti aplikasi web lokal biasa.
// Tidak ada jendela WKWebView. Muncul ikon di menu bar untuk membuka ulang
// browser, melihat log, dan keluar (yang juga mematikan kedua server).
//
// Semua path relatif terhadap Contents/Resources, jadi .app bisa dipindah.

import AppKit
import Darwin
import ServiceManagement
import Security

let appName = "MenoClipper"
let backendPort: UInt16 = 8000
let frontendPort: UInt16 = 3000
let frontendURL = URL(string: "http://127.0.0.1:3000/")!
let backendHealthURL = URL(string: "http://127.0.0.1:8000/api/projects")!

let logDir = FileManager.default.homeDirectoryForCurrentUser
    .appendingPathComponent("Library/Logs/MenoClipper", isDirectory: true)

final class Logger {
    private let handle: FileHandle?
    private let stamp: DateFormatter
    private let lock = NSLock()

    init() {
        try? FileManager.default.createDirectory(at: logDir, withIntermediateDirectories: true)
        stamp = DateFormatter()
        stamp.dateFormat = "yyyy-MM-dd HH:mm:ss"
        let path = logDir.appendingPathComponent("app.log")
        if !FileManager.default.fileExists(atPath: path.path) {
            FileManager.default.createFile(atPath: path.path, contents: nil)
        }
        handle = try? FileHandle(forWritingTo: path)
        handle?.seekToEndOfFile()
    }

    func write(_ message: String) {
        lock.lock()
        defer { lock.unlock() }
        let line = "[\(stamp.string(from: Date()))] \(message)\n"
        if let data = line.data(using: .utf8) {
            FileHandle.standardError.write(data)
            handle?.write(data)
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate, NSMenuDelegate {
    var statusItem: NSStatusItem!
    var statusLine: NSMenuItem!
    var loginItem: NSMenuItem?
    var backend: Process?
    var frontend: Process?
    let logger = Logger()
    var starting = false
    var browserOpened = false

    // MARK: - siklus hidup

    func applicationDidFinishLaunching(_ notification: Notification) {
        buildStatusItem()
        healLoginItem()
        bootstrap()
    }

    // Tidak ada jendela, jadi app tetap hidup di menu bar sampai dikeluarkan.
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }

    func applicationWillTerminate(_ notification: Notification) {
        stopServers()
    }

    // MARK: - menu bar

    func buildStatusItem() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        statusItem.button?.title = "M"
        statusItem.button?.toolTip = appName

        let menu = NSMenu()
        statusLine = NSMenuItem(title: "Menyiapkan…", action: nil, keyEquivalent: "")
        statusLine.isEnabled = false
        menu.addItem(statusLine)
        menu.addItem(.separator())
        menu.addItem(item("Buka MenoClipper", #selector(openInBrowser), "b"))
        menu.addItem(item("Muat Ulang Server", #selector(restart), "r"))
        menu.addItem(item("Buka Folder Log", #selector(openLogs), "l"))
        menu.addItem(.separator())
        let login = item("Buka saat login", #selector(toggleLoginItem), "")
        loginItem = login
        menu.addItem(login)
        menu.addItem(.separator())
        menu.addItem(item("Keluar \(appName)", #selector(quit), "q"))
        menu.delegate = self
        statusItem.menu = menu
    }

    // Status "Buka saat login" dibaca dari sistem setiap menu dibuka,
    // karena pengguna juga bisa mengubahnya di System Settings → Login Items.
    func menuWillOpen(_ menu: NSMenu) {
        loginItem?.state = loginItemEnabled() ? .on : .off
    }

    func loginItemEnabled() -> Bool {
        if #available(macOS 13.0, *) {
            return SMAppService.mainApp.status == .enabled
        }
        return false
    }

    // Sistem mencatat login item berdasarkan hash build. Setiap build baru
    // membuat catatan lama tidak berlaku, jadi kalau pengguna pernah mengaktifkan
    // "Buka saat login", daftarkan ulang otomatis untuk build yang sedang jalan.
    // Pilihan yang dimatikan dari System Settings tidak diaktifkan paksa, karena
    // hash build tidak berubah saat pengguna mematikkannya.
    func healLoginItem() {
        guard #available(macOS 13.0, *) else { return }
        let defaults = UserDefaults.standard
        let hash = currentCodeHash()
        let stored = defaults.string(forKey: "LoginItemCodeHash") ?? ""
        let desired = defaults.bool(forKey: "LoginItemDesired")

        if desired && !hash.isEmpty && hash != stored && SMAppService.mainApp.status != .enabled {
            do {
                try SMAppService.mainApp.register()
                logger.write("Buka saat login: didaftarkan ulang untuk build baru")
            } catch {
                logger.write("Gagal mendaftarkan ulang Buka saat login: \(error.localizedDescription)")
            }
        }
        defaults.set(hash, forKey: "LoginItemCodeHash")
    }

    func currentCodeHash() -> String {
        var code: SecCode?
        guard SecCodeCopySelf([], &code) == errSecSuccess, let code = code else { return "" }
        var staticCode: SecStaticCode?
        guard SecCodeCopyStaticCode(code, [], &staticCode) == errSecSuccess,
              let staticCode = staticCode else { return "" }
        var info: CFDictionary?
        guard SecCodeCopySigningInformation(
            staticCode,
            SecCSFlags(rawValue: kSecCSSigningInformation),
            &info
        ) == errSecSuccess, let dict = info as? [String: Any],
              let unique = dict[kSecCodeInfoUnique as String] as? Data else { return "" }
        return unique.map { String(format: "%02x", $0) }.joined()
    }

    @objc func toggleLoginItem() {
        guard #available(macOS 13.0, *) else { return }
        do {
            if SMAppService.mainApp.status == .enabled {
                try SMAppService.mainApp.unregister()
                UserDefaults.standard.set(false, forKey: "LoginItemDesired")
                logger.write("Buka saat login: nonaktif")
            } else {
                try SMAppService.mainApp.register()
                UserDefaults.standard.set(true, forKey: "LoginItemDesired")
                logger.write("Buka saat login: aktif")
            }
            UserDefaults.standard.set(currentCodeHash(), forKey: "LoginItemCodeHash")
        } catch {
            logger.write("Gagal mengubah Buka saat login: \(error.localizedDescription)")
        }
        loginItem?.state = loginItemEnabled() ? .on : .off
    }

    func item(_ title: String, _ action: Selector, _ key: String) -> NSMenuItem {
        let entry = NSMenuItem(title: title, action: action, keyEquivalent: key)
        entry.target = self
        return entry
    }

    func setStatus(_ text: String) {
        DispatchQueue.main.async { self.statusLine?.title = text }
    }

    // MARK: - aksi menu

    @objc func openInBrowser() {
        NSWorkspace.shared.open(frontendURL)
    }

    @objc func openLogs() {
        NSWorkspace.shared.open(logDir)
    }

    @objc func restart() {
        stopServers()
        browserOpened = false
        bootstrap()
    }

    @objc func quit() {
        stopServers()
        NSApp.terminate(nil)
    }

    // MARK: - server

    func resources() -> URL {
        Bundle.main.resourceURL ?? Bundle.main.bundleURL
    }

    func resolveDataDir() -> URL {
        if let raw = ProcessInfo.processInfo.environment["MENOCLIPPER_DATA"], !raw.isEmpty {
            return URL(fileURLWithPath: raw, isDirectory: true)
        }
        if let url = Bundle.main.resourceURL?.appendingPathComponent("defaults.json"),
           let data = try? Data(contentsOf: url),
           let parsed = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
           let raw = parsed["data_dir"] as? String, !raw.isEmpty {
            let candidate = URL(fileURLWithPath: raw, isDirectory: true)
            if FileManager.default.fileExists(atPath: candidate.path) {
                return candidate
            }
        }
        return defaultSupportDir().appendingPathComponent("data", isDirectory: true)
    }

    // Pengaturan + API key disimpan di luar bundle, supaya tidak pernah ikut ke hasil build
    // dan tetap ada setelah app dibangun ulang. Backend membacanya lewat MENOCLIPPER_USER_SETTINGS.
    func resolveSettingsDir() -> URL {
        if let raw = ProcessInfo.processInfo.environment["MENOCLIPPER_USER_SETTINGS"], !raw.isEmpty {
            return URL(fileURLWithPath: raw, isDirectory: true)
        }
        return defaultSupportDir()
    }

    func defaultSupportDir() -> URL {
        let support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        return support.appendingPathComponent(appName, isDirectory: true)
    }

    func bootstrap() {
        if starting { return }
        starting = true
        let res = resources()
        let data = resolveDataDir()
        try? FileManager.default.createDirectory(at: data, withIntermediateDirectories: true)
        for name in ["videos", "renders", "captures"] {
            try? FileManager.default.createDirectory(
                at: data.appendingPathComponent(name, isDirectory: true),
                withIntermediateDirectories: true
            )
        }

        logger.write("=== \(appName) mulai ===")
        logger.write("resources: \(res.path)")
        logger.write("data: \(data.path)")
        setStatus("Menjalankan server…")

        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            defer { self.starting = false }

            if !httpOK(backendHealthURL) {
                if self.portOpen(backendPort) {
                    self.logger.write("Port \(backendPort) dipakai proses lain; backend tidak dijalankan.")
                } else if !self.startBackend(res: res, data: data) {
                    self.fail("Backend tidak bisa dijalankan.")
                    return
                }
            } else {
                self.logger.write("Backend sudah berjalan; memakai yang ada.")
            }

            if !httpOK(frontendURL) {
                if self.portOpen(frontendPort) {
                    self.logger.write("Port \(frontendPort) dipakai proses lain; frontend tidak dijalankan.")
                } else if !self.startFrontend(res: res, data: data) {
                    self.fail("Frontend tidak bisa dijalankan.")
                    return
                }
            } else {
                self.logger.write("Frontend sudah berjalan; memakai yang ada.")
            }

            let deadline = Date().addingTimeInterval(180)
            var lastHint = ""
            while Date() < deadline {
                if httpOK(backendHealthURL) && httpOK(frontendURL) {
                    self.logger.write("Server siap.")
                    self.setStatus("Berjalan di \(frontendURL.absoluteString)")
                    DispatchQueue.main.async {
                        if !self.browserOpened {
                            self.browserOpened = true
                            NSWorkspace.shared.open(frontendURL)
                        }
                    }
                    return
                }
                if self.portOpen(backendPort) && !httpOK(backendHealthURL) {
                    lastHint = "Port \(backendPort) dipakai aplikasi lain, atau backend gagal start."
                }
                if self.portOpen(frontendPort) && !httpOK(frontendURL) {
                    lastHint = "Port \(frontendPort) dipakai aplikasi lain, atau frontend gagal start."
                }
                Thread.sleep(forTimeInterval: 0.6)
            }
            self.logger.write(
                "Tidak siap setelah 3 menit — backend: \(httpStatus(backendHealthURL).map(String.init) ?? "tidak terjawab"), "
                + "frontend: \(httpStatus(frontendURL).map(String.init) ?? "tidak terjawab"), "
                + "port \(backendPort) terbuka: \(self.portOpen(backendPort)), port \(frontendPort) terbuka: \(self.portOpen(frontendPort))"
            )
            self.fail(lastHint.isEmpty ? "Server tidak siap dalam 3 menit." : lastHint)
        }
    }

    func fail(_ text: String) {
        logger.write("GAGAL: \(text)")
        setStatus("Gagal: \(text)")
    }

    func startBackend(res: URL, data: URL) -> Bool {
        let python = res.appendingPathComponent("venv/bin/python")
        guard FileManager.default.isExecutableFile(atPath: python.path) else {
            logger.write("Python tidak ditemukan di \(python.path)")
            return false
        }

        var env = ProcessInfo.processInfo.environment
        let settings = resolveSettingsDir()
        try? FileManager.default.createDirectory(atPath: settings.path, withIntermediateDirectories: true)
        logger.write("pengaturan: \(settings.path)")
        env["PYTHONHOME"] = res.appendingPathComponent("python").path
        env["PYTHONUNBUFFERED"] = "1"
        env["MENOCLIPPER_DATA"] = data.path
        env["MENOCLIPPER_SETTINGS"] = data.appendingPathComponent("output_settings.json").path
        env["MENOCLIPPER_USER_SETTINGS"] = settings.path
        env["MENOCLIPPER_FFMPEG"] = res.appendingPathComponent("bin/ffmpeg").path
        env["MENOCLIPPER_FFPROBE"] = res.appendingPathComponent("bin/ffprobe").path
        env["PATH"] = res.appendingPathComponent("bin").path + ":/usr/bin:/bin:/usr/sbin:/sbin"
        env["PYTHONDONTWRITEBYTECODE"] = "1"

        let process = Process()
        process.executableURL = python
        process.arguments = ["-m", "uvicorn", "backend.main:app",
                             "--host", "127.0.0.1", "--port", String(backendPort)]
        process.currentDirectoryURL = res
        process.environment = env
        let handle = logFile("backend.log")
        process.standardOutput = handle
        process.standardError = handle
        do {
            try process.run()
            backend = process
            logger.write("Backend dijalankan (pid \(process.processIdentifier))")
            return true
        } catch {
            logger.write("Gagal menjalankan backend: \(error.localizedDescription)")
            return false
        }
    }

    func startFrontend(res: URL, data: URL) -> Bool {
        let node = res.appendingPathComponent("bin/node")
        let dir = res.appendingPathComponent("frontend", isDirectory: true)
        guard FileManager.default.isExecutableFile(atPath: node.path) else {
            logger.write("Node tidak ditemukan di \(node.path)")
            return false
        }

        var env = ProcessInfo.processInfo.environment
        env["PORT"] = String(frontendPort)
        env["HOSTNAME"] = "127.0.0.1"
        env["NODE_ENV"] = "production"
        env["NEXT_TELEMETRY_DISABLED"] = "1"
        env["MENOCLIPPER_DATA"] = data.path
        env["PATH"] = res.appendingPathComponent("bin").path + ":/usr/bin:/bin:/usr/sbin:/sbin"

        let process = Process()
        process.executableURL = node
        process.arguments = ["server.js"]
        process.currentDirectoryURL = dir
        process.environment = env
        let handle = logFile("frontend.log")
        process.standardOutput = handle
        process.standardError = handle
        do {
            try process.run()
            frontend = process
            logger.write("Frontend dijalankan (pid \(process.processIdentifier))")
            return true
        } catch {
            logger.write("Gagal menjalankan frontend: \(error.localizedDescription)")
            return false
        }
    }

    func logFile(_ name: String) -> FileHandle? {
        let path = logDir.appendingPathComponent(name)
        if !FileManager.default.fileExists(atPath: path.path) {
            FileManager.default.createFile(atPath: path.path, contents: nil)
        }
        guard let handle = try? FileHandle(forWritingTo: path) else { return nil }
        handle.seekToEndOfFile()
        handle.write("\n--- \(Date()) ---\n".data(using: .utf8) ?? Data())
        return handle
    }

    func stopServers() {
        for (label, process) in [("backend", backend), ("frontend", frontend)] {
            guard let process = process, process.isRunning else { continue }
            logger.write("Menghentikan \(label) (pid \(process.processIdentifier))")
            process.terminate()
        }
        // Beri waktu singkat agar file & port dilepas dengan rapi.
        let deadline = Date().addingTimeInterval(5)
        for process in [backend, frontend].compactMap({ $0 }) {
            while process.isRunning && Date() < deadline {
                Thread.sleep(forTimeInterval: 0.05)
            }
            if process.isRunning {
                Darwin.kill(process.processIdentifier, SIGKILL)
            }
        }
        backend = nil
        frontend = nil
    }

    // MARK: - pengecekan

    func portOpen(_ port: UInt16) -> Bool {
        let fd = socket(AF_INET, SOCK_STREAM, 0)
        if fd < 0 { return false }
        defer { close(fd) }
        var addr = sockaddr_in()
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = port.bigEndian
        addr.sin_addr.s_addr = inet_addr("127.0.0.1")
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        let result = withUnsafePointer(to: &addr) { pointer in
            pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) { sockaddrPointer in
                connect(fd, sockaddrPointer, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        return result == 0
    }
}

// Sumber sinyal disimpan supaya tetap hidup selama app berjalan.
var signalSources: [DispatchSourceSignal] = []

func runLauncher() {
    let app = NSApplication.shared
    let delegate = AppDelegate()
    app.delegate = delegate
    // Menu bar saja: tanpa ikon di Dock.
    app.setActivationPolicy(.accessory)

    // Kalau app dihentikan dari luar (kill / logout), server anak ikut dimatikan.
    for sig in [SIGTERM, SIGINT, SIGHUP] {
        signal(sig, SIG_IGN)
        let source = DispatchSource.makeSignalSource(signal: sig, queue: .main)
        source.setEventHandler {
            delegate.stopServers()
            exit(0)
        }
        source.resume()
        signalSources.append(source)
    }

    app.run()
}
