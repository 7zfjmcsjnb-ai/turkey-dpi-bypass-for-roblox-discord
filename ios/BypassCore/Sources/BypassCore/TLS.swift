import Foundation

/// bypass.py `find_sni` portu. Dönen aralık kaydın içindeki SNI ana bilgisayar adı baytlarıdır.
public func findSNI(_ rec: [UInt8]) -> (start: Int, length: Int)? {
    func u8(_ i: Int) -> Int? { (i >= 0 && i < rec.count) ? Int(rec[i]) : nil }
    func u16(_ i: Int) -> Int? {
        guard let a = u8(i), let b = u8(i + 1) else { return nil }
        return (a << 8) | b
    }
    guard rec.count >= 6, rec[0] == 0x16, rec[5] == 0x01 else { return nil }
    var pos = 5 + 4 + 2 + 32
    guard let sid = u8(pos) else { return nil }
    pos += 1 + sid
    guard let cs = u16(pos) else { return nil }
    pos += 2 + cs
    guard let cm = u8(pos) else { return nil }
    pos += 1 + cm
    guard let extTotal = u16(pos) else { return nil }
    let extEnd = pos + 2 + extTotal
    pos += 2
    while pos + 4 <= extEnd {
        guard let et = u16(pos), let el = u16(pos + 2) else { return nil }
        if et == 0 {
            guard let nl = u16(pos + 7), pos + 9 + nl <= rec.count else { return nil }
            return (pos + 9, nl)
        }
        pos += 4 + el
    }
    return nil
}

/// TLS kaydını verilen mutlak ofsetlerden birden çok kayda böler (bypass.py `tls_split`).
public func tlsSplit(_ rec: [UInt8], cuts: [Int]) -> [[UInt8]] {
    let hdr = Array(rec[0..<3])
    let payload = Array(rec[5...])
    let bounds = [0] + cuts.map { $0 - 5 } + [payload.count]
    var out: [[UInt8]] = []
    for i in 0..<(bounds.count - 1) {
        let a = bounds[i], b = bounds[i + 1]
        let n = b - a
        out.append(hdr + [UInt8((n >> 8) & 0xff), UInt8(n & 0xff)] + payload[a..<b])
    }
    return out
}

public struct Strategy {
    public let name: String
    let rec: (Int, Int) -> [Int]
    let tcp: (Int, Int) -> [Int]
    public let disorder: Bool
}

public enum Strategies {
    public static let all: [Strategy] = [
        Strategy(name: "tlsrec-tcp1", rec: { s, _ in [s + 1] }, tcp: { _, _ in [1] }, disorder: false),
        Strategy(name: "tcp1", rec: { _, _ in [] }, tcp: { _, _ in [1] }, disorder: false),
        Strategy(name: "tlsrec-mid-tcp2", rec: { _, m in [m] }, tcp: { _, _ in [2] }, disorder: false),
        Strategy(name: "multi", rec: { s, m in [s + 1, m] }, tcp: { s, m in [1, s, m] }, disorder: false),
        Strategy(name: "tcp-mid", rec: { _, _ in [] }, tcp: { _, m in [m] }, disorder: false),
        Strategy(name: "disorder-tlsrec", rec: { s, _ in [s + 1] }, tcp: { _, _ in [1] }, disorder: true),
        Strategy(name: "disorder-tlsrec-mid", rec: { _, m in [m] }, tcp: { _, _ in [2] }, disorder: true),
        Strategy(name: "plain", rec: { _, _ in [] }, tcp: { _, _ in [] }, disorder: false),
    ]

    public static func named(_ n: String) -> Strategy? { all.first { $0.name == n } }

    public static let profiles: [String: [String]] = [
        "auto": ["tlsrec-tcp1", "tcp1", "tlsrec-mid-tcp2", "multi", "tcp-mid",
                 "disorder-tlsrec", "disorder-tlsrec-mid", "plain"],
        "vodafone": ["tlsrec-tcp1", "tlsrec-mid-tcp2", "multi", "disorder-tlsrec",
                     "disorder-tlsrec-mid", "tcp1", "tcp-mid", "plain"],
    ]
}

/// bypass.py `plan_segments` portu: ağa yazılacak TCP parçalarını döndürür.
public func planSegments(_ rec: [UInt8], _ strat: Strategy) -> [[UInt8]] {
    let sni = findSNI(rec) ?? (6, 0)
    let sniS = sni.0
    let sniL = sni.1
    let mid = sniS + sniL / 2
    // Kayıt bölme yalnızca tek ve eksiksiz bir TLS kaydında güvenlidir.
    let single = rec.count > 5 && rec.count == 5 + ((Int(rec[3]) << 8) | Int(rec[4]))
    let rcuts = single ? Array(Set(strat.rec(sniS, mid).filter { $0 > 5 && $0 < rec.count })).sorted() : []
    let wire: [UInt8] = rcuts.isEmpty ? rec : tlsSplit(rec, cuts: rcuts).flatMap { $0 }
    func w(_ o: Int) -> Int { o + 5 * rcuts.filter { $0 <= o }.count }
    let tcuts = Array(Set(strat.tcp(sniS, mid).map(w).filter { $0 > 0 && $0 < wire.count })).sorted()
    var segs: [[UInt8]] = []
    var prev = 0
    for c in tcuts + [wire.count] where c > prev {
        segs.append(Array(wire[prev..<c]))
        prev = c
    }
    return segs
}
