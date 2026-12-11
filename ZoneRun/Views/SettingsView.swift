import SwiftUI

struct SettingsView: View {
    @AppStorage(SettingsKey.age) private var age = 40
    @AppStorage(SettingsKey.maxHROverride) private var maxOverride = 0
    @AppStorage(SettingsKey.useMetric) private var metric = false

    private var effectiveMax: Int {
        maxOverride > 0 ? maxOverride : HeartRateMath.estimatedMax(age: age)
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Stepper("Age: \(age)", value: $age, in: 12...95)
                    Toggle("Set max heart rate myself", isOn: Binding(
                        get: { maxOverride > 0 },
                        set: { maxOverride = $0 ? HeartRateMath.estimatedMax(age: age) : 0 }))
                    if maxOverride > 0 {
                        Stepper("Max heart rate: \(maxOverride) bpm", value: $maxOverride, in: 120...220)
                    } else {
                        LabeledContent("Estimated max", value: "\(effectiveMax) bpm")
                    }
                } header: {
                    Text("Heart rate")
                } footer: {
                    Text("The estimate uses 208 minus 0.7 times your age. If you know your real max from a hard effort, set it yourself.")
                }

                Section("Zones") {
                    ForEach(HeartRateZone.allCases) { zone in
                        HStack {
                            Circle().fill(zone.color).frame(width: 12, height: 12)
                            Text("Zone \(zone.rawValue), \(zone.name)")
                            Spacer()
                            Text(range(for: zone)).monospacedDigit().foregroundStyle(.secondary)
                        }
                    }
                }

                Section("Units") {
                    Picker("Distance and speed", selection: $metric) {
                        Text("Miles").tag(false)
                        Text("Kilometers").tag(true)
                    }
                    .pickerStyle(.segmented)
                }

                Section("Apple Health") {
                    Button("Allow saving to Apple Health") {
                        Task { _ = await HealthSaver.shared.requestAuthorization() }
                    }
                }
            }
            .navigationTitle("Settings")
        }
    }

    private func range(for zone: HeartRateZone) -> String {
        let low = zone.lowerBPM(maxHeartRate: effectiveMax)
        let all = HeartRateZone.allCases
        if let next = all.first(where: { $0.rawValue == zone.rawValue + 1 }) {
            return "\(low)–\(next.lowerBPM(maxHeartRate: effectiveMax) - 1)"
        }
        return "\(low)+"
    }
}
