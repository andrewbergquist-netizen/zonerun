import SwiftData
import SwiftUI

struct RunView: View {
    @Environment(HeartRateHub.self) private var hub
    @Environment(WorkoutEngine.self) private var engine
    @Environment(\.modelContext) private var modelContext
    @Environment(\.horizontalSizeClass) private var sizeClass
    @AppStorage(SettingsKey.useMetric) private var metric = false

    @State private var showingSources = false
    @State private var confirmingEnd = false

    private var isWide: Bool { sizeClass == .regular }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 16) {
                    statsGrid
                    ZoneBar(zoneSeconds: engine.zoneSeconds, current: engine.zone)
                    controls
                    actionButtons
                }
                .padding()
            }
            .navigationTitle("Run")
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button { showingSources = true } label: {
                        Label("Heart rate", systemImage: hub.band.isConnected ? "heart.fill" : "heart")
                    }
                }
            }
            .sheet(isPresented: $showingSources) { HeartRateSourcesView() }
            .confirmationDialog("End workout?", isPresented: $confirmingEnd, titleVisibility: .visible) {
                Button("Save workout") { endAndSave() }
                Button("Discard", role: .destructive) { discard() }
                Button("Keep going", role: .cancel) {}
            }
            .onChange(of: engine.state) { _, state in
                UIApplication.shared.isIdleTimerDisabled = state != .idle
            }
        }
    }

    // MARK: - Stats

    private var statsGrid: some View {
        let columns = Array(repeating: GridItem(.flexible(), spacing: 12), count: isWide ? 4 : 2)
        return TimelineView(.periodic(from: .now, by: 1)) { context in
            let live = engine.state == .idle ? hub.current(at: context.date) : (bpm: engine.bpm, source: engine.heartRateSource)
            LazyVGrid(columns: columns, spacing: 12) {
                StatTile(title: "Time", value: Format.duration(engine.elapsed), unit: nil)
                HeartRateTile(bpm: live.bpm, source: live.source,
                              maxHeartRate: engine.state == .idle ? UserDefaults.standard.effectiveMaxHeartRate : engine.maxHeartRate)
                StatTile(title: "Distance", value: Format.distance(engine.distanceMiles, metric: metric), unit: nil)
                StatTile(title: "Pace", value: Format.pace(engine.paceSecondsPerMile, metric: metric),
                         unit: Format.paceUnit(metric: metric))
                StatTile(title: "Speed", value: Format.speed(engine.speedMph, metric: metric),
                         unit: Format.speedUnit(metric: metric))
                StatTile(title: "Incline", value: String(format: "%.1f", engine.inclinePct), unit: "%")
                StatTile(title: "Elevation", value: Format.elevation(engine.elevationFeet, metric: metric), unit: nil)
                StatTile(title: "Avg pace",
                         value: Format.pace(engine.distanceMiles > 0.01 ? engine.elapsed / engine.distanceMiles : nil, metric: metric),
                         unit: Format.paceUnit(metric: metric))
            }
        }
    }

    // MARK: - Speed and incline

    private var controls: some View {
        let layout = isWide ? AnyLayout(HStackLayout(spacing: 12)) : AnyLayout(VStackLayout(spacing: 12))
        return layout {
            AdjusterCard(
                title: "Speed (\(Format.speedUnit(metric: metric)))",
                value: Format.speed(engine.speedMph, metric: metric),
                step: { engine.setSpeed(engine.speedMph + $0 * 0.1) },
                presets: [3, 4, 5, 6, 7, 8, 9, 10],
                presetLabel: { String(format: "%.0f", $0) },
                selectPreset: { engine.setSpeed($0) })
            AdjusterCard(
                title: "Incline (%)",
                value: String(format: "%.1f", engine.inclinePct),
                step: { engine.setIncline(engine.inclinePct + $0 * 0.5) },
                presets: [0, 1, 2, 4, 6, 8, 10, 12],
                presetLabel: { String(format: "%.0f", $0) },
                selectPreset: { engine.setIncline($0) })
        }
    }

    // MARK: - Start, pause, end

    @ViewBuilder
    private var actionButtons: some View {
        HStack(spacing: 12) {
            switch engine.state {
            case .idle:
                BigButton(title: "Start", systemImage: "play.fill", color: .teal) {
                    engine.start(maxHeartRate: UserDefaults.standard.effectiveMaxHeartRate)
                }
            case .running:
                BigButton(title: "Pause", systemImage: "pause.fill", color: .gray) { engine.pause() }
                BigButton(title: "End", systemImage: "stop.fill", color: .red) { confirmingEnd = true }
            case .paused:
                BigButton(title: "Resume", systemImage: "play.fill", color: .teal) { engine.resume() }
                BigButton(title: "End", systemImage: "stop.fill", color: .red) { confirmingEnd = true }
            }
        }
    }

    private func endAndSave() {
        hub.watch.stopWatchWorkout()
        guard let workout = engine.finish() else { return }
        modelContext.insert(workout)
        try? modelContext.save()
        Task {
            if await HealthSaver.shared.save(workout) {
                workout.savedToHealth = true
                try? modelContext.save()
            }
        }
    }

    private func discard() {
        hub.watch.stopWatchWorkout()
        engine.discard()
    }
}

