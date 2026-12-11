import HealthKit
import SwiftUI
import WatchKit

@main
struct ZoneRunWatchApp: App {
    @WKApplicationDelegateAdaptor private var appDelegate: WatchAppDelegate

    var body: some Scene {
        WindowGroup {
            WatchRootView()
                .environment(WatchWorkoutManager.shared)
        }
    }
}

final class WatchAppDelegate: NSObject, WKApplicationDelegate {
    /// Called when the iPhone app asks the watch to start (HKHealthStore.startWatchApp).
    func handle(_ workoutConfiguration: HKWorkoutConfiguration) {
        Task { @MainActor in
            await WatchWorkoutManager.shared.start(configuration: workoutConfiguration)
        }
    }
}

struct WatchRootView: View {
    @Environment(WatchWorkoutManager.self) private var manager

    var body: some View {
        VStack(spacing: 8) {
            if manager.isRunning {
                Text(manager.bpm.map(String.init) ?? "--")
                    .font(.system(size: 56, weight: .bold, design: .rounded))
                    .monospacedDigit()
                Text("bpm").font(.headline).foregroundStyle(.secondary)
                Text(manager.mirrored ? "Sending to iPhone" : "Waiting for iPhone…")
                    .font(.footnote)
                    .foregroundStyle(manager.mirrored ? .green : .secondary)
                Button("Stop", role: .destructive) { manager.stop() }
                    .padding(.top, 4)
            } else {
                Image(systemName: "heart.fill").font(.largeTitle).foregroundStyle(.red)
                Text("Start a run in ZoneRun on your iPhone, or start here.")
                    .font(.footnote)
                    .multilineTextAlignment(.center)
                Button("Start heart rate") {
                    Task { await manager.start(configuration: WatchWorkoutManager.defaultConfiguration) }
                }
            }
        }
        .padding()
    }
}
