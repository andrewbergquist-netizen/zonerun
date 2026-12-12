# Recording what the treadmill sends

The capture script records everything the T10.7S sends over its Ethernet port while you run through a short script on the console: start, five speeds, four inclines, stop. Each step is timestamped, so the speed and incline changes can be matched to the data and decoded. It takes about 10 minutes.

## What you need

- The Pi with ZoneRun installed
- An Ethernet cable from the treadmill's Ethernet port to the Pi's Ethernet port. Connect them directly, without a router or switch in between.
- A keyboard on the Pi, or an SSH session from your Mac

## Steps

1. **Set up the Pi's Ethernet port** (once):
   ```sh
   cd ~/zonerun/pi
   ./tools/treadmill_capture.sh setup
   ```
   This creates a small private network on the Ethernet port and hands the treadmill an address, the way the studio network would have. Wi-Fi isn't affected.

2. **Connect the cable** between the treadmill and the Pi.

3. **Record:**
   ```sh
   ./tools/treadmill_capture.sh capture
   ```
   Follow the prompts and press Enter after each one. You'll power-cycle the treadmill, start the belt, step through speeds 2 to 6 mph and inclines 1, 2, 4 and 0 percent, then stop. Walk on the belt while it runs, holding the rails, so the console behaves as it would in normal use.

4. **Send the result.** If you pulled this tool after installing, run `./deploy/update.sh` once first, or the captures page will show "Not Found". The script finishes with a file name like `20261212-1830-treadmill-capture.tar.gz`. On your phone or Mac, open `http://<pi-name>.local:8080/captures`, download the file, and attach it to the ZoneRun thread.

5. **Optional:** to put the Ethernet port back to normal, run:
   ```sh
   ./tools/treadmill_capture.sh restore
   ```

## What to look for

When `capture` starts, it prints whether the link is up. After the power-on step, it reports whether the treadmill took an address and which ports it has open.

- **The link says "NO CABLE OR TREADMILL OFF".** Check the cable. Some consoles only power the port while the treadmill is on.
- **No address and almost no packets.** The treadmill may have a fixed address, or it may wait for the studio tablet to talk first. Send the capture anyway. The open-ports scan and the few packets it does send usually show which.
- **If the Ethernet port stays silent, USB is next.** That needs a USB-C power and data splitter and a settings change on the Pi, so we only go there if Ethernet comes up empty.

The capture contains only traffic on the cable between the treadmill and the Pi. Your home network and Wi-Fi traffic aren't recorded.
