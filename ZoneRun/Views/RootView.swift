import SwiftUI

struct RootView: View {
    var body: some View {
        TabView {
            RunView()
                .tabItem { Label("Run", systemImage: "figure.run") }
            HistoryView()
                .tabItem { Label("History", systemImage: "clock.arrow.circlepath") }
            SettingsView()
                .tabItem { Label("Settings", systemImage: "gearshape") }
        }
        .tint(.teal)
    }
}
