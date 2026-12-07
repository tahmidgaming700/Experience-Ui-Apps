# Experience Settings update: TWRP over-the-air installs (for Experience UI 1.0.2)

This release is **only the Settings app**. Install it on top of the Settings that ships in
Experience UI 1.0.2 (Android 11 GSI, `arm64_bgS`); everything else stays as it is.

| File | What it is |
|---|---|
| `ExperienceSettings.apk` | Experience Settings 1.0.2 (versionCode 10004), signed with the same AOSP platform test key as the ROM, so it installs as an update of the built-in app. |
| `SHA256SUMS` | Checksum. |

## Fixed in versionCode 10004

**Install with TWRP now didn't reboot on some phones (Huawei Kirin, e.g. Y9 2019 JKM-LX2).**
Android 11 writes "boot-recovery" to the `misc` partition before it reboots to recovery,
and cancels the reboot without any message if it can't. These phones label `misc` as a
generic block device that init may not write under the GSI's SELinux policy
(`init: Failed to set bootloader message: ... Permission denied`). Settings now relabels the
`misc` node (only until the next boot) before rebooting. If the system still refuses to reboot,
Settings says so: the install stays queued, so start TWRP manually (power off, then
Volume Up + Power) and it installs the update.

## What's new

**Settings › System updates › Install method: TWRP.** The updater now downloads the
build's **recovery zip** (verified with SHA-256) and, with one tap on **Install with TWRP
now**, asks for root, writes TWRP's **OpenRecoveryScript** (`install <zip>`) and reboots into
TWRP, which installs the update by itself. TWRP stays on its result screen: tap
**Reboot System**. No wipes are scripted. When you next open System updates it tells you whether
the build changed.

**Fastboot (PC)** is still there: it downloads the system image and shows the fastbootd steps.

Requirements for the TWRP method:
- **TWRP** as the recovery (stock and Lineage recovery ignore OpenRecoveryScript).
- **Root**: phh-su (built into `bgS`), see below, or Magisk.
- A device **without dynamic partitions**. On phones that launched with Android 10 or later,
  `system` lives inside `super` and the zip refuses to write it (it says so in TWRP). Settings
  detects this (`ro.boot.dynamic_partitions`) and defaults to Fastboot (PC) there.
- If your data is encrypted, TWRP has to decrypt it to read the zip (it asks for your PIN).

You'll first see the TWRP button when a build newer than the one you run is published.

## Install

```bash
adb install -r ExperienceSettings.apk
```

Or open the APK in Files and tap Install. If Android says the package conflicts, the Settings on the device
is signed with a different key (not an Experience UI 1.0.2 GSI), so this update doesn't apply to it.

## Turning on root (phh-su) on the bgS build

`bgS` means binder64, GApps, **Superuser**: phh's `su` is already in the image. Apps get root
once phh's Superuser app is installed:

1. Install **Phh's SuperUser** (`me.phh.superuser`) from F-Droid or IzzyOnDroid.
2. Open it once.
3. In Settings › System updates, tap **Install with TWRP now** and **Allow** the root prompt.

If there is no `su` at all, root was removed with Phh Treble Settings › Misc › Securize;
reflash the image to get it back. **Don't install Magisk on top of phh-su**: the two don't
work together. Use one or the other.
