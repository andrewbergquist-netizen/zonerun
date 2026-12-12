import CoreBluetooth
import Foundation
import Observation

/// Connects to any standard Bluetooth heart rate monitor (service 0x180D),
/// including the Bluetooth versions of Orangetheory bands.
@Observable
final class BLEHeartRateMonitor: NSObject {
    struct DiscoveredDevice: Identifiable, Hashable {
        let id: UUID
        let name: String
        var rssi: Int
    }

    enum Status: Equatable {
        case bluetoothOff
        case unauthorized
        case idle
        case scanning
        case connecting(String)
        case connected(String)
    }

    private(set) var status: Status = .idle
    private(set) var discovered: [DiscoveredDevice] = []
    private(set) var bpm: Int?
    private(set) var lastReading: Date?
    private(set) var batteryPercent: Int?

    /// Called on the main queue for every heart rate notification.
    @ObservationIgnored var onHeartRate: ((Int) -> Void)?

    @ObservationIgnored private var central: CBCentralManager!
    @ObservationIgnored private var peripheral: CBPeripheral?
    @ObservationIgnored private var peripheralsByID: [UUID: CBPeripheral] = [:]
    @ObservationIgnored private var wantsScan = false

    private static let heartRateService = CBUUID(string: "180D")
    private static let heartRateMeasurement = CBUUID(string: "2A37")
    private static let batteryService = CBUUID(string: "180F")
    private static let batteryLevel = CBUUID(string: "2A19")
    private static let savedDeviceKey = "savedHeartRateDeviceID"

    var savedDeviceID: UUID? {
        UserDefaults.standard.string(forKey: Self.savedDeviceKey).flatMap(UUID.init)
    }

    var isConnected: Bool {
        if case .connected = status { return true }
        return false
    }

    override init() {
        super.init()
        central = CBCentralManager(delegate: self, queue: .main,
                                   options: [CBCentralManagerOptionShowPowerAlertKey: true])
    }

    func startScan() {
        wantsScan = true
        guard central.state == .poweredOn else { return }
        discovered = []
        status = .scanning
        // Also list monitors that are already connected to this device by the system.
        for p in central.retrieveConnectedPeripherals(withServices: [Self.heartRateService]) {
            remember(p, rssi: 0)
        }
        central.scanForPeripherals(withServices: [Self.heartRateService],
                                   options: [CBCentralManagerScanOptionAllowDuplicatesKey: false])
    }

    func stopScan() {
        wantsScan = false
        if central.isScanning { central.stopScan() }
        if status == .scanning { status = .idle }
    }

    func connect(to device: DiscoveredDevice) {
        guard let p = peripheralsByID[device.id] else { return }
        connect(p)
    }

    func disconnect(forget: Bool = false) {
        if let p = peripheral { central.cancelPeripheralConnection(p) }
        peripheral = nil
        bpm = nil
        status = .idle
        if forget { UserDefaults.standard.removeObject(forKey: Self.savedDeviceKey) }
    }

    /// Reconnects to the last used band without scanning, if it is nearby.
    func reconnectSaved() {
        guard central.state == .poweredOn, peripheral == nil, let id = savedDeviceID else { return }
        if let p = central.retrievePeripherals(withIdentifiers: [id]).first {
            connect(p)
        }
    }

    private func connect(_ p: CBPeripheral) {
        if central.isScanning { central.stopScan() }
        wantsScan = false
        peripheral = p
        p.delegate = self
        status = .connecting(p.name ?? "Heart rate monitor")
        central.connect(p, options: nil)
    }

    private func remember(_ p: CBPeripheral, rssi: Int) {
        peripheralsByID[p.identifier] = p
        let name = p.name ?? "Heart rate monitor"
        if let i = discovered.firstIndex(where: { $0.id == p.identifier }) {
            discovered[i].rssi = rssi
        } else {
            discovered.append(DiscoveredDevice(id: p.identifier, name: name, rssi: rssi))
        }
    }

    /// Parses a Heart Rate Measurement value (Bluetooth SIG, characteristic 0x2A37).
    static func parseHeartRate(_ data: Data) -> Int? {
        let bytes = [UInt8](data)
        guard bytes.count >= 2 else { return nil }
        let is16Bit = bytes[0] & 0x01 != 0
        if is16Bit {
            guard bytes.count >= 3 else { return nil }
            return Int(UInt16(bytes[1]) | (UInt16(bytes[2]) << 8))
        }
        return Int(bytes[1])
    }
}

extension BLEHeartRateMonitor: CBCentralManagerDelegate {
    func centralManagerDidUpdateState(_ central: CBCentralManager) {
        switch central.state {
        case .poweredOn:
            if status == .bluetoothOff || status == .unauthorized { status = .idle }
            if wantsScan { startScan() } else { reconnectSaved() }
        case .unauthorized:
            status = .unauthorized
        default:
            status = .bluetoothOff
            bpm = nil
        }
    }

    func centralManager(_ central: CBCentralManager, didDiscover peripheral: CBPeripheral,
                        advertisementData: [String: Any], rssi RSSI: NSNumber) {
        remember(peripheral, rssi: RSSI.intValue)
    }

    func centralManager(_ central: CBCentralManager, didConnect peripheral: CBPeripheral) {
        UserDefaults.standard.set(peripheral.identifier.uuidString, forKey: Self.savedDeviceKey)
        status = .connected(peripheral.name ?? "Heart rate monitor")
        peripheral.discoverServices([Self.heartRateService, Self.batteryService])
    }

    func centralManager(_ central: CBCentralManager, didFailToConnect peripheral: CBPeripheral, error: Error?) {
        self.peripheral = nil
        status = .idle
    }

    func centralManager(_ central: CBCentralManager, didDisconnectPeripheral peripheral: CBPeripheral, error: Error?) {
        bpm = nil
        // Unexpected drop (band out of range, sweat contact): try again automatically.
        if self.peripheral?.identifier == peripheral.identifier, error != nil {
            status = .connecting(peripheral.name ?? "Heart rate monitor")
            central.connect(peripheral, options: nil)
        } else {
            status = .idle
        }
    }
}

extension BLEHeartRateMonitor: CBPeripheralDelegate {
    func peripheral(_ peripheral: CBPeripheral, didDiscoverServices error: Error?) {
        for service in peripheral.services ?? [] {
            if service.uuid == Self.heartRateService {
                peripheral.discoverCharacteristics([Self.heartRateMeasurement], for: service)
            } else if service.uuid == Self.batteryService {
                peripheral.discoverCharacteristics([Self.batteryLevel], for: service)
            }
        }
    }

    func peripheral(_ peripheral: CBPeripheral, didDiscoverCharacteristicsFor service: CBService, error: Error?) {
        for c in service.characteristics ?? [] {
            if c.uuid == Self.heartRateMeasurement {
                peripheral.setNotifyValue(true, for: c)
            } else if c.uuid == Self.batteryLevel {
                peripheral.readValue(for: c)
            }
        }
    }

    func peripheral(_ peripheral: CBPeripheral, didUpdateValueFor characteristic: CBCharacteristic, error: Error?) {
        guard let data = characteristic.value else { return }
        if characteristic.uuid == Self.heartRateMeasurement, let value = Self.parseHeartRate(data), value > 0 {
            bpm = value
            lastReading = Date()
            onHeartRate?(value)
        } else if characteristic.uuid == Self.batteryLevel, let first = data.first {
            batteryPercent = Int(first)
        }
    }
}
