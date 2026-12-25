import SwiftUI
import NetworkExtension

struct ContentView: View {
    @EnvironmentObject var tunnel: TunnelController

    private var running: Bool { tunnel.status == .connected || tunnel.status == .connecting }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text(running ? "status_running" : "status_stopped").font(.title2)
            Button(running ? "stop" : "start") { running ? tunnel.stop() : tunnel.start() }
                .buttonStyle(.borderedProminent)
            Text("about").font(.footnote).foregroundColor(.secondary)
            Spacer()
        }
        .padding(24)
    }
}
