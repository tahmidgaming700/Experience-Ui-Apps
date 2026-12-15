# Experience UI 1.0.2 Beta — root (Magisk)

**Beta.** This release adds root to Experience UI 1.0.2 with **Magisk @MAGISK_VERSION@**. Experience UI
itself does not change: install the normal 1.0.2 build first, then add Magisk with one of the
files below.

| File | What it is |
|---|---|
| `Magisk-@MAGISK_VERSION@.zip` | Flash from TWRP (Install, or Advanced › ADB Sideload) to root. |
| `Magisk-@MAGISK_VERSION@.apk` | The Magisk app: patch a boot image, manage root and modules. |
| `Magisk-uninstall.zip` | Flash from TWRP to remove root. |
| `README.md`, `SHA256SUMS` | Steps and checksums. |

All three files are the **official, unmodified** Magisk @MAGISK_VERSION@ APK from
[topjohnwu/Magisk](@MAGISK_PAGE@) under different names. Magisk's installer decides what to do from the
file name: `.zip` installs, a name containing `uninstall` removes. SHA-256 `@MAGISK_SHA256@`; it
@MAGISK_MATCH@. APK signer certificate SHA-256: `@MAGISK_SIGNER@`.

## Galaxy Tab S 10.5 (chagalllte)

1. In TWRP, flash `ExperienceUI-1.0.2-chagalllte.zip` (from the
   [1.0.2 release](https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/tag/experience-ui-1.0.2-chagalllte)).
2. In the same TWRP session, flash `Magisk-@MAGISK_VERSION@.zip`, then reboot.
3. Open the Magisk app. If it asks to finish setup, let it.

Every Experience UI update rewrites the boot partition, so **flash the Magisk zip again after each
update**, before you reboot.

## Phones (Android 11 GSI)

The GSI is flashed with fastboot and the boot partition belongs to your phone, so Magisk patches
**your phone's own boot image** (or `init_boot` if your phone has one):

1. Get the stock `boot.img` for the exact firmware on your phone.
2. Install `Magisk-@MAGISK_VERSION@.apk`, open it, choose Install › Select and Patch a File, and pick `boot.img`.
3. Copy `Download/magisk_patched-*.img` to your computer and run
   `fastboot flash boot magisk_patched-*.img`, then reboot.

If you have TWRP for your phone you can flash `Magisk-@MAGISK_VERSION@.zip` instead.

## Before you root

- Keep the stock `boot.img` (phones) or your LineageOS zip and TWRP (tablet) to recover.
- Rooting can break apps that check device integrity (banking, some games). Experience UI does not hide root.
- To remove root, flash `Magisk-uninstall.zip` in TWRP, or flash your stock `boot.img`.

## How this beta is tested

The workflow checks that the Magisk file matches the digest GitHub reports for the upstream asset
(when GitHub has one), that it is a correctly signed APK, and that it contains the recovery installer and the 32-bit and
64-bit ARM binaries the tablet and the GSI need. **Not tested: rooting Experience UI on a real
device or emulator.** That is why this is a beta.

## Licensing

Magisk is © topjohnwu and contributors, licensed **GPL-3.0**. Source code:
[github.com/topjohnwu/Magisk](https://github.com/topjohnwu/Magisk) (the @MAGISK_VERSION@ tag).
Experience UI is not affiliated with the Magisk project.
