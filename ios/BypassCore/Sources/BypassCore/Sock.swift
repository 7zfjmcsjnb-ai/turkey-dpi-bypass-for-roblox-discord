import Foundation
#if canImport(Darwin)
import Darwin
#else
import Glibc
#endif

/// İnce BSD soket yardımcıları. IP_TTL ve parça parça yazma üzerinde tam denetim için Network.framework yerine
/// kullanılır. DOĞRULANMADI: iOS'ta paket tünel uzantısı içindeki soketlerin tünele girip girmediği.
enum Sock {
    static func dial(ip: String, port: UInt16, timeoutMs: Int32) -> Int32? {
        let fd = socket(AF_INET, SOCK_STREAM, 0)
        if fd < 0 { return nil }
        var addr = sockaddr_in()
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = port.bigEndian
        guard inet_pton(AF_INET, ip, &addr.sin_addr) == 1 else { close(fd); return nil }
        let flags = fcntl(fd, F_GETFL, 0)
        _ = fcntl(fd, F_SETFL, flags | O_NONBLOCK)
        let rc = withUnsafePointer(to: &addr) { p in
            p.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                connect(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        if rc != 0 {
            if errno != EINPROGRESS { close(fd); return nil }
            var pfd = pollfd(fd: fd, events: Int16(POLLOUT), revents: 0)
            if poll(&pfd, 1, timeoutMs) <= 0 { close(fd); return nil }
            var err: Int32 = 0
            var len = socklen_t(MemoryLayout<Int32>.size)
            getsockopt(fd, SOL_SOCKET, SO_ERROR, &err, &len)
            if err != 0 { close(fd); return nil }
        }
        _ = fcntl(fd, F_SETFL, flags)
        setInt(fd, IPPROTO_TCP, TCP_NODELAY, 1)
        return fd
    }

    @discardableResult
    static func setInt(_ fd: Int32, _ level: Int32, _ name: Int32, _ value: Int32) -> Bool {
        var v = value
        return setsockopt(fd, level, name, &v, socklen_t(MemoryLayout<Int32>.size)) == 0
    }

    static func getInt(_ fd: Int32, _ level: Int32, _ name: Int32) -> Int32? {
        var v: Int32 = 0
        var len = socklen_t(MemoryLayout<Int32>.size)
        return getsockopt(fd, level, name, &v, &len) == 0 ? v : nil
    }

    static func setTTL(_ fd: Int32, _ ttl: Int) { setInt(fd, IPPROTO_IP, IP_TTL, Int32(ttl)) }
    static func getTTL(_ fd: Int32) -> Int { Int(getInt(fd, IPPROTO_IP, IP_TTL) ?? 64) }

    static func sendAll(_ fd: Int32, _ data: [UInt8]) -> Bool {
        var off = 0
        while off < data.count {
            let n = data.withUnsafeBytes { send(fd, $0.baseAddress! + off, data.count - off, 0) }
            if n < 0 && errno == EINTR { continue }
            if n <= 0 { return false }
            off += n
        }
        return true
    }

    /// nil: zaman aşımı/hata, []: karşı taraf kapattı (EOF).
    static func recvSome(_ fd: Int32, max: Int, timeoutMs: Int32) -> [UInt8]? {
        var pfd = pollfd(fd: fd, events: Int16(POLLIN), revents: 0)
        if poll(&pfd, 1, timeoutMs) <= 0 { return nil }
        var buf = [UInt8](repeating: 0, count: max)
        let n = recv(fd, &buf, max, 0)
        if n < 0 { return nil }
        return Array(buf[0..<n])
    }

    static func recvExactly(_ fd: Int32, _ count: Int, timeoutMs: Int32) -> [UInt8]? {
        var out: [UInt8] = []
        while out.count < count {
            guard let part = recvSome(fd, max: count - out.count, timeoutMs: timeoutMs), !part.isEmpty else { return nil }
            out += part
        }
        return out
    }

    /// Yalnızca 127.0.0.1 üzerinde dinler. port=0 -> sistem seçer.
    static func listenLoopback(port: UInt16) -> (fd: Int32, port: UInt16)? {
        let fd = socket(AF_INET, SOCK_STREAM, 0)
        if fd < 0 { return nil }
        setInt(fd, SOL_SOCKET, SO_REUSEADDR, 1)
        var addr = sockaddr_in()
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = port.bigEndian
        addr.sin_addr.s_addr = UInt32(INADDR_LOOPBACK).bigEndian
        let rc = withUnsafePointer(to: &addr) { p in
            p.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                bind(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        if rc != 0 || listen(fd, 64) != 0 { close(fd); return nil }
        var bound = sockaddr_in()
        var len = socklen_t(MemoryLayout<sockaddr_in>.size)
        withUnsafeMutablePointer(to: &bound) { p in
            p.withMemoryRebound(to: sockaddr.self, capacity: 1) { _ = getsockname(fd, $0, &len) }
        }
        return (fd, UInt16(bigEndian: bound.sin_port))
    }

    /// İki yönlü aktarım; bir taraf kapanınca diğerine yazma yönünü kapatır (yarı kapanma).
    static func relay(_ a: Int32, _ b: Int32, idleSeconds: Int32 = 120) {
        var open = [true, true]
        let fds = [a, b]
        var buf = [UInt8](repeating: 0, count: 16384)
        while open[0] || open[1] {
            var p = [pollfd(fd: open[0] ? a : -1, events: Int16(POLLIN), revents: 0),
                     pollfd(fd: open[1] ? b : -1, events: Int16(POLLIN), revents: 0)]
            if poll(&p, 2, idleSeconds * 1000) <= 0 { return }
            for i in 0..<2 where open[i] && (p[i].revents & Int16(POLLIN | POLLHUP | POLLERR)) != 0 {
                let n = recv(fds[i], &buf, buf.count, 0)
                if n < 0 && (errno == EINTR || errno == EAGAIN) { continue }
                if n <= 0 {
                    open[i] = false
                    shutdown(fds[1 - i], Int32(SHUT_WR))
                } else if !sendAll(fds[1 - i], Array(buf[0..<n])) {
                    return
                }
            }
        }
    }
}
