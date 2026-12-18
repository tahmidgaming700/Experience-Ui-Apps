# Personal build for the owner's Huawei Y9 2019 (JKM-LX2): Pixel Experience 12.1 + new recovery

A **personal build for one phone**, the repository owner's Huawei Y9 2019 (JKM-LX2). It is not an
Experience UI release: it is **pure Pixel Experience 12.1** with **no Experience apps at all**,
plus a **new recovery** that looks like a stock Android recovery. Both come in one TWRP zip.

> **Only for a repartitioned JKM-LX2.** This build is for a JKM-LX2 whose system partition was
> repartitioned to **22,573,744,128 bytes** (5,511,168 blocks of 4096). The system image is
> exactly that size, so a **stock JKM-LX2 (2,508,193,792 bytes) cannot install it**: the
> installer sees the smaller partition and stops before writing anything. The zip holds the image
> as 128 MiB pieces (`system.img.000`, `system.img.001`, ...), because this phone's TWRP `unzip`
> holds a whole entry in memory; on a computer, `cat system.img.* > system.img` joins them
> (about 22.6 GB of free disk space; on Linux `cat system.img.* | cp --sparse=always /dev/stdin system.img`
> makes a sparse file instead).
> Checking, writing and verifying 22 GB in the recovery take several minutes each.

