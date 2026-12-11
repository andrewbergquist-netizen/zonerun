import SwiftData
import SwiftUI

@main
struct ZoneRunApp: App {
    @State private var hub: HeartRateHub
    @State private var engine: WorkoutEngine

    init() {
        let hub = HeartRateHub()
        _hub = State(initialValue: hub)
        _engine = State(initialValue: WorkoutEngine(hub: hub))
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(hub)
                .environment(engine)
        }
        .modelContainer(for: Workout.self)
    }
}

/// User settings stored with @AppStorage.
enum SettingsKey {
    static let age = "age"
    static let maxHROverride = "maxHeartRateOverride"
    static let useMetric = "useMetric"
}

extension UserDefaults {
    /// Max heart rate in effect: the override if set, else estimated from age.
    var effectiveMaxHeartRate: Int {
        let override = integer(forKey: SettingsKey.maxHROverride)
        if override > 0 { return override }
        let age = integer(forKey: SettingsKey.age)
        return HeartRateMath.estimatedMax(age: age > 0 ? age : 40)
    }
}
