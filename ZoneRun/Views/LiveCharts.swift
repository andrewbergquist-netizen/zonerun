import Charts
import SwiftUI

/// Rolling heart rate line for the last two minutes, over tinted zone bands.
/// The newest reading sits at the left edge and older readings scroll off to the right.
struct LiveHeartRateChart: View {
    let readings: [HeartRateHub.Reading]
    let maxHeartRate: Int

    private let window = HeartRateHub.historyWindow

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Heart rate, last 2 minutes").font(.headline)
            TimelineView(.periodic(from: .now, by: 1)) { context in
                chart(now: context.date)
            }
            .frame(minHeight: 160)
        }
        .padding()
        .background(.thinMaterial, in: RoundedRectangle(cornerRadius: 16))
    }

    private struct Point: Identifiable {
        let secondsAgo: Double
        let bpm: Int
        let segment: Int
        var id: String { "\(segment)-\(secondsAgo)" }
    }

    /// Readings as x = seconds before now (0 = now, at the left), split where contact was lost
    /// so the line doesn't bridge a gap.
    private func points(now: Date) -> [Point] {
        var result: [Point] = []
        var segment = 0
        var previous: Date?
        for r in readings {
            if let previous, r.date.timeIntervalSince(previous) > 5 { segment += 1 }
            previous = r.date
            let x = now.timeIntervalSince(r.date)
            if x >= 0 && x <= window + 5 {
                result.append(Point(secondsAgo: x, bpm: r.bpm, segment: segment))
            }
        }
        return result
    }

    private func yDomain(_ pts: [Point]) -> ClosedRange<Int> {
        let floor = Int(0.5 * Double(maxHeartRate))
        let ceiling = maxHeartRate + 5
        let lo = min(floor, (pts.map(\.bpm).min() ?? floor) - 5)
        let hi = max(ceiling, (pts.map(\.bpm).max() ?? ceiling) + 5)
        return lo...hi
    }

    @ViewBuilder
    private func chart(now: Date) -> some View {
        let pts = points(now: now)
        let domain = yDomain(pts)
        Chart {
            ForEach(HeartRateZone.allCases) { zone in
                let low = max(zone.lowerBPM(maxHeartRate: maxHeartRate), domain.lowerBound)
                let high = zone == .max
                    ? domain.upperBound
                    : HeartRateZone(rawValue: zone.rawValue + 1)!.lowerBPM(maxHeartRate: maxHeartRate)
                RectangleMark(xStart: .value("Start", 0), xEnd: .value("End", window),
                              yStart: .value("Low", low), yEnd: .value("High", high))
                    .foregroundStyle(zone.color.opacity(0.14))
            }
            ForEach(pts) { p in
                LineMark(x: .value("Seconds", p.secondsAgo), y: .value("BPM", p.bpm),
                         series: .value("Segment", p.segment))
                    .foregroundStyle(Color.primary)
                    .lineStyle(StrokeStyle(lineWidth: 2.5, lineCap: .round, lineJoin: .round))
                    .interpolationMethod(.monotone)
            }
            if let last = pts.last, last.secondsAgo < 5 {
                PointMark(x: .value("Seconds", last.secondsAgo), y: .value("BPM", last.bpm))
                    .foregroundStyle(HeartRateZone.zone(for: last.bpm, maxHeartRate: maxHeartRate).color)
                    .symbolSize(90)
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
        .chartYAxis { AxisMarks(position: .trailing) }
        .chartLegend(.hidden)
        .overlay {
            if pts.isEmpty {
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
