import Foundation
import MultipeerConnectivity
import Observation
import UIKit

enum UIDeviceIdiom {
    static var isPhone: Bool { UIDevice.current.userInterfaceIdiom == .phone }
}

/// Forwards heart rate between your own iPhone and iPad over the local network
/// (Wi-Fi or peer-to-peer). The iPhone sends Apple Watch readings; the iPad receives them.
/// Every device both advertises and browses, so it works whichever app opens first.
@Observable
final class PeerHeartRateRelay: NSObject {
    private(set) var connectedPeers: [String] = []
    private(set) var bpm: Int?
    private(set) var lastReading: Date?

    @ObservationIgnored var onHeartRate: ((Int) -> Void)?

    @ObservationIgnored private let serviceType = "zonerun-hr"
    @ObservationIgnored private let myPeer = MCPeerID(displayName: UIDevice.current.name)
    @ObservationIgnored private lazy var session: MCSession = {
        let s = MCSession(peer: myPeer, securityIdentity: nil, encryptionPreference: .required)
        s.delegate = self
        return s
    }()
    @ObservationIgnored private lazy var advertiser = MCNearbyServiceAdvertiser(peer: myPeer, discoveryInfo: nil, serviceType: serviceType)
    @ObservationIgnored private lazy var browser = MCNearbyServiceBrowser(peer: myPeer, serviceType: serviceType)
    @ObservationIgnored private var running = false

    func start() {
        guard !running else { return }
        running = true
        advertiser.delegate = self
        browser.delegate = self
        advertiser.startAdvertisingPeer()
        browser.startBrowsingForPeers()
    }

    func stop() {
        running = false
        advertiser.stopAdvertisingPeer()
        browser.stopBrowsingForPeers()
        session.disconnect()
        connectedPeers = []
    }

    /// Sends a reading to every connected device. Unreliable mode keeps latency low;
    /// a dropped reading is replaced a second later.
    func send(bpm: Int) {
        guard !session.connectedPeers.isEmpty else { return }
        try? session.send(WatchMessage.heartRate(bpm).encoded(), toPeers: session.connectedPeers, with: .unreliable)
    }
}

extension PeerHeartRateRelay: MCSessionDelegate {
    func session(_ session: MCSession, peer peerID: MCPeerID, didChange state: MCSessionState) {
        DispatchQueue.main.async {
            self.connectedPeers = session.connectedPeers.map(\.displayName)
        }
    }

    func session(_ session: MCSession, didReceive data: Data, fromPeer peerID: MCPeerID) {
        guard case .heartRate(let value)? = WatchMessage(data: data) else { return }
        DispatchQueue.main.async {
            self.bpm = value
            self.lastReading = Date()
            self.onHeartRate?(value)
        }
    }

    func session(_ session: MCSession, didReceive stream: InputStream, withName streamName: String, fromPeer peerID: MCPeerID) {}
    func session(_ session: MCSession, didStartReceivingResourceWithName resourceName: String, fromPeer peerID: MCPeerID, with progress: Progress) {}
    func session(_ session: MCSession, didFinishReceivingResourceWithName resourceName: String, fromPeer peerID: MCPeerID, at localURL: URL?, withError error: Error?) {}
}

extension PeerHeartRateRelay: MCNearbyServiceAdvertiserDelegate {
    func advertiser(_ advertiser: MCNearbyServiceAdvertiser, didReceiveInvitationFromPeer peerID: MCPeerID,
                    withContext context: Data?, invitationHandler: @escaping (Bool, MCSession?) -> Void) {
        invitationHandler(true, session)
    }
}

extension PeerHeartRateRelay: MCNearbyServiceBrowserDelegate {
    func browser(_ browser: MCNearbyServiceBrowser, foundPeer peerID: MCPeerID, withDiscoveryInfo info: [String: String]?) {
        // Only one side invites, to avoid two sessions racing: the larger name invites.
        guard myPeer.displayName > peerID.displayName ||
              (myPeer.displayName == peerID.displayName && myPeer.hash > peerID.hash) else { return }
        browser.invitePeer(peerID, to: session, withContext: nil, timeout: 10)
    }

    func browser(_ browser: MCNearbyServiceBrowser, lostPeer peerID: MCPeerID) {}
}
