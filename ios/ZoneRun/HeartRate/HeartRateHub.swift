import Foundation
import Observation

/// Provides the live heart rate from the connected Bluetooth band,
/// plus a rolling window of recent readings for the live graph.
@Observable
final class HeartRateHub {
    enum Source: String {
        case band = "Band"
        case none = "None"
    }

    struct Reading: Identifiable {
        let date: Date
        let bpm: Int
        var id: Date { date }
    }

    let band = BLEHeartRateMonitor()

    /// Readings from roughly the last `historyWindow` seconds, oldest first.
    private(set) var recentReadings: [Reading] = []

    /// How much history the live graph shows.
    static let historyWindow: TimeInterval = 120

    /// Readings older than this are treated as lost contact.
    private let staleAfter: TimeInterval = 5

    init() {
        band.onHeartRate = { [weak self] bpm in
            self?.record(bpm)
        }
    }

    private func record(_ bpm: Int) {
        let now = Date()
        recentReadings.append(Reading(date: now, bpm: bpm))
        // Keep a few extra seconds so the line runs off the left edge smoothly.
        let cutoff = now.addingTimeInterval(-(Self.historyWindow + 5))
        if let firstKept = recentReadings.firstIndex(where: { $0.date >= cutoff }), firstKept > 0 {
            recentReadings.removeFirst(firstKept)
        }
    }

    /// Current reading. Views read this inside a TimelineView or the engine's tick.
    func current(at now: Date = Date()) -> (bpm: Int?, source: Source) {
        if let v = band.bpm, let last = band.lastReading, now.timeIntervalSince(last) < staleAfter {
            return (v, .band)
        }
        return (nil, .none)
    }
}
