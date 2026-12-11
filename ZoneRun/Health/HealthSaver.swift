import Foundation
import HealthKit

/// Saves finished workouts to Apple Health as indoor runs with distance and heart rate.
final class HealthSaver {
    static let shared = HealthSaver()
    private let store = HKHealthStore()

    var isAvailable: Bool { HKHealthStore.isHealthDataAvailable() }

    private var shareTypes: Set<HKSampleType> {
        [HKObjectType.workoutType(),
         HKQuantityType(.heartRate),
         HKQuantityType(.distanceWalkingRunning)]
    }

    private var readTypes: Set<HKObjectType> {
        [HKQuantityType(.heartRate), HKObjectType.workoutType()]
    }

    func requestAuthorization() async -> Bool {
        guard isAvailable else { return false }
        do {
            try await store.requestAuthorization(toShare: shareTypes, read: readTypes)
            return true
        } catch {
            return false
        }
    }

    /// Returns true when the workout was written.
    func save(_ workout: Workout) async -> Bool {
        guard isAvailable, await requestAuthorization() else { return false }

        let config = HKWorkoutConfiguration()
        config.activityType = .running
        config.locationType = .indoor
        let builder = HKWorkoutBuilder(healthStore: store, configuration: config, device: .local())

        do {
            try await builder.beginCollection(at: workout.startDate)

            var samples: [HKSample] = []
            let distance = HKQuantitySample(
                type: HKQuantityType(.distanceWalkingRunning),
                quantity: HKQuantity(unit: .mile(), doubleValue: workout.distanceMiles),
                start: workout.startDate,
                end: workout.endDate)
            samples.append(distance)

            // Heart rate every 5 seconds is plenty for Health and keeps the write small.
            let bpmUnit = HKUnit.count().unitDivided(by: .minute())
            let recorded = workout.samples
            for s in stride(from: 0, to: recorded.count, by: 5) {
                let sample = recorded[s]
                guard let bpm = sample.bpm else { continue }
                let time = workout.startDate.addingTimeInterval(sample.t)
                guard time <= workout.endDate else { break }
                samples.append(HKQuantitySample(
                    type: HKQuantityType(.heartRate),
                    quantity: HKQuantity(unit: bpmUnit, doubleValue: Double(bpm)),
                    start: time, end: time))
            }

            try await builder.addSamples(samples)
            try await builder.addMetadata([
                HKMetadataKeyIndoorWorkout: true,
                "ZoneRunElevationFeet": workout.elevationFeet
            ])
            try await builder.endCollection(at: workout.endDate)
            _ = try await builder.finishWorkout()
            return true
        } catch {
            builder.discardWorkout()
            return false
        }
    }
}
