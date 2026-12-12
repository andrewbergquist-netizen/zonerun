# ZoneRun for iPhone and iPad (archived)

> No longer developed. ZoneRun now runs on a Raspberry Pi; see the main README.


A treadmill companion app for iPad and iPhone. It shows live heart rate from a Bluetooth band, colored heart rate zones and minutes in each zone, speed and incline that you set to match the treadmill console, computed distance, pace and elevation, and a history of every run with charts. Finished runs also save to Apple Health.

Live data from the treadmill itself is on hold. For now, tap the speed and incline buttons when you change them on the console.

## What's in the first version

| Area | What it does |
| --- | --- |
| Band heart rate | Finds any standard Bluetooth heart rate monitor (service 0x180D), including Bluetooth Orangetheory bands. Remembers your band and reconnects automatically. |
| Run screen | A heart rate card (on the left on iPad) that takes the current zone's color and shows percent of max heart rate in a ring, bpm, and workout time. Tiles for distance, pace, average pace, speed, incline and elevation. Plus and minus buttons and one-tap presets for speed and incline. A rolling 2-minute graph of heart rate and speed (red) over zone bands, newest on the left, and a condensed bar of time in each zone. Keeps the screen awake during a run. |
| History | A list of workouts with a 7-day summary, and a detail page with heart rate, speed and incline charts and time in each zone. |
| Settings | Age or your own max heart rate, a preview of the five zones, and miles or kilometers. |

## Run it on your iPad

You need a Mac with Xcode 16 or later, and your iPad or iPhone on iPadOS/iOS 17 or later.

1. Install XcodeGen, which builds the Xcode project from `project.yml`:
   ```sh
   brew install xcodegen
   ```
2. In this folder, run:
   ```sh
   xcodegen
   open ZoneRun.xcodeproj
   ```
3. Bundle IDs have to be unique to your Apple account. In `project.yml`, replace every `com.example` with something of your own, such as `com.yourname`, then run `xcodegen` again.
4. In Xcode, select the **ZoneRun** target, open **Signing & Capabilities**, and pick your team. A free Apple ID works, but the app stops opening after 7 days. A paid Apple Developer account ($99 a year) removes that limit and lets you use TestFlight.
5. Plug in your iPad, choose it as the run destination, and press Run. Repeat for your iPhone if you want it there too.
6. On first launch, allow Bluetooth and Apple Health access when asked.

## Using it

- **Band**: tap the heart icon on the Run screen, then **Find my band**. Wear the band first so it wakes up. If the band is connected to the Orangetheory app on the same device, disconnect it there.

## Project layout

```
project.yml                     XcodeGen project definition
ZoneRun/                        iPhone and iPad app
  App/ZoneRunApp.swift          App entry, settings keys
  HeartRate/                    Band (Core Bluetooth) and heart rate zones
  Workout/                      Workout engine (timer, distance, zones) and number formatting
  Health/HealthSaver.swift      Saves runs to Apple Health
  Models/Workout.swift          SwiftData model for history
  Views/                        Run, history, settings and heart rate source screens
```

## Not built yet

- Live speed and incline from the treadmill (on hold).
- Interval templates, split summaries, and a lock-screen Live Activity.

## Status

This code was written without access to a Mac, so it has not been compiled or run yet. Expect a few small build fixes the first time you open it in Xcode.
