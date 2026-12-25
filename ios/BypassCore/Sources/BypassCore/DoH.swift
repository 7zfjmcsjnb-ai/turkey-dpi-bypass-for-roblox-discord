import Foundation

/// DNS-over-HTTPS (JSON) çözümleyici. IP adresi ile bağlandığı için sistem DNS'ine ihtiyaç duymaz.
public final class DoH {
    public static let shared = DoH()
    public var endpoints = ["https://8.8.8.8/resolve", "https://1.1.1.1/dns-query"]
    /// Testlerde ağ yerine sahte yanıt vermek için.
    public var fetcher: ((URL) -> Data?)?
    private var cache: [String: (expires: Date, ips: [String])] = [:]
    private let lock = NSLock()
    private let session = URLSession(configuration: .ephemeral)

    public init() {}

    public func resolve(_ host: String) -> [String] {
        let h = host.lowercased()
        if isIPv4(h) { return [h] }
        lock.lock()
        if let hit = cache[h], hit.expires > Date() { lock.unlock(); return hit.ips }
        lock.unlock()
        for ep in endpoints {
            guard var comps = URLComponents(string: ep) else { continue }
            comps.queryItems = [URLQueryItem(name: "name", value: h), URLQueryItem(name: "type", value: "A")]
            guard let url = comps.url, let data = fetch(url) else { continue }
            let ips = parse(data)
            if !ips.isEmpty {
                lock.lock()
                cache[h] = (Date().addingTimeInterval(60), ips)
                lock.unlock()
                return ips
            }
        }
        return []
    }

    func parse(_ data: Data) -> [String] {
        guard let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let answers = obj["Answer"] as? [[String: Any]] else { return [] }
        return answers.compactMap { a -> String? in
            guard (a["type"] as? Int) == 1, let ip = a["data"] as? String, isIPv4(ip),
                  !Targets.blockIPs.contains(ip), isPublicIPv4(ip) else { return nil }
            return ip
        }
    }

    private func fetch(_ url: URL) -> Data? {
        if let f = fetcher { return f(url) }
        var req = URLRequest(url: url, timeoutInterval: 4)
        req.setValue("application/dns-json", forHTTPHeaderField: "Accept")
        let sem = DispatchSemaphore(value: 0)
        var out: Data?
        let task = session.dataTask(with: req) { data, resp, _ in
            if let http = resp as? HTTPURLResponse, http.statusCode == 200 { out = data }
            sem.signal()
        }
        task.resume()
        if sem.wait(timeout: .now() + 5) == .timedOut {
            task.cancel()
            return nil            // `out` okunmaz: callback ile yarış yok
        }
        return out
    }

    /// bypass.py `_ok_ip`: özel, loopback, link-local, CGNAT ve ayrılmış aralıkları at.
    private func isPublicIPv4(_ s: String) -> Bool {
        let p = s.split(separator: ".").compactMap { Int($0) }
        guard p.count == 4 else { return false }
        let (a, b) = (p[0], p[1])
        if a == 0 || a == 10 || a == 127 || a >= 224 { return false }
        if a == 100 && (64...127).contains(b) { return false }
        if a == 169 && b == 254 { return false }
        if a == 172 && (16...31).contains(b) { return false }
        if a == 192 && (b == 168 || (b == 0 && (p[2] == 0 || p[2] == 2))) { return false }
        if a == 198 && (b == 18 || b == 19 || (b == 51 && p[2] == 100)) { return false }
        if a == 203 && b == 0 && p[2] == 113 { return false }
        return true
    }

    private func isIPv4(_ s: String) -> Bool {
        let p = s.split(separator: ".", omittingEmptySubsequences: false)
        return p.count == 4 && p.allSatisfy { Int($0).map { (0...255).contains($0) } ?? false }
    }
}
