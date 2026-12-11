import Foundation
import Observation

/// Runs a treadmill workout: time, speed and incline you set to match the console,
/// computed distance and elevation, and heart rate zone minutes.
@Observable
final class WorkoutEngine {
    enum State { case idle, running, paused }

    private(set) var state: State = .idle
    private(set) var startDate: Date?
    private(set) var elapsed: TimeInterval = 0
    private(set) var distanceMiles: Double = 0
    private(set) var elevationFeet: Double = 0
    private(set) var bpm: Int?
    private(set) var heartRateSource: HeartRateHub.Source = .none
    private(set) var zoneSeconds: [Double] = Array(repeating: 0, count: 5)
    private(set) var samples: [WorkoutSample] = []
    private(set) var maxHeartRate: Int = 180

    /// Belt speed in mph, set to match the treadmill console.
    private(set) var speedMph: Double = 0
    /// Incline in percent grade, set to match the treadmill console.
    private(set) var inclinePct: Double = 0

    func setSpeed(_ mph: Double) {
        speedMph = (min(max(mph, 0), Self.maxSpeed) * 10).rounded() / 10
        if state != .idle { recordSpeed(at: Date()) }
    }

    struct SpeedReading: Identifiable {
        let date: Date
        let mph: Double
        var id: Date { date }
    }

    /// Speed over roughly the last two minutes of the workout, oldest first, for the live graph.
    private(set) var recentSpeeds: [SpeedReading] = []

    private func recordSpeed(at now: Date) {
        recentSpeeds.append(SpeedReading(date: now, mph: speedMph))
        let cutoff = now.addingTimeInterval(-(HeartRateHub.historyWindow + 5))
        if let firstKept = recentSpeeds.firstIndex(where: { $0.date >= cutoff }), firstKept > 0 {
            recentSpeeds.removeFirst(firstKept)
        }
    }

    func setIncline(_ pct: Double) {
        inclinePct = (min(max(pct, Self.minIncline), Self.maxIncline) * 2).rounded() / 2
    }

    static let maxSpeed = 12.5
    static let minIncline = -3.0
    static let maxIncline = 15.0

    private let hub: HeartRateHub
    private var timer: Timer?
    private var lastTick: Date?
    private var bpmTotal = 0
    private var bpmCount = 0
    private var bpmMax = 0
    private var sourcesUsed = Set<HeartRateHub.Source>()

    init(hub: HeartRateHub) {
        self.hub = hub
    }

    var zone: HeartRateZone? {
        bpm.map { HeartRateZone.zone(for: $0, maxHeartRate: maxHeartRate) }
    }

    /// Current pace in seconds per mile.
    var paceSecondsPerMile: Double? {
        speedMph > 0.1 ? 3600 / speedMph : nil
    }

    func start(maxHeartRate: Int) {
        guard state == .idle else { return }
        self.maxHeartRate = maxHeartRate
        startDate = Date()
        elapsed = 0
        distanceMiles = 0
        elevationFeet = 0
        zoneSeconds = Array(repeating: 0, count: 5)
        samples = []
        bpmTotal = 0; bpmCount = 0; bpmMax = 0
        sourcesUsed = []
        recentSpeeds = []
        state = .running
        lastTick = Date()
        recordSpeed(at: lastTick!)
        startTimer()
    }

    func pause() {
        guard state == .running else { return }
        tick()
        state = .paused
        lastTick = nil
    }

    func resume() {
        guard state == .paused else { return }
        state = .running
        lastTick = Date()
    }

    /// Ends the workout and returns it for saving, or nil if it was too short to keep.
    func finish() -> Workout? {
        guard state != .idle, let startDate else { return nil }
        if state == .running { tick() }
        timer?.invalidate()
        timer = nil
        state = .idle
        lastTick = nil

        guard elapsed >= 30 else { return nil }
        let sourceName = sourcesUsed.contains(.band) ? HeartRateHub.Source.band.rawValue : HeartRateHub.Source.none.rawValue

        return Workout(
            startDate: startDate,
            endDate: Date(),
            duration: elapsed,
            distanceMiles: distanceMiles,
            elevationFeet: elevationFeet,
            averageBPM: bpmCount > 0 ? bpmTotal / bpmCount : nil,
            maxBPM: bpmMax > 0 ? bpmMax : nil,
            zoneSeconds: zoneSeconds,
            maxHeartRate: maxHeartRate,
            heartRateSource: sourceName,
            samples: samples)
    }

    /// Throws away the current workout without saving.
    func discard() {
        timer?.invalidate()
        timer = nil
        state = .idle
        startDate = nil
        lastTick = nil
    }

    private func startTimer() {
        timer?.invalidate()
        let t = Timer(timeInterval: 1, repeats: true) { [weak self] _ in self?.tick() }
        RunLoop.main.add(t, forMode: .common)
        timer = t
    }

    private func tick() {
        let now = Date()
        let reading = hub.current(at: now)
        bpm = reading.bpm
        heartRateSource = reading.source
        if state != .idle { recordSpeed(at: now) }

        guard state == .running, let last = lastTick else { return }
        let dt = now.timeIntervalSince(last)
        lastTick = now
        guard dt > 0, dt < 10 else { return }   // ignore gaps (app suspended)

        elapsed += dt
        let miles = speedMph * dt / 3600
        distanceMiles += miles
        if inclinePct > 0 {
            elevationFeet += miles * 5280 * inclinePct / 100
        }

        if let value = reading.bpm {
            sourcesUsed.insert(reading.source)
            bpmTotal += value
            bpmCount += 1
            bpmMax = max(bpmMax, value)
            let z = HeartRateZone.zone(for: value, maxHeartRate: maxHeartRate)
            zoneSeconds[z.rawValue - 1] += dt
        }

        samples.append(WorkoutSample(t: elapsed, bpm: reading.bpm, speedMph: speedMph, inclinePct: inclinePct))
    }
}
