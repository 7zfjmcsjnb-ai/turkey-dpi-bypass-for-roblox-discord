import Foundation

/// bypass.py `attempt` / `connect_with_strategies` portu.
public final class Connector {
    private let profile: String
    private let delay: TimeInterval
    private var winners: [String: String] = [:]
    private let lock = NSLock()

    public init(profile: String = "auto", delay: TimeInterval = 0.02) {
        self.profile = profile
        self.delay = delay
    }

    static func hostKey(_ host: String) -> String {
        host.split(separator: ".").suffix(2).joined(separator: ".")
    }

    func attempt(ip: String, port: UInt16, rec: [UInt8], strat: Strategy) -> (fd: Int32, first: [UInt8])? {
        guard let fd = Sock.dial(ip: ip, port: port, timeoutMs: 5000) else { return nil }
        let segs = planSegments(rec, strat)
        let defaultTTL = Sock.getTTL(fd)               // değiştirmeden ÖNCE oku
        for (i, seg) in segs.enumerated() {
            let last = i == segs.count - 1
            if strat.disorder && i == 0 && !last {
                Sock.setTTL(fd, 1)
                if !Sock.sendAll(fd, seg) { close(fd); return nil }
                Thread.sleep(forTimeInterval: max(delay, 0.05))
                Sock.setTTL(fd, defaultTTL)
                continue
            }
            if !Sock.sendAll(fd, seg) { close(fd); return nil }
            if !last && delay > 0 { Thread.sleep(forTimeInterval: delay) }
        }
        let wait: Int32 = strat.disorder ? 4500 : 2500
        guard let data = Sock.recvSome(fd, max: 65536, timeoutMs: wait), !data.isEmpty, data[0] == 0x16 else {
            close(fd)
            return nil
        }
        return (fd, data)
    }

    /// Çalışan yöntemi alan adı (son iki etiket) başına hatırlar.
    public func connect(host: String, ips: [String], port: UInt16, rec: [UInt8]) -> (fd: Int32, first: [UInt8])? {
        guard !ips.isEmpty else { return nil }
        let key = Connector.hostKey(host)
        var order = (Strategies.profiles[profile] ?? Strategies.profiles["auto"]!).compactMap(Strategies.named)
        lock.lock()
        let win = winners[key]
        lock.unlock()
        if let win = win, let idx = order.firstIndex(where: { $0.name == win }) {
            order.insert(order.remove(at: idx), at: 0)
        }
        for (n, strat) in order.enumerated() {
            if let r = attempt(ip: ips[n % ips.count], port: port, rec: rec, strat: strat) {
                lock.lock()
                winners[key] = strat.name
                lock.unlock()
                return r
            }
        }
        return nil
    }
}
