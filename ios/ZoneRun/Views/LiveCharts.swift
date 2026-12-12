import Charts
import SwiftUI

/// Rolling heart rate and speed for the last two minutes, over zone bands.
/// The newest reading sits at the left edge and older readings scroll off to the right.
/// Heart rate uses the right-hand scale (bpm); speed uses the left-hand scale.
struct LiveHeartRateChart: View {
    let readings: [HeartRateHub.Reading]
    let speeds: [WorkoutEngine.SpeedReading]
    let maxHeartRate: Int
    let metric: Bool

    private let window = HeartRateHub.historyWindow
    static let speedColor = Color(red: 0.86, green: 0.05, blue: 0.10)

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 16) {
                Text("Last 2 minutes").font(.headline)
                Spacer()
                legend(color: .primary, label: "Heart rate (bpm)")
                legend(color: Self.speedColor, label: "Speed (\(Format.speedUnit(metric: metric)))")
            }
            TimelineView(.periodic(from: .now, by: 1)) { context in
                chart(now: context.date)
            }
            .frame(minHeight: 180)
        }
        .padding()
        .background(.thinMaterial, in: RoundedRectangle(cornerRadius: 16))
    }

    private func legend(color: Color, label: String) -> some View {
        HStack(spacing: 6) {
            RoundedRectangle(cornerRadius: 2).fill(color).frame(width: 18, height: 4)
            Text(label).font(.caption).foregroundStyle(.secondary)
        }
    }

    private struct Point: Identifiable {
        let secondsAgo: Double
        let value: Double
        let segment: Int
        var id: String { "\(segment)-\(secondsAgo)" }
    }

    /// Readings as x = seconds before now (0 = now, at the left), split where contact was lost
    /// so the line doesn't bridge a gap.
    private func points<T>(_ items: [T], date: (T) -> Date, value: (T) -> Double, now: Date) -> [Point] {
        var result: [Point] = []
        var segment = 0
        var previous: Date?
        for item in items {
            let d = date(item)
            if let previous, d.timeIntervalSince(previous) > 5 { segment += 1 }
            previous = d
            let x = now.timeIntervalSince(d)
            if x >= 0 && x <= window + 5 {
                result.append(Point(secondsAgo: x, value: value(item), segment: segment))
            }
        }
        return result
    }

    // Speed scale: the left axis runs from 0 to this many display units.
    private var speedTopDisplay: Double { metric ? 20 : 12 }
    private var speedTicksDisplay: [Double] { metric ? [0, 5, 10, 15, 20] : [0, 3, 6, 9, 12] }
    private func mphToDisplay(_ mph: Double) -> Double { metric ? mph * 1.609344 : mph }

    private func yDomain(_ hr: [Point]) -> ClosedRange<Double> {
        let floor = 0.5 * Double(maxHeartRate)
        let ceiling = Double(maxHeartRate + 5)
        let lo = min(floor, (hr.map(\.value).min() ?? floor) - 5)
        let hi = max(ceiling, (hr.map(\.value).max() ?? ceiling) + 5)
        return lo...hi
    }

    @ViewBuilder
    private func chart(now: Date) -> some View {
        let hr = points(readings, date: \.date, value: { Double($0.bpm) }, now: now)
        let domain = yDomain(hr)
        let span = domain.upperBound - domain.lowerBound
        // Speed is drawn in the bpm coordinate space, scaled so 0 sits at the bottom
        // and the top of the speed scale sits at the top.
        let speedToY: (Double) -> Double = { display in
            domain.lowerBound + min(display, speedTopDisplay) / speedTopDisplay * span
        }
        let sp = points(speeds, date: \.date, value: { speedToY(mphToDisplay($0.mph)) }, now: now)

        Chart {
            // Zone bands, strong enough to read at a glance, with a solid edge between zones.
            ForEach(HeartRateZone.allCases) { zone in
                let low = max(Double(zone.lowerBPM(maxHeartRate: maxHeartRate)), domain.lowerBound)
                let high = zone == .max
                    ? domain.upperBound
                    : Double(HeartRateZone(rawValue: zone.rawValue + 1)!.lowerBPM(maxHeartRate: maxHeartRate))
                RectangleMark(xStart: .value("Start", 0.0), xEnd: .value("End", window),
                              yStart: .value("Low", low), yEnd: .value("High", high))
                    .foregroundStyle(zone.color.opacity(0.38))
                if zone != .recovery {
                    RuleMark(y: .value("Edge", low))
                        .foregroundStyle(zone.color)
                        .lineStyle(StrokeStyle(lineWidth: 1.5))
                }
            }

            // Speed: a white halo under a red line keeps it readable over the red top zone.
            ForEach(sp) { p in
                LineMark(x: .value("Seconds", p.secondsAgo), y: .value("Value", p.value),
                         series: .value("Series", "speed-halo-\(p.segment)"))
                    .foregroundStyle(Color.white.opacity(0.9))
                    .lineStyle(StrokeStyle(lineWidth: 6, lineCap: .round, lineJoin: .round))
            }
            ForEach(sp) { p in
                LineMark(x: .value("Seconds", p.secondsAgo), y: .value("Value", p.value),
                         series: .value("Series", "speed-\(p.segment)"))
                    .foregroundStyle(Self.speedColor)
                    .lineStyle(StrokeStyle(lineWidth: 3, lineCap: .round, lineJoin: .round))
            }

            // Heart rate on top.
            ForEach(hr) { p in
                LineMark(x: .value("Seconds", p.secondsAgo), y: .value("Value", p.value),
                         series: .value("Series", "hr-\(p.segment)"))
                    .foregroundStyle(Color.primary)
                    .lineStyle(StrokeStyle(lineWidth: 3, lineCap: .round, lineJoin: .round))
                    .interpolationMethod(.monotone)
            }
            if let latest = hr.last, latest.secondsAgo < 5 {
                PointMark(x: .value("Seconds", latest.secondsAgo), y: .value("Value", latest.value))
                    .foregroundStyle(HeartRateZone.zone(for: Int(latest.value), maxHeartRate: maxHeartRate).color)
                    .symbolSize(110)
            }
        }
        .chartXScale(domain: 0...window)
        .chartYScale(domain: domain)
        .chartXAxis {
            AxisMarks(values: [0, 30, 60, 90, 120]) { value in
                AxisGridLine()
                AxisValueLabel {
                    if let s = value.as(Double.self) {
                        Text(s == 0 ? "now" : "\(Int(s))s ago")
                    }
                }
            }
        }
        .chartYAxis {
            AxisMarks(position: .trailing)
            AxisMarks(position: .leading, values: speedTicksDisplay.map(speedToY)) { value in
                AxisValueLabel {
                    if let y = value.as(Double.self) {
                        Text(String(format: "%.0f", (y - domain.lowerBound) / span * speedTopDisplay))
                            .foregroundStyle(Self.speedColor)
                    }
                }
            }
        }
        .chartLegend(.hidden)
        .overlay {
            if hr.isEmpty && sp.isEmpty {
                Text("Connect your band to see heart rate here")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
            }
        }
    }
}

