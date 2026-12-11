import Foundation
import Observation

/// Picks one live heart rate from whichever sources are available.
/// Priority: the band connected to this device, then the watch on this iPhone,
/// then a reading relayed from your other device.
@Observable
final class HeartRateHub {
    enum Source: String {
        case band = "Band"
        case watch = "Apple Watch"
        case relay = "Apple Watch via iPhone"
        case none = "None"
    }

    let band = BLEHeartRateMonitor()
    let watch = WatchHeartRateReceiver()
    let relay = PeerHeartRateRelay()

    /// Readings older than this are treated as lost contact.
    private let staleAfter: TimeInterval = 5

    init() {
        // An iPhone receiving watch readings passes them on to the iPad.
        watch.onHeartRate = { [weak self] bpm in
            self?.relay.send(bpm: bpm)
        }
        relay.start()
    }

    private func fresh(_ date: Date?, now: Date) -> Bool {
        guard let date else { return false }
        return now.timeIntervalSince(date) < staleAfter
    }

    /// Current best reading. Views read this inside a TimelineView or the engine's tick.
    func current(at now: Date = Date()) -> (bpm: Int?, source: Source) {
        if let v = band.bpm, fresh(band.lastReading, now: now) { return (v, .band) }
        if let v = watch.bpm, fresh(watch.lastReading, now: now) { return (v, .watch) }
        if let v = relay.bpm, fresh(relay.lastReading, now: now) { return (v, .relay) }
        return (nil, .none)
    }
}
