import Charts
import SwiftData
import SwiftUI

struct HistoryView: View {
    @Query(sort: \Workout.startDate, order: .reverse) private var workouts: [Workout]
    @Environment(\.modelContext) private var modelContext
    @AppStorage(SettingsKey.useMetric) private var metric = false
    @State private var selection: Workout?

    var body: some View {
        NavigationSplitView {
            List(selection: $selection) {
                if !workouts.isEmpty { totalsSection }
                Section("Workouts") {
                    ForEach(workouts) { workout in
                        NavigationLink(value: workout) { WorkoutRow(workout: workout, metric: metric) }
                    }
                    .onDelete { offsets in
                        for i in offsets { modelContext.delete(workouts[i]) }
                        try? modelContext.save()
                    }
                }
            }
            .navigationTitle("History")
            .overlay {
                if workouts.isEmpty {
                    ContentUnavailableView("No workouts yet", systemImage: "figure.run",
                                           description: Text("Finished runs show up here."))
                }
            }
        } detail: {
            if let selection {
                WorkoutDetailView(workout: selection)
            } else {
                ContentUnavailableView("Pick a workout", systemImage: "chart.xyaxis.line")
            }
        }
    }

    private var totalsSection: some View {
        let weekAgo = Calendar.current.date(byAdding: .day, value: -7, to: Date()) ?? Date()
        let week = workouts.filter { $0.startDate >= weekAgo }
        let miles = week.reduce(0) { $0 + $1.distanceMiles }
        let time = week.reduce(0) { $0 + $1.duration }
        let hardSeconds = week.reduce(0.0) { $0 + $1.zoneSeconds[3] + $1.zoneSeconds[4] }
        return Section("Last 7 days") {
            LabeledContent("Workouts", value: "\(week.count)")
            LabeledContent("Distance", value: Format.distance(miles, metric: metric))
            LabeledContent("Time", value: Format.duration(time))
            LabeledContent("Minutes in zones 4 and 5", value: Format.minutes(hardSeconds))
        }
    }
}

struct WorkoutRow: View {
    let workout: Workout
    let metric: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(workout.startDate, format: .dateTime.weekday(.wide).month().day().hour().minute())
                .font(.headline)
            HStack(spacing: 12) {
                Text(Format.duration(workout.duration))
                Text(Format.distance(workout.distanceMiles, metric: metric))
                if let avg = workout.averageBPM { Text("\(avg) bpm avg") }
            }
            .font(.subheadline)
            .foregroundStyle(.secondary)
            .monospacedDigit()
        }
    }
}

struct WorkoutDetailView: View {
    let workout: Workout
    @AppStorage(SettingsKey.useMetric) private var metric = false

    var body: some View {
        let samples = workout.samples
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 150), spacing: 12)], spacing: 12) {
                    StatTile(title: "Time", value: Format.duration(workout.duration), unit: nil)
                    StatTile(title: "Distance", value: Format.distance(workout.distanceMiles, metric: metric), unit: nil)
                    StatTile(title: "Avg pace", value: Format.pace(workout.averagePaceSecondsPerMile, metric: metric),
                             unit: Format.paceUnit(metric: metric))
                    StatTile(title: "Elevation", value: Format.elevation(workout.elevationFeet, metric: metric), unit: nil)
                    StatTile(title: "Avg HR", value: workout.averageBPM.map(String.init) ?? "--", unit: "bpm")
                    StatTile(title: "Max HR", value: workout.maxBPM.map(String.init) ?? "--", unit: "bpm")
                }

                Text("Heart rate").font(.title3.bold())
                if samples.contains(where: { $0.bpm != nil }) {
                    Chart {
                        ForEach(HeartRateZone.allCases.dropFirst()) { zone in
                            RuleMark(y: .value("Zone", zone.lowerBPM(maxHeartRate: workout.maxHeartRate)))
                                .foregroundStyle(zone.color.opacity(0.35))
                                .lineStyle(StrokeStyle(lineWidth: 1, dash: [4, 4]))
                        }
                        ForEach(samples.filter { $0.bpm != nil }, id: \.t) { s in
                            LineMark(x: .value("Minutes", s.t / 60), y: .value("BPM", s.bpm ?? 0))
                                .foregroundStyle(.red)
                                .interpolationMethod(.monotone)
                        }
                    }
                    .chartXAxisLabel("minutes")
                    .frame(height: 220)
                } else {
                    Text("No heart rate was recorded.").foregroundStyle(.secondary)
                }

                Text("Speed and incline").font(.title3.bold())
                Chart(samples, id: \.t) { s in
                    LineMark(x: .value("Minutes", s.t / 60), y: .value("Speed", s.speedMph), series: .value("Metric", "Speed (mph)"))
                        .foregroundStyle(by: .value("Metric", "Speed (mph)"))
                    LineMark(x: .value("Minutes", s.t / 60), y: .value("Incline", s.inclinePct), series: .value("Metric", "Incline (%)"))
                        .foregroundStyle(by: .value("Metric", "Incline (%)"))
                }
                .chartXAxisLabel("minutes")
                .frame(height: 180)

                Text("Time in zones").font(.title3.bold())
                Chart(HeartRateZone.allCases) { zone in
                    BarMark(x: .value("Minutes", workout.zoneSeconds[zone.rawValue - 1] / 60),
                            y: .value("Zone", "\(zone.rawValue) \(zone.name)"))
                        .foregroundStyle(zone.color)
                        .annotation(position: .trailing) {
                            Text(Format.minutes(workout.zoneSeconds[zone.rawValue - 1])).font(.caption)
                        }
                }
                .chartXAxisLabel("minutes")
                .frame(height: 200)

                HStack {
                    Label(workout.heartRateSource, systemImage: "heart")
                    Spacer()
                    if workout.savedToHealth {
                        Label("Saved to Apple Health", systemImage: "checkmark.circle")
                    }
                }
                .font(.footnote)
                .foregroundStyle(.secondary)
            }
            .padding()
        }
        .navigationTitle(Text(workout.startDate, format: .dateTime.month().day().hour().minute()))
    }
}
