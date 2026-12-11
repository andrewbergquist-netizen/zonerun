import Foundation
import HealthKit
import Observation

/// Runs an indoor-run session on the watch purely to read heart rate, and mirrors it
/// to the iPhone, which records the real workout with treadmill distance.
@MainActor
@Observable
final class WatchWorkoutManager: NSObject {
    static let shared = WatchWorkoutManager()

    static var defaultConfiguration: HKWorkoutConfiguration {
        let c = HKWorkoutConfiguration()
        c.activityType = .running
        c.locationType = .indoor
        return c
    }

    private(set) var isRunning = false
    private(set) var mirrored = false
    private(set) var bpm: Int?

    @ObservationIgnored private let store = HKHealthStore()
    @ObservationIgnored private var session: HKWorkoutSession?
    @ObservationIgnored private var builder: HKLiveWorkoutBuilder?

    func start(configuration: HKWorkoutConfiguration) async {
        guard !isRunning else { return }
        do {
            try await store.requestAuthorization(toShare: [HKObjectType.workoutType()],
                                                 read: [HKQuantityType(.heartRate)])
            let session = try HKWorkoutSession(healthStore: store, configuration: configuration)
            let builder = session.associatedWorkoutBuilder()
            builder.dataSource = HKLiveWorkoutDataSource(healthStore: store, workoutConfiguration: configuration)
            session.delegate = self
            builder.delegate = self
            self.session = session
            self.builder = builder

            let now = Date()
            session.startActivity(with: now)
            try await builder.beginCollection(at: now)
            isRunning = true
            try await session.startMirroringToCompanionDevice()
            mirrored = true
        } catch {
            stop()
        }
    }

    /// Ends the session without saving: the iPhone or iPad saves the workout.
    func stop() {
        session?.end()
        builder?.discardWorkout()
        session = nil
        builder = nil
        isRunning = false
        mirrored = false
        bpm = nil
    }

    private func send(bpm: Int) {
        guard let session else { return }
        let v = UInt16(clamping: bpm)
        let data = Data([0x01, UInt8(v & 0xFF), UInt8(v >> 8)])
        Task { try? await session.sendToRemoteWorkoutSession(data: data) }
    }
}

extension WatchWorkoutManager: HKWorkoutSessionDelegate {
    nonisolated func workoutSession(_ workoutSession: HKWorkoutSession, didChangeTo toState: HKWorkoutSessionState,
                                    from fromState: HKWorkoutSessionState, date: Date) {
        if toState == .ended {
            Task { @MainActor in
                self.isRunning = false
                self.mirrored = false
            }
        }
    }

    nonisolated func workoutSession(_ workoutSession: HKWorkoutSession, didFailWithError error: Error) {
        Task { @MainActor in self.stop() }
    }

    nonisolated func workoutSession(_ workoutSession: HKWorkoutSession, didReceiveDataFromRemoteWorkoutSession data: [Data]) {
        // 0x02 = stop, sent by the iPhone when the run ends.
        if data.contains(where: { $0.first == 0x02 }) {
            Task { @MainActor in self.stop() }
        }
    }

    nonisolated func workoutSession(_ workoutSession: HKWorkoutSession, didDisconnectFromRemoteDeviceWithError error: Error?) {
        Task { @MainActor in self.mirrored = false }
    }
}

extension WatchWorkoutManager: HKLiveWorkoutBuilderDelegate {
    nonisolated func workoutBuilderDidCollectEvent(_ workoutBuilder: HKLiveWorkoutBuilder) {}

    nonisolated func workoutBuilder(_ workoutBuilder: HKLiveWorkoutBuilder, didCollectDataOf collectedTypes: Set<HKSampleType>) {
        let hr = HKQuantityType(.heartRate)
        guard collectedTypes.contains(hr),
              let quantity = workoutBuilder.statistics(for: hr)?.mostRecentQuantity() else { return }
        let value = Int(quantity.doubleValue(for: HKUnit.count().unitDivided(by: .minute())).rounded())
        Task { @MainActor in
            self.bpm = value
            self.send(bpm: value)
        }
    }
}
