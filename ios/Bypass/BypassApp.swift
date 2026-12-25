import SwiftUI

@main
struct BypassApp: App {
    @StateObject private var tunnel = TunnelController()

    var body: some Scene {
        WindowGroup { ContentView().environmentObject(tunnel) }
    }
}