> **Read this first**
> - **ERASES THE WHOLE PHONE: internal storage, apps and accounts.** Back up everything you want
>   to keep first, from Android, to the microSD card or a computer. This phone's TWRP cannot
>   decrypt Huawei's encrypted `/data`, so it **cannot back up Data** at all.
>   **The microSD card is not erased.**
> - **Not boot-tested. Not tried on a phone.** Nobody has installed this zip, booted the system it
>   writes or started the recovery it writes. The new recovery is untested. Keep a way back
>   (see [Going back](#going-back)).
> - **Only for the JKM-LX2 with the stock EMUI 9.1 vendor** (VNDK 28). The installer checks the
>   device and the vendor and refuses anything else, before writing anything.
> - **Security patch level 2022-11-05**: Pixel Experience 12.1 is end of life upstream; no newer
>   Android security patches are included.
> - **The repository is public.** This build is published as a **pre-release** and is not
>   advertised (not on the website, not "latest", not in any stable channel, not in the generic
>   GSI update manifests), but anyone who looks at the repository's releases can see and
>   download it. GitHub has no private releases in a public repository. **Any other JKM-LX2
>   phone whose Experience Settings is set to the beta channel is offered this build too**
>   (before, the beta channel offered 2.0). It is labelled personal and says that it erases the
>   phone, but the beta channel cannot be limited to one phone.

| File | What it is |
|---|---|
| `ExperienceUpdate-jkm-lx2-pe12.1-personal.zip` | The TWRP zip: the system image (pure Pixel Experience 12.1, fitted; as `system.img.NNN` pieces) + `recovery.img` (the new recovery) + the installer. Signed with the public AOSP test key (Huawei's stock recovery rejects it; use TWRP). |
| `ExperienceUpdate-jkm-lx2-pe12.1-personal.zip.sha256` | Checksum (also read by Settings > System updates). |
| `ExperienceRecovery-jkm-lx2-pe12.1-personal.img` (+ `.sha256`) | The new recovery alone, for fastboot. |
| `repack-manifest.json`, `verification.json`, `SHA256SUMS` | Build record (every path removed and why), static image checks, checksums. |

## What it is

### Pixel Experience 12.1, pure

`system.img` is ponces' **Pixel Experience 12.1 slim GSI** (treble_build_pe v416, 2022-11-17,
Android 12L, `userdebug`), downloaded from its GitHub release and checked against a pinned
SHA-256. Nothing from Experience UI is added: **no Experience apps (not even Experience
Settings), no overlays, boot animation, sounds, wallpapers or `ro.experience.*` properties, and
no root** (no phh-su; the slim base has no su). Pixel Experience's own setup wizard and Google
apps are kept, its fingerprint and security patch level are unchanged, and the static checks
(`verify-system-image.py --base-profile pe12-pure --base-image`) check that every path of the
base that was not removed is in the image with identical content, type, mode, owner, group and
extended attributes (SELinux label, file capabilities), and that nothing was added.

Because nothing of Experience UI is on the phone afterwards, **this Settings app and its updater
are gone too**: later updates are installed by hand in the recovery.

### What was removed to fit, and why

The stock JKM-LX2 system partition is 2,508,193,792 bytes; the Pixel Experience image is larger.
The removals were made for that size and are kept unchanged now that the owner's phone is
repartitioned to 22,573,744,128 bytes. They are listed, with the reason for each, in
[`scripts/gsi/devices/jkm-lx2/remove-pe-pure.txt`](../../scripts/gsi/devices/jkm-lx2/remove-pe-pure.txt)
and, with the bytes each held, in the release's `repack-manifest.json` (`removed_for_device`):

- **VNDK v29, v30 and v31** (each as `.apex` and as a directory): the libraries Android 10, 11
  and 12 vendors need. This phone's vendor is EMUI 9.1 = Android 9 = **VNDK 28**, which is
  **kept** (both forms), as is `vndk.current`.
- **Two large apps that do work on any phone, removed for space** (the image does not fit
  without them, and nothing smaller is left that does nothing here):
  - **Android System Intelligence** (82 MiB) and Private Compute Services (14 MiB, which only
    serves it). **Lost with it: Live Caption** (automatic captions, an accessibility feature),
    Smart Text Selection, smart replies in notifications, Now Playing and the launcher's app
    suggestions.
  - **Personal Safety** (19 MiB). Lost with it: emergency sharing, safety check and crisis
    alerts (car crash detection needs Pixel hardware anyway).
- **Pixel-only or US-carrier-only apps** that do nothing on a Huawei phone: Pixel Diagnostics,
  Google Pixel support chat, Google Apps Device Policy, Verizon Retail Demo Mode, the Pixel Buds
  companion stub, Verizon app-directed SMS, the screen-off touch gestures app (needs the
  LineageOS touch HAL, which EMUI's vendor does not have), Google Connectivity Services (Google
  Fi / VPN by Google One), Google Fi carrier Wi-Fi, US-carrier Wi-Fi calling activation, the US
  CBRS monitor, Pixel carrier metrics and the US Cellular / Sprint OMA-DM clients.
- **Kept:** Pixel setup wizard, Google Calendar, Clock, Calculator, Camera, Files, Photos,
  Contacts, Phone, Messages, Play Store, Play services, Chrome/WebView, Gboard, Digital
  Wellbeing, face unlock, and the accessibility apps (Google TTS, TalkBack, Sound Amplifier;
  Live Caption is gone with Android System Intelligence, see above).

The image is then deduplicated (identical blocks shared, checked file by file) and resized to
exactly the partition, with **at least 48 MiB free** (measured: 52.8 MiB). Experience UI 2.0
kept 64 MiB; reaching that here would mean removing apps that do work on this phone. The image is
read-only (deduplicated filesystems mount read-only only), so nothing fills that space on the
phone, and the base is pinned, so it does not grow between builds.

### Device identity (PixelPropsUtils)

Pixel Experience's framework contains **PixelPropsUtils**, shipped unchanged. At runtime it
reports a different device to some Google apps (Google Play services, the Play Store, Google
Photos, the Google app and others): a Pixel 6 Pro, Pixel 5 or Pixel XL, with those phones'
release-keys fingerprints, and it blocks hardware key attestation for Play services' DroidGuard.
The image checks record the fingerprints it uses (`verification.json`, `base_identity_hooks`).
This build does not add, remove or change it, and spoofs nothing of its own; it is upstream
behaviour, as described in the [Experience UI 2.0 notes](experience-ui-2.0.md#device-identity).

### userdebug and ADB

It is a `userdebug` build: **USB debugging is on without authorization** and `adb root` works.
Turn USB debugging off in Developer options if others can reach the phone.

### The new recovery

`recovery.img` is the released ExperienceTWRP for the JKM-LX2 (`ExperienceTWRP-jkm-lx2.img`,
TWRP 3.7.0_11, checked against its release's `SHA256SUMS`), restyled by
`scripts/twrp/make-stock-style.sh` to look like a stock Android recovery: a main screen with
Reboot system now, Apply update from SD card, Apply update from ADB (sideload), Factory data
reset and Advanced options (the other TWRP functions, and Reboot to fastboot / bootloader), and,
while it installs an update, a Pixel-style animation of four small dots in Google colours above
"Installing system update...". No Google logo or trademark is drawn. The "Yes - erase all
data" and "Yes - install" rows are placed low on their pages, under no row of the page that
opened them, so a double tap cannot confirm by itself. It is still TWRP inside:
OpenRecoveryScript, Format Data and the JKM partition rules are TWRP's. **Untested on a phone.**
See [the JKM-LX2 recovery notes](../recovery/jkm-lx2.md) for what this TWRP can and cannot do
(in short: no `/data` decryption, so Format Data is the only safe wipe).

## How it erases the phone

The installer itself never formats anything. It:

1. **checks**, before writing anything: TWRP reports the device `jkm` (JKM-LX*, Jackman), or only
   the chip `kirin710` (then with a warning: it stops if the recovery or the vendor names another
   Huawei/Honor model, and the system partition must be exactly the repartitioned JKM-LX2's
   22,573,744,128 bytes, a size not known to be unique to the JKM-LX2); the vendor is
   VNDK 28 (or, without `ro.vndk.version`, says Android 9 / SDK 28); `system` and
   `recovery_ramdisk` exist and are large enough; `/cache` can be mounted and written; both
   images in the zip have the expected size and, read in full out of the zip, the expected
   SHA-256. Any failure stops here with **nothing written**;
2. writes the system image (its pieces, in order) to `system` and verifies the written partition
   (SHA-256; writing and verifying 22 GB take several minutes each);
3. writes `recovery.img` to `recovery_ramdisk` and verifies the written bytes (SHA-256; both
   read-backs flush the kernel's buffers first, so they read the device, not the cache);
4. writes `/cache/recovery/openrecoveryscript` with four TWRP OpenRecoveryScript commands
   (spellings as parsed by TWRP android-11's `openrecoveryscript.cpp`):

       format data
       cmd mount /data 2>/dev/null; if [ -e /data/system ] || [ -e /data/data ] || [ -e /data/app ]; then mv -f /cache/recovery/experience-erase-failed /cache/recovery/openrecoveryscript; sync; setprop sys.powerctl reboot,recovery; sleep 60; fi
       wipe cache
       reboot system

   and, next to it, `/cache/recovery/experience-erase-failed` (see "If the erase fails" below);
5. restarts into recovery the way TWRP's own Reboot > Recovery button does
   (`setprop sys.powerctl reboot,recovery`).

It reports its progress to the recovery's progress bar (`progress` / `set_progress`) as it goes.

The **new recovery** starts, finds the script (TWRP deletes it from `/cache` before running
it), runs **Format Data** (erases `/data`, internal storage, apps and accounts included), checks
that the old data is gone, wipes `/cache` and starts Pixel Experience. The first start takes
several minutes.

**How to tell it worked:** a successful erase ends in **Pixel Experience's setup wizard**
("Hi there" / language selection). If you see the old lock screen or your old apps, or the phone
keeps restarting, the phone was **not** erased: start the recovery (Power + Volume Up, USB
unplugged), choose **Factory data reset** > **Yes - erase all data**, then **Reboot system now**.

It never touches `vendor`, `kernel`/boot, `vbmeta`, `erecovery_ramdisk` or the other eRecovery
partitions, `recovery_vendor`, or the microSD card, and never writes `userdata` directly.

- **If the erase fails.** TWRP does not stop a script when Format Data fails: it ignores the
  result of `format data` (and of `wipe cache`) and would reboot to system anyway, starting
  Pixel Experience on the old data. That is why the `cmd` line runs right after the format: it
  mounts `/data` and looks for `/data/system`, `/data/data` and `/data/app`, which only Android
  creates (a format never does). If any is still there, it makes
  `/cache/recovery/experience-erase-failed` the next script and restarts into the recovery
  before `reboot system` is reached. That script prints "ERASE FAILED: Format Data did not remove
  the old data. Pixel Experience was NOT started on it." and stops with an error, so the new
  recovery stays on its main list with a red "Installation failed." line (the printed lines are
  under Advanced options > View recovery logs). Then choose **Factory data reset**, and after
  "Data wipe complete." **Reboot system now**. If `/data` cannot be mounted at all after the
  format, the check sees nothing and Pixel Experience starts; it cannot use the old data then
  either. This check is static work too: it has not run on a phone.
- **If the phone does not restart by itself** within 30 seconds of step 5, the installer ends
  with an error **on purpose** and TWRP shows the install as failed (with a note that system and
  the new recovery are written and the erase is scheduled). A "successful" end would let TWRP
  start Android when it runs the zip from Settings. Restart into the **recovery**, never into
  system: in the current TWRP **Reboot > Recovery**; in the new recovery **Advanced options >
  Reboot recovery** (or **Reboot recovery** on its result screen). Starting Pixel Experience
  before the erase would run it on the old, encrypted data.
- **If the phone starts Android instead of the recovery, the phone is NOT erased**, and the
  scheduled erase may be gone: once Android finishes starting it deletes everything in
  `/cache/recovery` except its `last_*` logs. Turn it off, start the recovery (Power + Volume Up,
  USB unplugged), choose **Factory data reset**, then **Reboot system now**. If Android never
  finished starting, the script may still be there, and then the recovery erases the phone as
  soon as it starts, without asking.
- **If the system write fails verification**, nothing else was touched: install the zip again.
- **If the recovery write fails verification**, the installer stops before scheduling the
  erase, so nothing is erased. Install the zip again from the same TWRP session (it still runs
  from memory). If that fails too: in fastboot (power off, hold Volume Down, plug in USB) run
  `fastboot flash recovery_ramdisk ExperienceRecovery-jkm-lx2-pe12.1-personal.img` (or the
  ExperienceTWRP image), start the recovery and use Format Data.

## Install

You need the microSD card with about 1.2 GB free (this TWRP cannot read the encrypted internal
storage) and a JKM-LX2 that already has TWRP (ExperienceTWRP) in `recovery_ramdisk`.

### From Settings (beta channel)

On the phone's current Experience Settings: **Settings > System updates**, switch the channel to
**beta**, download "Pixel Experience 12.1 + new recovery (personal, erases the phone)" and
choose **Install method: TWRP**. Settings saves the zip on the microSD card, asks for root,
writes the install command for TWRP and restarts into TWRP, which installs the zip; the zip then
restarts into the new recovery, which erases the phone and starts Pixel Experience.

The offer is in the beta channel of both JKM-LX2 manifests (`experience-ui-12-jkm-lx2.json` for
Experience UI 2.0, `experience-ui-11-jkm-lx2.json` for 1.x); the stable channels are unchanged.
Settings was written for Experience UI updates, so **some of its texts are wrong for this
build**, whatever its version:

- "Updating Experience UI, including from 1.x to 2.0, keeps your data: don't wipe." and, on 1.x,
  a "Coming from a different ROM? Wipe data" step: **this update erases the phone by itself**;
  do not wipe by hand.
- "When TWRP shows the result, tap Reboot System.": normally the zip restarts the phone on its
  own before TWRP shows a result. **If TWRP does show a result, the install ended with an error
  on purpose: tap Reboot > Recovery, never System** (see above).
- If a newer (2.0) Settings app runs on an Android 11 phone, it may call this a "major upgrade"
  that keeps apps and data: **it does not; this update erases the phone.**

### By hand in TWRP (from the microSD card)

1. Back up everything from Android (the phone will be erased).
2. Copy `ExperienceUpdate-jkm-lx2-pe12.1-personal.zip` to the microSD card; check it with
   `sha256sum -c ExperienceUpdate-jkm-lx2-pe12.1-personal.zip.sha256` on a computer.
3. In TWRP: **Install** > the zip on the microSD card. Do not wipe anything yourself.

### Recovery only

    fastboot flash recovery_ramdisk ExperienceRecovery-jkm-lx2-pe12.1-personal.img

This changes nothing else and erases nothing. Never flash it to `erecovery_ramdisk`.

## Going back

There is no data to go back to: the phone is erased and TWRP cannot back up Data. To return to
Experience UI 2.0 (or 1.x), copy that build's TWRP zip to the microSD card, install it from the
new recovery, then Format Data (2.0's zip does not erase by itself). To put the previous
recovery back: `fastboot flash recovery_ramdisk ExperienceTWRP-jkm-lx2.img` (from the
`twrp-jkm-lx2` release) or your stock `recovery_ramdisk` backup.

## How it was built

`.github/workflows/jkm-lx2-personal-pe-pure.yml` (dispatch only): downloads and verifies the
base, `scripts/gsi/pe-pure-base-manifest.py`, `scripts/gsi/fit-device-image.py --pure-base`
(unshares the base's blocks as the Experience repack does, removes the list above, deduplicates
and fits), `scripts/rom/verify-system-image.py --base-profile pe12-pure --base-image`,
`e2fsck -fn`, `scripts/twrp/make-stock-style.sh`, `scripts/gsi/make-flashable-zip.py
--recovery-image` with `scripts/gsi/devices/jkm-lx2/update-binary-pe-pure`, the installer checks
(`check-installer-pe-pure.sh`) and `tests/rom/test_pe_pure.py`, which runs the installer
against files standing in for the partitions (it aborts with nothing written on a wrong device,
vendor, size or checksum; writes both images exactly; writes exactly the four commands above
and the erase-failed script; restarts last) and runs the erase check's `cmd` line with a shell
against stand-in `/data` and `/cache` directories. None of that is a boot test.
