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
                if isWide {
                    // iPad: a tall heart rate card on the left, everything else on the right.
                    HStack(alignment: .top, spacing: 16) {
                        heartCard
                            .frame(width: 300)
                            .frame(maxHeight: .infinity)
                        VStack(spacing: 16) {
                            statsGrid
                            liveCharts
                            controls
                            actionButtons
                        }
                    }
                    .fixedSize(horizontal: false, vertical: true)
                    .padding()
                } else {
                    VStack(spacing: 16) {
                        heartCard
                        statsGrid
                        liveCharts
                        controls
                        actionButtons
                    }
                    .padding()
                }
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

    private var currentMaxHR: Int {
        engine.state == .idle ? UserDefaults.standard.effectiveMaxHeartRate : engine.maxHeartRate
    }

    private var heartCard: some View {
        TimelineView(.periodic(from: .now, by: 1)) { context in
            let live = engine.state == .idle ? hub.current(at: context.date) : (bpm: engine.bpm, source: engine.heartRateSource)
            HeartRateCard(bpm: live.bpm,
                          maxHeartRate: currentMaxHR,
                          elapsed: engine.elapsed,
                          bandConnected: hub.band.isConnected,
                          compact: !isWide)
        }
    }

    private var statsGrid: some View {
        let columns = Array(repeating: GridItem(.flexible(), spacing: 12), count: isWide ? 3 : 2)
        return LazyVGrid(columns: columns, spacing: 12) {
            StatTile(title: "Distance", value: Format.distance(engine.distanceMiles, metric: metric), unit: nil)
            StatTile(title: "Pace", value: Format.pace(engine.paceSecondsPerMile, metric: metric),
                     unit: Format.paceUnit(metric: metric))
            StatTile(title: "Avg pace",
                     value: Format.pace(engine.distanceMiles > 0.01 ? engine.elapsed / engine.distanceMiles : nil, metric: metric),
                     unit: Format.paceUnit(metric: metric))
            StatTile(title: "Speed", value: Format.speed(engine.speedMph, metric: metric),
                     unit: Format.speedUnit(metric: metric))
            StatTile(title: "Incline", value: String(format: "%.1f", engine.inclinePct), unit: "%")
            StatTile(title: "Elevation", value: Format.elevation(engine.elevationFeet, metric: metric), unit: nil)
        }
    }

    // MARK: - Live graph and zones

    private var liveCharts: some View {
        VStack(spacing: 12) {
            LiveHeartRateChart(readings: hub.recentReadings, speeds: engine.recentSpeeds,
                               maxHeartRate: currentMaxHR, metric: metric)
            CondensedZoneBar(zoneSeconds: engine.zoneSeconds, current: engine.zone)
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

/// The main heart rate card: percent of max heart rate in a ring, bpm, zone, and workout time.
/// The card takes on the current zone's color.
struct HeartRateCard: View {
    let bpm: Int?
    let maxHeartRate: Int
    let elapsed: TimeInterval
    let bandConnected: Bool
    let compact: Bool

    private var percent: Int? {
        guard let bpm, maxHeartRate > 0 else { return nil }
        return Int((Double(bpm) / Double(maxHeartRate) * 100).rounded())
    }

    private var zone: HeartRateZone? {
        bpm.map { HeartRateZone.zone(for: $0, maxHeartRate: maxHeartRate) }
    }

    var body: some View {
        let ink: Color = zone == nil ? .primary : .white
        let quiet: Color = zone == nil ? .secondary : .white.opacity(0.8)
        let ringSize: CGFloat = compact ? 150 : 210

        let content = Group {
            VStack(spacing: compact ? 8 : 14) {
                Text(zone.map { "Zone \($0.rawValue) · \($0.name)" } ?? "Heart rate")
                    .font(.headline)
                    .foregroundStyle(quiet)

                ZStack {
                    Circle().stroke(ink.opacity(0.2), lineWidth: compact ? 14 : 18)
                    Circle()
                        .trim(from: 0, to: min(Double(percent ?? 0) / 100, 1))
                        .stroke(ink, style: StrokeStyle(lineWidth: compact ? 14 : 18, lineCap: .round))
                        .rotationEffect(.degrees(-90))
                        .animation(.easeInOut(duration: 0.6), value: percent)
                    VStack(spacing: 0) {
                        HStack(alignment: .firstTextBaseline, spacing: 2) {
                            Text(percent.map(String.init) ?? "--")
                                .font(.system(size: compact ? 52 : 72, weight: .bold, design: .rounded))
                                .monospacedDigit()
                                .contentTransition(.numericText())
                            Text("%").font(.system(size: compact ? 22 : 30, weight: .semibold, design: .rounded))
                        }
                        Text("of max HR").font(.caption).foregroundStyle(quiet)
                    }
                    .foregroundStyle(ink)
                }
                .frame(width: ringSize, height: ringSize)

                HStack(alignment: .firstTextBaseline, spacing: 4) {
                    Image(systemName: "heart.fill").font(.title3)
                    Text(bpm.map(String.init) ?? "--")
                        .font(.system(size: 32, weight: .semibold, design: .rounded))
                        .monospacedDigit()
                    Text("bpm").font(.headline).foregroundStyle(quiet)
                }
                .foregroundStyle(ink)
            }

            VStack(spacing: 2) {
                Text("Time").font(.headline).foregroundStyle(quiet)
                Text(Format.duration(elapsed))
                    .font(.system(size: compact ? 44 : 56, weight: .bold, design: .rounded))
                    .monospacedDigit()
                    .foregroundStyle(ink)
                if !bandConnected {
                    Text("Tap the heart icon to connect your band")
                        .font(.caption)
                        .foregroundStyle(quiet)
                        .multilineTextAlignment(.center)
                }
            }
        }

        Group {
            if compact {
                HStack(spacing: 16) { content }
            } else {
                VStack(spacing: 24) {
                    content
                    Spacer(minLength: 0)
                }
            }
        }
        .padding(compact ? 16 : 24)
        .frame(maxWidth: .infinity, maxHeight: compact ? nil : .infinity, alignment: .top)
        .background {
            RoundedRectangle(cornerRadius: 24)
                .fill(zone?.color ?? Color.clear)
                .background(.thinMaterial, in: RoundedRectangle(cornerRadius: 24))
        }
        .animation(.easeInOut(duration: 0.5), value: zone)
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
