import Foundation

enum Format {
    static func duration(_ seconds: Double) -> String {
        let s = Int(seconds.rounded(.down))
        let h = s / 3600, m = (s % 3600) / 60, sec = s % 60
        return h > 0 ? String(format: "%d:%02d:%02d", h, m, sec) : String(format: "%d:%02d", m, sec)
    }

    /// Distance in the chosen unit, from miles.
    static func distance(_ miles: Double, metric: Bool) -> String {
        metric ? String(format: "%.2f km", miles * 1.609344) : String(format: "%.2f mi", miles)
    }

    static func speed(_ mph: Double, metric: Bool) -> String {
        metric ? String(format: "%.1f", mph * 1.609344) : String(format: "%.1f", mph)
    }

    static func speedUnit(metric: Bool) -> String { metric ? "km/h" : "mph" }

    /// Pace from seconds per mile.
    static func pace(_ secondsPerMile: Double?, metric: Bool) -> String {
        guard let spm = secondsPerMile, spm.isFinite, spm < 3600 else { return "--:--" }
        let value = metric ? spm / 1.609344 : spm
        let s = Int(value.rounded())
        return String(format: "%d:%02d", s / 60, s % 60)
    }

    static func paceUnit(metric: Bool) -> String { metric ? "/km" : "/mi" }

    static func elevation(_ feet: Double, metric: Bool) -> String {
        metric ? String(format: "%.0f m", feet * 0.3048) : String(format: "%.0f ft", feet)
    }

    static func minutes(_ seconds: Double) -> String {
        String(format: "%.0f", (seconds / 60).rounded())
    }
}
