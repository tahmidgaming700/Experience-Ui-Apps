Experience UI 1.0.1 for the **Samsung Galaxy Tab S 10.5 (chagalllte / SM-T805)** — a device build (not a GSI) with the One UI × Liquid Glass design, the One UI Home-style launcher, Desktop Mode and 15 native apps, plus a matching reskinned recovery.

### Files
- **`ExperienceUI-1.0.1-chagalllte.zip`** — Experience UI added to the unofficial LineageOS 18.1 build `lineage-18.1-20221230-UNOFFICIAL-chagalllte`. Android 11, 32-bit ARM, **Vanilla** (no Google apps). Keeps the Lineage kernel, SM-T805 identity and 2022-12-05 patch level; signed with the AOSP test key using the proper recovery whole-file signature, so **LineageOS recovery and TWRP both accept it**.
- **`ExperienceTWRP-chagalllte-3.7.0_9.img`** / **`.tar.md5`** — official TWRP 3.7.0_9-0 reskinned with the Experience palette and logo. `.img` for TWRP "Install Image"/Heimdall, `.tar.md5` for Odin.
- `*.sha256`, `repack-manifest.json`, `verification.json`, READMEs.

File names never change between builds, so download links stay valid.

### Install
1. Flash the Experience TWRP (Odin AP slot: `.tar.md5`, or `heimdall flash --RECOVERY ExperienceTWRP-chagalllte-3.7.0_9.img`).
2. Boot to recovery. Coming from another ROM: wipe data and cache.
3. Install `ExperienceUI-1.0.1-chagalllte.zip` (or `adb sideload` it) and reboot.

Writes system + boot only (not bootloader/modem); to go back, flash your LineageOS zip / official TWRP.

### Updates
Settings › System updates reads this tablet's own manifest (`…/releases/download/ota/experience-ui-11-chagalllte.json`), downloads and SHA-256-verifies the newest zip, then shows the recovery steps.

### How this release is tested
The device image is checked in CI before packaging (`verification.json`: layout, Android 11 properties, Experience identity and OTA wiring, all 15 apps, overlays, media and the privileged-permission allowlist against the image's own framework); the OTA package signature is verified the way recovery verifies it; the apps are launched on an Android 11 emulator; and the published OTA manifest is checked against this release's file. **Not covered: booting on the tablet itself** — keep your LineageOS zip and TWRP to recover.

Added: the 15 Experience apps, overlays (nine accents), boot animation, wallpapers, sounds. Replaced: Lineage Setup Wizard, Dialer, Contacts, Clock, Calendar, Calculator, Gallery, Camera. Kept: Lineage Messaging (MMS), Jelly, Eleven, Recorder, recents.

---
🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01686Rfxjgen1Dx6B3SmgmM5
