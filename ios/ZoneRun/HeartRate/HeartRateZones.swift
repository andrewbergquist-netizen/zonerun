import SwiftUI

/// Five heart rate zones as a percent of max heart rate.
/// Boundaries are a common five-zone model and can be tuned in Settings later.
enum HeartRateZone: Int, CaseIterable, Identifiable {
    case recovery = 1, easy, steady, hard, max

    var id: Int { rawValue }

    /// Lower bound as a fraction of max heart rate.
    var lowerFraction: Double {
        switch self {
        case .recovery: return 0.0
        case .easy: return 0.61
        case .steady: return 0.71
        case .hard: return 0.84
        case .max: return 0.92
        }
    }

    var name: String {
        switch self {
        case .recovery: return "Recovery"
        case .easy: return "Easy"
        case .steady: return "Steady"
        case .hard: return "Hard"
        case .max: return "Max"
        }
    }

    var color: Color {
        switch self {
        case .recovery: return Color(red: 0.55, green: 0.60, blue: 0.68)
        case .easy: return Color(red: 0.20, green: 0.55, blue: 0.90)
        case .steady: return Color(red: 0.18, green: 0.70, blue: 0.45)
        case .hard: return Color(red: 0.95, green: 0.70, blue: 0.15)
        case .max: return Color(red: 0.88, green: 0.25, blue: 0.30)
        }
    }

    static func zone(for bpm: Int, maxHeartRate: Int) -> HeartRateZone {
        guard maxHeartRate > 0 else { return .recovery }
        let fraction = Double(bpm) / Double(maxHeartRate)
        return allCases.last(where: { fraction >= $0.lowerFraction }) ?? .recovery
    }

    /// Lowest bpm for this zone at the given max heart rate.
    func lowerBPM(maxHeartRate: Int) -> Int {
        Int((lowerFraction * Double(maxHeartRate)).rounded())
    }
}

enum HeartRateMath {
    /// Tanaka estimate: 208 - 0.7 x age.
    static func estimatedMax(age: Int) -> Int {
        Int((208.0 - 0.7 * Double(age)).rounded())
    }
}
