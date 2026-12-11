import Foundation
import HealthKit
import Observation

/// Receives live heart rate from the ZoneRun Apple Watch app.
///
/// The watch runs an indoor-run workout session and mirrors it to the paired iPhone
/// (HealthKit workout mirroring, iOS 17 / watchOS 10). Heart rate arrives as small
/// messages over the mirrored session. iPads cannot pair a watch, so on iPad the
/// iPhone forwards these readings with `PeerHeartRateRelay`.
@Observable
final class WatchHeartRateReceiver: NSObject {
    enum Status: Equatable {
        case unavailable
        case idle
        case starting
        case live
        case ended
    }

    private(set) var status: Status = .idle
    private(set) var bpm: Int?
    private(set) var lastReading: Date?

    @ObservationIgnored var onHeartRate: ((Int) -> Void)?

    @ObservationIgnored private let healthStore = HKHealthStore()
    @ObservationIgnored private var mirroredSession: HKWorkoutSession?

    override init() {
        super.init()
        guard HKHealthStore.isHealthDataAvailable() else {
            status = .unavailable
            return
        }
        // Must be set as early as possible so a session the watch starts is not missed.
        healthStore.workoutSessionMirroringStartHandler = { [weak self] session in
            DispatchQueue.main.async {
                guard let self else { return }
                self.mirroredSession = session
                session.delegate = self
                self.status = .live
            }
        }
    }

    /// Whether this device can talk to a watch directly (iPhone only).
    var canUseWatchDirectly: Bool {
        HKHealthStore.isHealthDataAvailable() && UIDeviceIdiom.isPhone
    }

    /// Asks the paired Apple Watch to open ZoneRun and start its heart rate session.
    func startWatchWorkout() {
        guard canUseWatchDirectly else { return }
        status = .starting
        let config = HKWorkoutConfiguration()
        config.activityType = .running
        config.locationType = .indoor
        healthStore.startWatchApp(with: config) { [weak self] success, _ in
            DispatchQueue.main.async {
                if !success { self?.status = .idle }
            }
        }
    }

    /// Ends the watch session. The watch discards its own copy; the iPad or iPhone
    /// app saves the workout to Apple Health with the treadmill distance.
    func stopWatchWorkout() {
        guard let session = mirroredSession else { return }
        Task {
            try? await session.sendToRemoteWorkoutSession(data: WatchMessage.stop.encoded())
        }
        status = .ended
        bpm = nil
    }
}

extension WatchHeartRateReceiver: HKWorkoutSessionDelegate {
    func workoutSession(_ workoutSession: HKWorkoutSession,
                        didChangeTo toState: HKWorkoutSessionState,
                        from fromState: HKWorkoutSessionState,
                        date: Date) {
        DispatchQueue.main.async {
            if toState == .ended || toState == .stopped {
                self.status = .ended
                self.bpm = nil
                self.mirroredSession = nil
            }
        }
    }

    func workoutSession(_ workoutSession: HKWorkoutSession, didFailWithError error: Error) {
        DispatchQueue.main.async {
            self.status = .idle
            self.bpm = nil
        }
    }

    func workoutSession(_ workoutSession: HKWorkoutSession, didReceiveDataFromRemoteWorkoutSession data: [Data]) {
        for item in data {
            guard case .heartRate(let value)? = WatchMessage(data: item) else { continue }
            DispatchQueue.main.async {
                self.bpm = value
                self.lastReading = Date()
                self.status = .live
                self.onHeartRate?(value)
            }
        }
    }

    func workoutSession(_ workoutSession: HKWorkoutSession, didDisconnectFromRemoteDeviceWithError error: Error?) {
        DispatchQueue.main.async {
            self.status = .ended
            self.bpm = nil
            self.mirroredSession = nil
        }
    }
}

/// Tiny wire format shared with the watch app (duplicated in ZoneRunWatch).
enum WatchMessage {
    case heartRate(Int)
    case stop

    init?(data: Data) {
        guard let first = data.first else { return nil }
        switch first {
        case 0x01 where data.count >= 3:
            let bytes = [UInt8](data)
            self = .heartRate(Int(UInt16(bytes[1]) | (UInt16(bytes[2]) << 8)))
        case 0x02:
            self = .stop
        default:
            return nil
        }
    }

    func encoded() -> Data {
        switch self {
        case .heartRate(let bpm):
            let v = UInt16(clamping: bpm)
            return Data([0x01, UInt8(v & 0xFF), UInt8(v >> 8)])
        case .stop:
            return Data([0x02])
        }
    }
}
