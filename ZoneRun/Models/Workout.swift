import Foundation
import SwiftData

/// One second-by-second reading taken during a run.
struct WorkoutSample: Codable, Hashable {
    /// Seconds since the workout started (excluding paused time).
    var t: Double
    /// Beats per minute, or nil when no heart rate source was connected.
    var bpm: Int?
    /// Belt speed in miles per hour.
    var speedMph: Double
    /// Incline in percent grade.
    var inclinePct: Double
}

/// A finished treadmill workout, stored on device with SwiftData.
@Model
final class Workout {
    var startDate: Date
    var endDate: Date
    /// Active seconds, excluding pauses.
    var duration: Double
    var distanceMiles: Double
    /// Vertical gain in feet.
    var elevationFeet: Double
    var averageBPM: Int?
    var maxBPM: Int?
    /// Seconds spent in zones 1 to 5, index 0 = zone 1.
    var zoneSeconds: [Double]
    /// Max heart rate in effect when this workout was recorded.
    var maxHeartRate: Int
    /// Which heart rate source was used ("Band", "Apple Watch", or "None").
    var heartRateSource: String
    var savedToHealth: Bool
    @Attribute(.externalStorage) var samplesData: Data

    init(startDate: Date,
         endDate: Date,
         duration: Double,
         distanceMiles: Double,
         elevationFeet: Double,
         averageBPM: Int?,
         maxBPM: Int?,
         zoneSeconds: [Double],
         maxHeartRate: Int,
         heartRateSource: String,
         samples: [WorkoutSample]) {
        self.startDate = startDate
        self.endDate = endDate
        self.duration = duration
        self.distanceMiles = distanceMiles
        self.elevationFeet = elevationFeet
        self.averageBPM = averageBPM
        self.maxBPM = maxBPM
        self.zoneSeconds = zoneSeconds
        self.maxHeartRate = maxHeartRate
        self.heartRateSource = heartRateSource
        self.savedToHealth = false
        self.samplesData = (try? JSONEncoder().encode(samples)) ?? Data()
    }

    var samples: [WorkoutSample] {
        (try? JSONDecoder().decode([WorkoutSample].self, from: samplesData)) ?? []
    }

    /// Average pace in seconds per mile, or nil if no distance.
    var averagePaceSecondsPerMile: Double? {
        distanceMiles > 0.01 ? duration / distanceMiles : nil
    }
}
