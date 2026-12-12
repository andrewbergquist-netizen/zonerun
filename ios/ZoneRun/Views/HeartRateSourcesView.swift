import SwiftUI

/// Find, connect and manage your Bluetooth heart rate band.
struct HeartRateSourcesView: View {
    @Environment(HeartRateHub.self) private var hub
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                bandSection
            }
            .navigationTitle("Heart rate")
            .toolbar {
                ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
            }
            .onDisappear { hub.band.stopScan() }
        }
    }

    // MARK: Band

    private var bandSection: some View {
        Section {
            switch hub.band.status {
            case .bluetoothOff:
                Text("Turn on Bluetooth to connect a band.").foregroundStyle(.secondary)
            case .unauthorized:
                Text("Allow Bluetooth for ZoneRun in Settings to connect a band.").foregroundStyle(.secondary)
            case .connected(let name):
                HStack {
                    Label(name, systemImage: "heart.fill").foregroundStyle(.red)
                    Spacer()
                    if let bpm = hub.band.bpm { Text("\(bpm) bpm").monospacedDigit() }
                }
                if let battery = hub.band.batteryPercent {
                    Text("Battery \(battery)%").font(.caption).foregroundStyle(.secondary)
                }
                Button("Disconnect") { hub.band.disconnect() }
                Button("Forget this band", role: .destructive) { hub.band.disconnect(forget: true) }
            case .connecting(let name):
                HStack { ProgressView(); Text("Connecting to \(name)…") }
            case .idle, .scanning:
                if hub.band.status == .scanning {
                    HStack { ProgressView(); Text("Looking for bands…").foregroundStyle(.secondary) }
                } else {
                    Button("Find my band") { hub.band.startScan() }
                }
                ForEach(hub.band.discovered) { device in
                    Button {
                        hub.band.connect(to: device)
                    } label: {
                        HStack {
                            Text(device.name)
                            Spacer()
                            if device.id == hub.band.savedDeviceID {
                                Text("Last used").font(.caption).foregroundStyle(.secondary)
                            }
                        }
                    }
                }
            }
        } header: {
            Text("Heart rate band")
        } footer: {
            Text("Wear the band and wake it up first. Any Bluetooth heart rate monitor works. If the band is connected to another app, disconnect it there.")
        }
    }
}