/// One horizontal bar split by time in each zone, with minutes underneath.
struct CondensedZoneBar: View {
    let zoneSeconds: [Double]
    let current: HeartRateZone?

    private var total: Double { zoneSeconds.reduce(0, +) }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("Time in zones").font(.headline)
                Spacer()
                Text("\(Format.minutes(total)) min").font(.subheadline).foregroundStyle(.secondary).monospacedDigit()
            }
            GeometryReader { geo in
                let used = zoneSeconds.filter { $0 > 0 }.count
                let barWidth = geo.size.width - 2 * Double(max(used - 1, 0))
                HStack(spacing: 2) {
                    if total <= 0 {
                        Capsule().fill(.quaternary)
                    } else {
                        ForEach(HeartRateZone.allCases) { zone in
                            let seconds = zoneSeconds[zone.rawValue - 1]
                            if seconds > 0 {
                                Rectangle()
                                    .fill(zone.color)
                                    .frame(width: max(3, barWidth * seconds / total))
                            }
                        }
                    }
                }
                .clipShape(Capsule())
            }
            .frame(height: 22)
            .animation(.easeInOut(duration: 0.5), value: zoneSeconds)

            HStack(spacing: 0) {
                ForEach(HeartRateZone.allCases) { zone in
                    HStack(spacing: 4) {
                        Circle().fill(zone.color).frame(width: 8, height: 8)
                        Text("Z\(zone.rawValue)").font(.caption.bold())
                        Text("\(Format.minutes(zoneSeconds[zone.rawValue - 1]))m")
                            .font(.caption).monospacedDigit()
                    }
                    .padding(.horizontal, 6)
                    .padding(.vertical, 3)
                    .background(current == zone ? zone.color.opacity(0.25) : .clear, in: Capsule())
                    .frame(maxWidth: .infinity)
                }
            }
        }
        .padding()
        .background(.thinMaterial, in: RoundedRectangle(cornerRadius: 16))
    }
}
