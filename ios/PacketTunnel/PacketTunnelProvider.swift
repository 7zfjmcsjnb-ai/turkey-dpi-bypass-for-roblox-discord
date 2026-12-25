import NetworkExtension
import BypassCore

/// Paket tüneli SADECE sistem proxy ayarlarını (yalnızca hedef alan adları için) yerel CONNECT proxy'ye yönlendirmek
/// için kullanılır; hiçbir paket yakalanmaz (rota yok). Aşama 1 tasarımı.
///
/// DOĞRULANMADI (Mac/Xcode/cihaz olmadan yazıldı): NEProxySettings.matchDomains davranışı, dummy rota gerekliliği,
/// uzantı bellek sınırı (~50 MB?) ve uzantı soketlerinin tünel dışında kalması. Resmi Network Extension
/// dokümanıyla ve gerçek cihazda doğrulayın.
class PacketTunnelProvider: NEPacketTunnelProvider {
    private var server: ProxyServer?

    override func startTunnel(options: [String: NSObject]?, completionHandler: @escaping (Error?) -> Void) {
        let srv = ProxyServer(profile: "auto", delay: 0.02)
        let port: UInt16
        do { port = try srv.start() } catch { completionHandler(error); return }
        server = srv

        let settings = NEPacketTunnelNetworkSettings(tunnelRemoteAddress: "127.0.0.1")
        let v4 = NEIPv4Settings(addresses: ["198.18.0.1"], subnetMasks: ["255.255.255.255"])
        // Gerçek trafiği yakalamamak için yalnızca kullanılmayan bir sahte-IP rotası (varsayılan rota YOK).
        v4.includedRoutes = [NEIPv4Route(destinationAddress: "198.18.0.2", subnetMask: "255.255.255.255")]
        settings.ipv4Settings = v4

        let proxy = NEProxySettings()
        let ep = NEProxyServer(address: "127.0.0.1", port: Int(port))
        proxy.httpEnabled = true
        proxy.httpServer = ep
        proxy.httpsEnabled = true
        proxy.httpsServer = ep
        proxy.matchDomains = Targets.domains          // yalnızca bu alan adları proxy'den geçer
        settings.proxySettings = proxy

        setTunnelNetworkSettings(settings) { error in completionHandler(error) }
    }

    override func stopTunnel(with reason: NEProviderStopReason, completionHandler: @escaping () -> Void) {
        server?.stop()
        server = nil
        completionHandler()
    }
}
