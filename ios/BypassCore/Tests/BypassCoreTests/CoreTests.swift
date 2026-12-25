import XCTest
#if canImport(Darwin)
import Darwin
#else
import Glibc
#endif
@testable import BypassCore

private func hexBytes(_ s: String) -> [UInt8] {
    var out: [UInt8] = []
    var it = s.makeIterator()
    while let a = it.next(), let b = it.next() {
        out.append(UInt8(String([a, b]), radix: 16)!)
    }
    return out
}

final class TLSParityTests: XCTestCase {
    /// Python çekirdeğiyle (bypass.py) birebir aynı SNI ve parça uzunlukları üretilmeli.
    func testSNIMatchesPython() {
        let rec = hexBytes(Golden.helloHex)
        let sni = findSNI(rec)
        XCTAssertEqual(sni?.start, Golden.sni.start)
        XCTAssertEqual(sni?.length, Golden.sni.length)
        XCTAssertEqual(String(decoding: rec[Golden.sni.start..<(Golden.sni.start + Golden.sni.length)], as: UTF8.self), "discord.com")
    }

    func testSegmentLengthsMatchPythonForAllStrategies() {
        let rec = hexBytes(Golden.helloHex)
        for strat in Strategies.all {
            let lens = planSegments(rec, strat).map { $0.count }
            XCTAssertEqual(lens, Golden.segmentLengths[strat.name], strat.name)
        }
    }

    func testFindSNIRejectsTruncatedInputWithoutCrashing() {
        let rec = hexBytes(Golden.helloHex)
        for n in stride(from: 0, to: rec.count, by: 7) { _ = findSNI(Array(rec[0..<n])) }
    }

    func testFindSNIRejectsCutHostname() {
        let rec = hexBytes(Golden.helloHex)
        XCTAssertNil(findSNI(Array(rec[0..<(Golden.sni.start + Golden.sni.length - 1)])))
    }

    func testTargets() {
        XCTAssertTrue(Targets.isTarget("cdn.discordapp.com"))
        XCTAssertTrue(Targets.isTarget("Roblox.com."))
        XCTAssertFalse(Targets.isTarget("notdiscord.com"))
        XCTAssertFalse(Targets.isTarget("example.org"))
    }

    func testDoHParsingFiltersBlockIPs() {
        let d = DoH()
        d.fetcher = { _ in
            #"{"Answer":[{"type":1,"data":"195.175.254.2"},{"type":5,"data":"x"},{"type":1,"data":"162.159.128.233"}]}"#.data(using: .utf8)
        }
        XCTAssertEqual(d.resolve("discord.com"), ["162.159.128.233"])
    }
}

final class ProxyLoopbackTests: XCTestCase {
    /// Sahte "sunucu": ilk okumadan sonra TLS benzeri bir yanıt döner (DPI davranışı doğrulanmaz).
    private func startFakeServer() -> (fd: Int32, port: UInt16) {
        let l = Sock.listenLoopback(port: 0)!
        Thread.detachNewThread {
            let c = accept(l.fd, nil, nil)
            guard c >= 0 else { return }
            _ = Sock.recvSome(c, max: 4096, timeoutMs: 3000)
            _ = Sock.sendAll(c, [0x16, 0x03, 0x03, 0x00, 0x05, 0x4f, 0x4b, 0x44, 0x50, 0x49])
            Thread.sleep(forTimeInterval: 0.3)
            close(c)
        }
        return l
    }

    func testConnectThroughProxyToFakeServer() {
        let fake = startFakeServer()
        let proxy = ProxyServer(profile: "auto", delay: 0.01, resolver: { _ in ["127.0.0.1"] })
        let pport = try! proxy.start()
        defer { proxy.stop(); close(fake.fd) }

        let c = Sock.dial(ip: "127.0.0.1", port: pport, timeoutMs: 3000)!
        defer { close(c) }
        XCTAssertTrue(Sock.sendAll(c, Array("CONNECT discord.com:\(fake.port) HTTP/1.1\r\nHost: discord.com\r\n\r\n".utf8)))
        let est = Sock.recvSome(c, max: 256, timeoutMs: 3000) ?? []
        XCTAssertTrue(String(decoding: est, as: UTF8.self).contains("200 Connection Established"))
        XCTAssertTrue(Sock.sendAll(c, hexBytes(Golden.helloHex)))
        let reply = Sock.recvSome(c, max: 64, timeoutMs: 6000) ?? []
        XCTAssertEqual(reply, [0x16, 0x03, 0x03, 0x00, 0x05, 0x4f, 0x4b, 0x44, 0x50, 0x49])
    }

    func testNonTargetConnectIsForbidden() {
        let proxy = ProxyServer(resolver: { _ in ["127.0.0.1"] })
        let pport = try! proxy.start()
        defer { proxy.stop() }
        let c = Sock.dial(ip: "127.0.0.1", port: pport, timeoutMs: 3000)!
        defer { close(c) }
        _ = Sock.sendAll(c, Array("CONNECT example.org:443 HTTP/1.1\r\n\r\n".utf8))
        let r = Sock.recvSome(c, max: 256, timeoutMs: 3000) ?? []
        XCTAssertTrue(String(decoding: r, as: UTF8.self).contains("403"))
    }
}
