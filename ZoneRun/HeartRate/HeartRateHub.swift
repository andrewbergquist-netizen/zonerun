import Foundation
import Observation

/// Provides the live heart rate from the connected Bluetooth band.
@Observable
final class HeartRateHub {
    enum Source: String {
        case band = "Band"
        case none = "None"
    }

    let band = BLEHeartRateMonitor()

    /// Readings older than this are treated as lost contact.
    private let staleAfter: TimeInterval = 5

    /// Current reading. Views read this inside a TimelineView or the engine's tick.
    func current(at now: Date = Date()) -> (bpm: Int?, source: Source) {
        if let v = band.bpm, let last = band.lastReading, now.timeIntervalSince(last) < staleAfter {
            return (v, .band)
        }
        return (nil, .none)
    }
}
