#!/usr/bin/env python3
"""Package the Experience UI Android TV GSI as a flashable zip.

Runs scripts/gsi/make-flashable-zip.py unchanged (same installer, same AOSP test-key JAR
signature, same options) with TV wording: the phone README talks about ARM64 phones and
realme's stock updater, which does not apply to an arm32/binder64 Android TV image.

The installer itself is architecture-independent shell: it writes system.img to
/dev/block/by-name/system<slot> when that block device exists (non-dynamic A/B devices
with a custom recovery) and otherwise stops and explains how to flash from fastbootd
(dynamic partitions). Nothing about it has been tried on a TV device.

  make-tv-flashable-zip.py --image system.img --out DIR --name ExperienceUI-1.0.1-tv-a64_bgN \
      --keystore testkey.p12 --storepass android --alias testkey [--manifest repack-manifest.json]
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

README = """Experience UI 1.0.1 for Android TV - flashable zip ({name})
======================================================================

Contents: system.img (Experience UI for Android TV: LineageOS 18.1 Android TV GSI,
Android 11, arm32 userspace with 64-bit binder, A/B) in a recovery-style installer,
signed with the PUBLIC AOSP test key.

WHICH DEVICES
  Android TV devices / TV boxes with Project Treble, an A/B system partition, a 32-bit
  (armeabi-v7a) userspace and a 64-bit binder ("a64" / arm32_binder64 GSI type), whose
  vendor is Android 11 or older. The system partition (or free space in super) must hold
  system.img: {{size_mib}} MiB ({{size}} bytes). A stock recovery / OTA updater
  rejects this zip (it is not signed with the vendor's private key); that is expected.

HOW TO INSTALL (unlocked bootloader required)
  Custom recovery, non-dynamic partitions: flash this zip; it writes system.img to the
  current slot's system partition.
  Dynamic partitions (super): the installer stops and tells you to use fastbootd:
     unzip {name}.zip system.img
     adb reboot fastboot
     fastboot flash system system.img
     fastboot -w          # wipe data when coming from another ROM
     fastboot reboot
  If it does not boot, flash vbmeta with verification disabled:
     fastboot --disable-verity --disable-verification flash vbmeta vbmeta.img

NOT TESTED
  This image has not been booted on any TV device or emulator. It was checked only
  statically (scripts/rom/verify-tv-system-image.py).
"""


def main():
    spec = importlib.util.spec_from_file_location("experience_make_flashable_zip",
                                                  os.path.join(HERE, "make-flashable-zip.py"))
    mfz = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mfz)
    phone_title = " Experience UI 1.0.1 (Android 11 GSI)"
    if phone_title not in mfz.UPDATE_BINARY:
        sys.exit("make-flashable-zip.py changed: update TV wording in make-tv-flashable-zip.py")
    mfz.UPDATE_BINARY = (mfz.UPDATE_BINARY
                         .replace(phone_title, " Experience UI 1.0.1 for Android TV")
                         .replace("Reboot and complete Experience setup.", "Reboot and complete the TV setup."))
    # TV boxes often have small system partitions: refuse before writing anything when the
    # image does not fit (dd would otherwise stop part-way and leave system unbootable).
    extract = 'ui_print "Extracting system image..."\n'
    if extract not in mfz.UPDATE_BINARY or "--image" not in sys.argv[:-1]:
        sys.exit("make-flashable-zip.py changed: update the TV size check in make-tv-flashable-zip.py")
    need = os.path.getsize(sys.argv[sys.argv.index("--image") + 1])
    size_check = (
        f"NEED={need}\n"
        'HAVE="$(blockdev --getsize64 "$SYS" 2>/dev/null)"\n'
        'if [ -n "$HAVE" ] && [ "$HAVE" -lt "$NEED" ]; then\n'
        '    abort "$SYS holds $HAVE bytes but the image needs $NEED. Nothing was written."\n'
        "fi\n"
        '[ -n "$HAVE" ] || ui_print "(could not read the size of $SYS; continuing)"\n'
    )
    mfz.UPDATE_BINARY = mfz.UPDATE_BINARY.replace(extract, size_check + extract, 1)
    mfz.UPDATER_SCRIPT = mfz.UPDATER_SCRIPT.replace("(Android 11 GSI)", "for Android TV (Android 11 GSI)")
    # README is formatted by make-flashable-zip.py with name= only; fill in the size here.
    mfz.README = README.replace("{{size_mib}}", f"{need / 2**20:.0f}").replace("{{size}}", str(need))
    mfz.main()


if __name__ == "__main__":
    main()
