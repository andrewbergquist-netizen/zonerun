import SwiftUI

/// Pair a band, start the Apple Watch, and see whether your iPhone and iPad are linked.
struct HeartRateSourcesView: View {
    @Environment(HeartRateHub.self) private var hub
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                bandSection
                watchSection
                relaySection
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

    // MARK: Watch

    @ViewBuilder
    private var watchSection: some View {
        Section {
            if hub.watch.canUseWatchDirectly {
                switch hub.watch.status {
                case .live:
                    HStack {
                        Label("Apple Watch connected", systemImage: "applewatch").foregroundStyle(.green)
                        Spacer()
                        if let bpm = hub.watch.bpm { Text("\(bpm) bpm").monospacedDigit() }
                    }
                    Button("Stop watch heart rate", role: .destructive) { hub.watch.stopWatchWorkout() }
                case .starting:
                    HStack { ProgressView(); Text("Opening ZoneRun on your watch…") }
                case .unavailable:
                    Text("Apple Health isn't available on this device.").foregroundStyle(.secondary)
                case .idle, .ended:
                    Button("Start heart rate on Apple Watch") { hub.watch.startWatchWorkout() }
                }
            } else {
                Text("iPad can't pair with Apple Watch. Open ZoneRun on your iPhone and start the watch there; its heart rate will appear here.")
                    .foregroundStyle(.secondary)
            }
        } header: {
            Text("Apple Watch")
        } footer: {
            if hub.watch.canUseWatchDirectly {
                Text("Keep ZoneRun open on this iPhone while you run so it can pass the watch's heart rate to your iPad.")
            }
        }
    }

    // MARK: Relay

    private var relaySection: some View {
        Section {
            if hub.relay.connectedPeers.isEmpty {
                Text("Not linked. Open ZoneRun on your other device on the same Wi-Fi.")
                    .foregroundStyle(.secondary)
            } else {
                ForEach(hub.relay.connectedPeers, id: \.self) { name in
                    Label("Linked to \(name)", systemImage: "link").foregroundStyle(.green)
                }
            }
        } header: {
            Text("iPhone and iPad link")
        }
    }
}
