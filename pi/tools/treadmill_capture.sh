#!/bin/bash
# Record what the treadmill sends over its Ethernet port so it can be decoded.
#
#   ./tools/treadmill_capture.sh setup     share a network with the treadmill on the Pi's Ethernet port
#   ./tools/treadmill_capture.sh capture   guided recording (about 10 minutes)
#   ./tools/treadmill_capture.sh restore   put the Ethernet port back to normal
#
# Captures land in ~/zonerun-captures and can be downloaded from
# http://<pi-name>.local:8080/captures on your phone or Mac.
set -uo pipefail

IFACE="${IFACE:-eth0}"
CON="zonerun-treadmill"
PI_ADDR="192.168.77.1"
OUT_ROOT="$HOME/zonerun-captures"

need() { command -v "$1" >/dev/null 2>&1; }

setup() {
  echo "Installing capture tools (tcpdump, nmap)…"
  sudo apt-get install -y tcpdump nmap >/dev/null
  echo "Sharing a private network on $IFACE ($PI_ADDR) with DHCP, so the treadmill gets an address…"
  sudo nmcli con delete "$CON" >/dev/null 2>&1 || true
  sudo nmcli con add type ethernet ifname "$IFACE" con-name "$CON" \
       ipv4.method shared ipv4.addresses "$PI_ADDR/24" ipv6.method disabled >/dev/null
  sudo nmcli con up "$CON" >/dev/null && echo "Ready. Plug the treadmill's Ethernet port into the Pi's Ethernet port."
  # Keep <pi-name>.local pointing at the Wi-Fi address only. Otherwise phones may get the
  # treadmill-side address ($PI_ADDR), which they can't reach, and pages hang.
  if [ -f /etc/avahi/avahi-daemon.conf ]; then
    sudo sed -i -E '/^#?deny-interfaces=/d' /etc/avahi/avahi-daemon.conf
    sudo sed -i -E "/^\[server\]/a deny-interfaces=$IFACE" /etc/avahi/avahi-daemon.conf
    sudo systemctl restart avahi-daemon
  fi
  echo "(Wi-Fi keeps working as before.)"
}

restore() {
  if [ -f /etc/avahi/avahi-daemon.conf ]; then
    sudo sed -i -E "/^deny-interfaces=$IFACE\$/d" /etc/avahi/avahi-daemon.conf
    sudo systemctl restart avahi-daemon
  fi
  sudo nmcli con delete "$CON" >/dev/null 2>&1 && echo "Ethernet port is back to normal." || echo "Nothing to undo."
}

step() {   # step "instruction" -> waits for Enter, logs a timestamped marker
  local msg="$1"
  echo
  echo ">>> $msg"
  read -r -p "    Press Enter when done… " _
  local link; link=$(cat /sys/class/net/$IFACE/carrier 2>/dev/null || echo "?")
  printf '%s\t%s\tlink=%s\n' "$(date +%s.%N)" "$msg" "$link" >> "$DIR/markers.tsv"
  [ "$link" = "1" ] || echo "    (Ethernet link is DOWN: no signal from the treadmill on this cable)"
}

