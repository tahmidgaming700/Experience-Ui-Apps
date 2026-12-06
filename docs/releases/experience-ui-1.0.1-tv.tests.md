## Test record for this build (EXP1.0.1.202612061728)

Run on GitHub Actions (Android TV emulator test run 47680897964) with the signed APKs published in this release, on Google's stock Android TV emulator (x86, Android 11).

| Check | Result |
|---|---|
| Static image verification (verification.json) | all checks passed |
| Experience TV Home is the home screen | opens on HOME and holds the HOME role (Google's launcher was disabled for the test; this image removes it) |
| TV Home renders and the remote moves focus | rows and cards shown; focus moved after every key; card menu (long-press and Menu button) and opening an app work |
| Settings, Files, Gallery, Notes, Clock, Calculator, Converter, Calendar | each opens from the TV home, keeps running, and responds to the remote |
| Settings › System updates | reads experience-ui-11-tv.json and offers this build; the remote reaches the update pane |
| Crashes / ANRs | none in the whole run |

**What this does not cover.** The test runs the apps on Google's x86 TV emulator, not this arm32 system image, which cannot boot on an x86 emulator. This image's home-screen priority, privileged permissions and overlays are only checked statically. **Nothing has been booted on TV hardware.** Keep your device's stock firmware so you can go back.