// MARK: - Components

struct StatTile: View {
    let title: String
    let value: String
    let unit: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).font(.subheadline).foregroundStyle(.secondary)
            HStack(alignment: .firstTextBaseline, spacing: 4) {
                Text(value)
                    .font(.system(size: 40, weight: .semibold, design: .rounded))
                    .monospacedDigit()
                    .minimumScaleFactor(0.5)
                    .lineLimit(1)
                if let unit { Text(unit).font(.headline).foregroundStyle(.secondary) }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding()
        .background(.thinMaterial, in: RoundedRectangle(cornerRadius: 16))
    }
}

struct HeartRateTile: View {
    let bpm: Int?
    let source: HeartRateHub.Source
    let maxHeartRate: Int

    var body: some View {
        let zone = bpm.map { HeartRateZone.zone(for: $0, maxHeartRate: maxHeartRate) }
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text("Heart rate").font(.subheadline)
                Spacer()
                if let zone { Text("Zone \(zone.rawValue)").font(.subheadline.bold()) }
            }
            .foregroundStyle(zone == nil ? Color.secondary : Color.white.opacity(0.9))
            HStack(alignment: .firstTextBaseline, spacing: 4) {
                Text(bpm.map(String.init) ?? "--")
                    .font(.system(size: 40, weight: .bold, design: .rounded))
                    .monospacedDigit()
                Text("bpm").font(.headline)
            }
            .foregroundStyle(zone == nil ? Color.primary : Color.white)
            Text(bpm == nil ? "No heart rate source" : source.rawValue)
                .font(.caption)
                .foregroundStyle(zone == nil ? Color.secondary : Color.white.opacity(0.85))
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding()
        .background {
            RoundedRectangle(cornerRadius: 16)
                .fill(zone?.color ?? Color.clear)
                .background(.thinMaterial, in: RoundedRectangle(cornerRadius: 16))
        }
        .animation(.easeInOut(duration: 0.4), value: zone)
    }
}

struct ZoneBar: View {
    let zoneSeconds: [Double]
    let current: HeartRateZone?

    var body: some View {
        HStack(spacing: 8) {
            ForEach(HeartRateZone.allCases) { zone in
                VStack(spacing: 4) {
                    Text(Format.minutes(zoneSeconds[zone.rawValue - 1]))
                        .font(.title2.bold()).monospacedDigit()
                    Text("min").font(.caption2)
                    Text(zone.name).font(.caption)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 10)
                .foregroundStyle(current == zone ? Color.white : Color.primary)
                .background(zone.color.opacity(current == zone ? 1 : 0.25), in: RoundedRectangle(cornerRadius: 12))
            }
        }
    }
}

struct AdjusterCard: View {
    let title: String
    let value: String
    let step: (Double) -> Void
    let presets: [Double]
    let presetLabel: (Double) -> String
    let selectPreset: (Double) -> Void

    var body: some View {
        VStack(spacing: 12) {
            Text(title).font(.headline).frame(maxWidth: .infinity, alignment: .leading)
            HStack {
                StepButton(systemImage: "minus") { step(-1) }
                Text(value)
                    .font(.system(size: 48, weight: .semibold, design: .rounded))
                    .monospacedDigit()
                    .frame(maxWidth: .infinity)
                StepButton(systemImage: "plus") { step(1) }
            }
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 8), count: 4), spacing: 8) {
                ForEach(presets, id: \.self) { p in
                    Button(presetLabel(p)) { selectPreset(p) }
                        .font(.title3.bold())
                        .frame(maxWidth: .infinity, minHeight: 44)
                        .background(.quaternary, in: RoundedRectangle(cornerRadius: 10))
                        .buttonStyle(.plain)
                }
            }
        }
        .padding()
        .background(.thinMaterial, in: RoundedRectangle(cornerRadius: 16))
    }
}

struct StepButton: View {
    let systemImage: String
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: systemImage)
                .font(.title.bold())
                .frame(width: 64, height: 64)
                .background(.quaternary, in: Circle())
        }
        .buttonStyle(.plain)
        .buttonRepeatBehavior(.enabled)
    }
}

struct BigButton: View {
    let title: String
    let systemImage: String
    let color: Color
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Label(title, systemImage: systemImage)
                .font(.title2.bold())
                .frame(maxWidth: .infinity, minHeight: 64)
        }
        .buttonStyle(.borderedProminent)
        .tint(color)
    }
}
