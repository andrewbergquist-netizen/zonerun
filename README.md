# ZoneRun

A treadmill display that runs on a Raspberry Pi 5 with a 7-inch touch screen. It reads your heart rate band over Bluetooth and shows:

- **Heart rate card**: percent of max heart rate in a ring, bpm, and workout time. The card takes on the current zone's color.
- **Live graph**: the last 2 minutes of heart rate (white) and speed (red) over color bands for the five zones. The newest reading is on the left.
- **Time in zones**: a condensed bar.
- **Stats**: distance, pace, average pace, speed, incline, elevation and calories.
- **Calories**: on the moving belt, the ACSM treadmill equations (speed, incline and weight). Without belt speed, the Keytel heart rate equations (heart rate, weight, age and sex). Set weight and sex per person in Settings.
- **More than one runner**: each person has a name, age (or a max heart rate override) and their own band. When a band connects, ZoneRun switches to its owner. When a band nobody owns shows up, a screen asks whose it is: pick someone or add a new person (the Pi screen shows an on-screen keyboard). Tap the name chip on the heart rate card to change runners between workouts. History can be filtered by person.
- **Exit**: Settings has an **Exit to desktop** button on the Pi's screen (tap twice). Tap the ZoneRun icon on the desktop to open it again.
- **Workouts**: plan interval workouts in blocks of Base, Push, All out, walk recovery and tread-for-distance steps. Steps can be timed, a distance, or "until ready". Blocks can repeat a set number of rounds or until a time cap is called, then run extra steps. Pick one in the Workouts tab and it starts with your run. The Run screen shows the block's steps as cards that fill as you go, with a beep at each change. Under the clock, a countdown shows what's next and how far away it is: minutes and seconds for timed steps, miles (or km) for distance steps, with an estimate at your current speed.
- **Workout card library**: 81 workouts from your cards come preloaded as "Card 1" to "Card 96" (from `pi/zonerun/data/cards.txt`, a simple text format explained in `cards.py`). Search by number or word, filter to cards or your own, or tap Surprise me.
- **History**: past workouts with charts, and downloads in TCX (Strava, Garmin Connect, most fitness apps) or CSV.

Your phone doesn't need an app. On the same Wi-Fi, open `http://<pi-name>.local:8080` in the browser to see the live screen and history, and download workouts.

The earlier iOS app is kept in [`ios/`](ios/) for reference and is no longer developed.

## Set up the Pi

You need Raspberry Pi OS (64-bit, with desktop) on the Pi 5, the touch display connected, and Wi-Fi set up.

```sh
git clone https://github.com/andrewbergquist-netizen/zonerun.git
cd zonerun/pi
./deploy/install.sh
sudo reboot
```

The installer does four things:
- Installs Python, BlueZ and Chromium.
- Creates a Python environment in `pi/.venv`.
- Runs ZoneRun as a background service (`zonerun.service`) that starts at boot.
- Opens the screen in full-screen kiosk mode when the desktop starts (labwc autostart).

To exit kiosk mode, press Alt+F4 with a keyboard attached. To update later, run `./deploy/update.sh` from the `pi` folder. It pulls the latest code and restarts the service; a plain `git pull` alone leaves the old version running.

## First run

1. Put on your band so it wakes up. If it's connected to the Orangetheory app on your phone, disconnect it there first.
2. ZoneRun notices the band and asks whose it is. Pick yourself or add a new person. (You can also go to **Settings**, tap **Find my band**, and tap your band.) ZoneRun remembers it and reconnects automatically after that.
3. In **Settings**, set your age, or your own max heart rate if you know it.
4. Go to **Run** and press **Start**.

## Try it without a band

You can run it on any computer with Python 3.11 or later:

```sh
cd pi
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m zonerun --simulate
```

Then open http://localhost:8080. `--simulate` uses a fake band that drifts through the zones.

## Layout

```
pi/
  zonerun/
    heart_rate.py   Bluetooth heart rate band (bleak / BlueZ), plus a simulated band
    workout.py      Workout engine: timer, distance, elevation, zone time, live graph data
    plans.py        Planned workouts: format, runner, next-part countdown
    cards.py        Loads the workout card library from data/cards.txt
    storage.py      Workout history (SQLite in ~/.local/share/zonerun)
    export.py       TCX and CSV exports
    settings.py     Age, max heart rate, units, saved band
    server.py       Web server: touch screen UI, phone access, live WebSocket, API
  web/              The screen itself (HTML, CSS, JavaScript; no internet needed)
  deploy/           Installer, systemd service, kiosk launcher
  tests/            pytest suite
ios/                Earlier iPhone and iPad app (archived)
```

## Development

```sh
cd pi
pip install -r requirements.txt -r requirements-dev.txt
pytest
```

## Treadmill

The treadmill's motor board talks over the USB cable that used to go into the old tablet. It shows up as "ICON Fitness / ICON Generic HID" (USB 213c:0002). Plug that cable into the Pi with a **micro-USB female to USB-A male** adapter. ZoneRun then reads the belt's speed and incline. A workout starts when the belt starts, pauses 5 seconds after it stops, and resumes when it moves again. **End** is still yours to press.

ZoneRun only reads from the board. It never sets speed, incline or mode, so it can't move the belt. Settings shows whether the treadmill is connected.

To see the raw conversation with the board, run `pi/tools/treadmill_usb_probe.py` (it explains how at the top).

The frame format comes from the independent interoperability notes in [keranm/strideApp](https://github.com/keranm/strideApp/blob/main/protocol/FITPRO_PROTOCOL.md) (Apache-2.0).