capture() {
  need tcpdump || { echo "Run '$0 setup' first."; exit 1; }
  if ! nmcli -t -f NAME con show --active | grep -qx "$CON"; then
    echo "The treadmill network isn't on. Run '$0 setup' first."; exit 1
  fi
  DIR="$OUT_ROOT/$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$DIR"
  echo "Saving to $DIR"

  { echo "date: $(date -Is)"; echo "iface: $IFACE"; ip addr show "$IFACE"; ethtool "$IFACE" 2>/dev/null | grep -E 'Speed|Link detected'; } > "$DIR/info.txt"
  echo "Link: $(cat /sys/class/net/$IFACE/carrier 2>/dev/null | sed 's/1/connected/;s/0/NO CABLE OR TREADMILL OFF/')"

  sudo tcpdump -i "$IFACE" -s 0 -U -w "$DIR/ethernet.pcap" >/dev/null 2>&1 &
  TCPDUMP=$!
  trap 'sudo kill $TCPDUMP 2>/dev/null' EXIT
  sleep 2

  step "Turn the treadmill OFF at its power switch (if it's on). Wait 5 seconds."
  step "Turn the treadmill ON and wait until the console finishes starting up (about 30 seconds)."

  echo; echo "Looking for the treadmill on the network…"
  sleep 10
  ip neigh show dev "$IFACE" > "$DIR/neighbors.txt"
  cat /var/lib/NetworkManager/dnsmasq-"$IFACE".leases 2>/dev/null > "$DIR/dhcp-leases.txt" || true
  TREAD_IP=$(awk '{print $3}' "$DIR/dhcp-leases.txt" 2>/dev/null | head -1)
  [ -z "$TREAD_IP" ] && TREAD_IP=$(awk '/lladdr/ && $1!="'"$PI_ADDR"'" {print $1; exit}' "$DIR/neighbors.txt")
  if [ -n "$TREAD_IP" ]; then
    echo "Treadmill answered at $TREAD_IP. Checking which ports it listens on (about a minute)…"
    sudo nmap -Pn -sS -sU --top-ports 200 -T4 "$TREAD_IP" > "$DIR/portscan.txt" 2>&1 || true
    sudo nmap -Pn -sS -p- -T4 "$TREAD_IP" > "$DIR/portscan-all-tcp.txt" 2>&1 || true
    grep -E '^[0-9]+/(tcp|udp) +open' "$DIR/portscan.txt" "$DIR/portscan-all-tcp.txt" | sed 's/^/    /' || echo "    no open ports found"
  else
    echo "No address seen yet. That's fine; the recording still shows anything it sends."
  fi

  step "Leave the belt stopped for 30 seconds."
  step "Press Start and let the belt run at its starting speed for 20 seconds."
  for s in 2.0 3.0 4.0 5.0 6.0; do
    step "Set SPEED to $s mph and hold it for 15 seconds."
  done
  for g in 1 2 4 0; do
    step "Set INCLINE to $g% and hold it for 15 seconds."
  done
  step "Press Stop (or pull the safety key) and wait 15 seconds."
  step "Turn the treadmill OFF at its power switch and wait 5 seconds."

  sudo kill "$TCPDUMP" 2>/dev/null; sleep 1; trap - EXIT
  sudo chown "$(id -u):$(id -g)" "$DIR"/* 2>/dev/null

  {
    echo "Packets: $(tcpdump -nn -r "$DIR/ethernet.pcap" 2>/dev/null | wc -l)"
    echo; echo "Top talkers (source > destination, protocol):"
    tcpdump -nn -q -r "$DIR/ethernet.pcap" 2>/dev/null | awk '{print $3, $4, $5, $6}' | sed 's/:$//' | sort | uniq -c | sort -rn | head -25
  } > "$DIR/summary.txt"
  cat "$DIR/summary.txt"

  ARCHIVE="$OUT_ROOT/$(basename "$DIR")-treadmill-capture.tar.gz"
  tar -czf "$ARCHIVE" -C "$OUT_ROOT" "$(basename "$DIR")"
  echo
  echo "Done. Send this file back for decoding:"
  echo "  $ARCHIVE"
  WIFI_IP=$(hostname -I | tr ' ' '\n' | grep -v "^${PI_ADDR%.*}\." | grep -E '^[0-9.]+$' | head -1)
  echo "Download it on your phone or Mac from:"
  echo "  http://$(hostname).local:8080/captures"
  [ -n "$WIFI_IP" ] && echo "  or http://$WIFI_IP:8080/captures"
}

case "${1:-}" in
  setup) setup ;;
  capture) capture ;;
  restore) restore ;;
  *) echo "Usage: $0 setup | capture | restore"; exit 1 ;;
esac
