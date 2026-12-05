// Pemeriksaan HTTP murni lewat socket, dipakai launcher untuk menunggu server lokal siap.
//
// Tidak memakai URLSession supaya hasilnya tidak bergantung pada proxy sistem, kebijakan
// transport, ataupun cache — yang dituju selalu komputer sendiri (127.0.0.1). Dengan
// URLSession pemeriksaan ini pernah gagal terus-menerus walau servernya sudah siap, sehingga
// browser tidak terbuka otomatis dan status app menulis "Gagal".
//
// Dipakai: scripts/launcher.swift · Diuji: scripts/selfcheck_launcher_http.sh

import Darwin
import Foundation

/// Kode status dari `url`, atau nil bila tidak terhubung, kehabisan waktu, atau jawabannya tidak terbaca.
func httpStatus(_ url: URL, timeoutMs: Int32 = 2500) -> Int? {
    guard let host = url.host, let number = url.port, let port = UInt16(exactly: number),
          inet_addr(host) != INADDR_NONE else { return nil }
    let fd = socket(AF_INET, SOCK_STREAM, 0)
    guard fd >= 0 else { return nil }
    defer { close(fd) }
    _ = fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) | O_NONBLOCK)

    var addr = sockaddr_in()
    addr.sin_family = sa_family_t(AF_INET)
    addr.sin_port = port.bigEndian
    addr.sin_addr.s_addr = inet_addr(host)
    addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
    let connected = withUnsafePointer(to: &addr) { pointer in
        pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) { sockaddrPointer in
            connect(fd, sockaddrPointer, socklen_t(MemoryLayout<sockaddr_in>.size))
        }
    }
    if connected != 0 {
        // Socket non-blocking: sambungan loopback yang belum selesai dilaporkan sebagai EINPROGRESS.
        if errno != EINPROGRESS || !waitSocket(fd, Int16(POLLOUT), timeoutMs) { return nil }
        var reason: Int32 = 0
        var length = socklen_t(MemoryLayout<Int32>.size)
        getsockopt(fd, SOL_SOCKET, SO_ERROR, &reason, &length)
        if reason != 0 { return nil }
    }

    // HTTP/1.0 + Connection: close: server menutup sambungan setelah menjawab, jadi cukup
    // membaca sampai akhir header lalu menutup dari sisi kita.
    let target = url.path.isEmpty ? "/" : url.path
    guard let request = "GET \(target) HTTP/1.0\r\nHost: \(host)\r\nConnection: close\r\n\r\n".data(using: .utf8) else {
        return nil
    }
    var sent = 0
    while sent < request.count {
        let written = request.withUnsafeBytes { raw in
            send(fd, raw.baseAddress!.advanced(by: sent), request.count - sent, 0)
        }
        if written > 0 {
            sent += written
        } else if (errno == EAGAIN || errno == EWOULDBLOCK), waitSocket(fd, Int16(POLLOUT), timeoutMs) {
            continue
        } else {
            return nil
        }
    }

    var response = [UInt8]()
    var chunk = [UInt8](repeating: 0, count: 512)
    // Baris status sudah cukup; berhenti begitu akhir baris pertama (LF) terbaca.
    while response.count < 2048 && !response.contains(0x0A) && waitSocket(fd, Int16(POLLIN), timeoutMs) {
        let received = recv(fd, &chunk, chunk.count, 0)
        if received <= 0 { break }
        response.append(contentsOf: chunk[0..<received])
    }
    guard let status = String(bytes: response.prefix(64), encoding: .utf8)?
        .split(separator: " ").dropFirst().first, let code = Int(status) else { return nil }
    return code
}

/// `true` bila socket siap untuk `events` (POLLIN / POLLOUT) sebelum waktu habis.
private func waitSocket(_ fd: Int32, _ events: Int16, _ timeoutMs: Int32) -> Bool {
    var descriptor = pollfd(fd: fd, events: events, revents: 0)
    return poll(&descriptor, 1, timeoutMs) > 0
}

/// `true` bila server menjawab dengan kode status di bawah 500 (404 dari jalur lain tetap dianggap hidup).
func httpOK(_ url: URL) -> Bool {
    (httpStatus(url) ?? 500) < 500
}
