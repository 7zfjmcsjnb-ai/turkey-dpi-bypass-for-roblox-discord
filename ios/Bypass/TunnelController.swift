import Foundation
import NetworkExtension

/// NETunnelProviderManager üzerinden paket tünelini başlatır/durdurur. DOĞRULANMADI (cihazda denenmedi).
final class TunnelController: ObservableObject {
    @Published var status: NEVPNStatus = .invalid
    private var manager: NETunnelProviderManager?
    private var observer: NSObjectProtocol?

    init() { load() }

    deinit { if let o = observer { NotificationCenter.default.removeObserver(o) } }

    private func load() {
        NETunnelProviderManager.loadAllFromPreferences { [weak self] managers, _ in
            guard let self = self else { return }
            self.manager = managers?.first
            self.observe()
        }
    }

    private func observe() {
        guard let conn = manager?.connection else { return }
        status = conn.status
        if let old = observer { NotificationCenter.default.removeObserver(old) }
        observer = NotificationCenter.default.addObserver(forName: .NEVPNStatusDidChange, object: conn, queue: .main) { [weak self] _ in
            self?.status = conn.status
        }
    }

    func start() {
        let m = manager ?? NETunnelProviderManager()
        let proto = NETunnelProviderProtocol()
        proto.providerBundleIdentifier = "com.bypass.app.PacketTunnel"
        proto.serverAddress = "Bypass"
        m.protocolConfiguration = proto
        m.localizedDescription = "Bypass"
        m.isEnabled = true
        m.saveToPreferences { [weak self] error in
            guard error == nil else { return }
            m.loadFromPreferences { _ in
                self?.manager = m
                self?.observe()
                try? m.connection.startVPNTunnel()
            }
        }
    }

    func stop() { manager?.connection.stopVPNTunnel() }
}
