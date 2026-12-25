import Foundation
#if canImport(Darwin)
import Darwin
#else
import Glibc
#endif

/// Yalnızca 127.0.0.1'de dinleyen HTTP CONNECT proxy. Yalnızca hedef alan adlarına (Targets) izin verir;
/// açık proxy değildir. Telemetri yok; alan adları günlüğe yazılmaz.
public final class ProxyServer {
    private let connector: Connector
    private let resolver: (String) -> [String]
    private var listenFD: Int32 = -1
    private var stopping = false
    private let stateLock = NSLock()                      // `stopping` için (accept thread'i ile paylaşılır)
    private let slots = DispatchSemaphore(value: 48)      // uzantı bellek sınırı için eşzamanlı bağlantı üst sınırı

    public init(profile: String = "auto", delay: TimeInterval = 0.02,
                resolver: @escaping (String) -> [String] = { DoH.shared.resolve($0) }) {
        self.connector = Connector(profile: profile, delay: delay)
        self.resolver = resolver
    }

    /// Dinlemeye başlar ve bağlanılan portu döndürür.
    public func start(port: UInt16 = 0) throws -> UInt16 {
        signal(SIGPIPE, SIG_IGN)
        guard let l = Sock.listenLoopback(port: port) else {
            throw NSError(domain: "BypassCore", code: 1, userInfo: [NSLocalizedDescriptionKey: "listen failed"])
        }
        listenFD = l.fd
        setStopping(false)
        let fd = l.fd
        Thread.detachNewThread { [weak self] in
            while true {
                let c = accept(fd, nil, nil)
                guard let self = self, !self.isStopping(), c >= 0 else { if c >= 0 { close(c) }; return }
                self.slots.wait()
                DispatchQueue.global(qos: .utility).async {
                    self.handle(c)
                    self.slots.signal()
                }
            }
        }
        return l.port
    }

    public func stop() {
        setStopping(true)
        if listenFD >= 0 {
            shutdown(listenFD, Int32(SHUT_RDWR))
            close(listenFD)
            listenFD = -1
        }
    }

    private func setStopping(_ v: Bool) {
        stateLock.lock(); defer { stateLock.unlock() }
        stopping = v
    }

    private func isStopping() -> Bool {
        stateLock.lock(); defer { stateLock.unlock() }
        return stopping
    }

    // MARK: - bağlantı işleme

    private func readHead(_ fd: Int32) -> String? {
        var buf: [UInt8] = []
        let deadline = Date().addingTimeInterval(15)       // başlığın TAMAMI için tek süre sınırı
        while buf.count < 8192 {
            let left = Int32(deadline.timeIntervalSinceNow * 1000)
            guard left > 0, let b = Sock.recvSome(fd, max: 1, timeoutMs: left), let byte = b.first else { return nil }
            buf.append(byte)
            if buf.count >= 4 && Array(buf.suffix(4)) == [13, 10, 13, 10] { return String(decoding: buf, as: UTF8.self) }
        }
        return nil
    }

    /// bypass.py `read_tls_client_hello`: birden çok kayda bölünmüş ClientHello'yu birleştirir.
    func readClientHello(_ fd: Int32) -> [UInt8]? {
        guard let hdr = Sock.recvExactly(fd, 5, timeoutMs: 15000), hdr[0] == 0x16 else { return nil }
        let ln = (Int(hdr[3]) << 8) | Int(hdr[4])
        guard ln > 0, ln <= 16384, let body = Sock.recvExactly(fd, ln, timeoutMs: 10000) else { return nil }
        let raw = hdr + body
        guard body.count >= 4, body[0] == 0x01 else { return raw }
        let total = 4 + ((Int(body[1]) << 16) | (Int(body[2]) << 8) | Int(body[3]))
        guard total <= 16384, body.count < total else { return raw }
        var payload = body          // başlıksız el sıkışma verisi
        var wire = raw              // ağdan okunan haliyle
        while payload.count < total {
            guard let nh = Sock.recvExactly(fd, 5, timeoutMs: 10000) else { return nil }
            let nl = (Int(nh[3]) << 8) | Int(nh[4])
            guard nh[0] == 0x16, nl > 0, nl <= 16384, payload.count + nl <= 65536 else { return wire + nh }
            guard let nb = Sock.recvExactly(fd, nl, timeoutMs: 10000) else { return nil }
            payload += nb
            wire += nh + nb
        }
        guard payload.count <= 16384 else { return wire }
        // Tek TLS kaydı olarak yeniden çerçevele (bypass.py ile aynı)
        return Array(hdr[0..<3]) + [UInt8(payload.count >> 8), UInt8(payload.count & 0xff)] + payload
    }

    private func handle(_ client: Int32) {
        var server: Int32 = -1
        defer {
            close(client)
            if server >= 0 { close(server) }
        }
        guard let head = readHead(client) else { return }
        let first = head.split(separator: "\r\n", maxSplits: 1, omittingEmptySubsequences: true).first.map(String.init) ?? ""
        let parts = first.split(separator: " ")
        guard parts.count >= 2, parts[0] == "CONNECT" else {
            _ = Sock.sendAll(client, Array("HTTP/1.1 501 Not Implemented\r\nContent-Length: 0\r\n\r\n".utf8))
            return
        }
        let hp = parts[1].split(separator: ":", maxSplits: 1)
        guard !hp.isEmpty else { return }                 // "CONNECT :" çökmesin
        let target = hp[0].lowercased()
        let port = hp.count > 1 ? (UInt16(hp[1]) ?? 443) : 443
        guard Targets.isTarget(target) else {
            _ = Sock.sendAll(client, Array("HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n".utf8))
            return
        }
        guard Sock.sendAll(client, Array("HTTP/1.1 200 Connection Established\r\n\r\n".utf8)) else { return }
        guard let rec = readClientHello(client), rec.count > 5, rec[0] == 0x16 else { return }
        var host = target
        if let s = findSNI(rec) {
            let name = String(decoding: rec[s.start..<(s.start + s.length)], as: UTF8.self).lowercased()
            guard Targets.isTarget(name) else { return }
            host = name
        }
        let ips = resolver(host)
        guard let res = connector.connect(host: host, ips: ips, port: port, rec: rec) else { return }
        server = res.fd
        guard Sock.sendAll(client, res.first) else { return }
        Sock.relay(client, server)
    }
}
