#!/usr/bin/env python3
"""Package an Experience UI system image as an AOSP test-key-signed flashable zip.

This produces a recovery-style installable zip (META-INF/com/google/android/
update-binary + updater-script, with the system image inside), jar-signed with the
public AOSP test key. It is the standard custom-ROM packaging format.

IMPORTANT, and printed in the bundled README:
  * A device's stock local-update / recovery (realme ColorOS/realme UI, Samsung, etc.)
    only installs packages signed with that vendor's private OTA key. This zip is signed
    with the public AOSP test key, so stock recovery/local update rejects it at the
    signature check ("verification failed"). That rejection is expected.
  * On devices that use dynamic partitions (super) — most phones launched with Android 10+,
    including recent realme models — the logical `system` partition cannot be written by a
    recovery updater-script; it is flashed with `fastboot flash system` in fastbootd. The
    update-binary here flashes a real /dev/block/by-name/system when one exists (A-only or
    non-dynamic devices) and otherwise explains the fastbootd path instead of failing silently.

  make-flashable-zip.py --image system.img --out DIR --name NAME
      --pk8 testkey.pk8 --cert testkey.x509.pem --apksigner PATH [--manifest repack-manifest.json]
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile

UPDATE_BINARY = r"""#!/sbin/sh
#
# Experience UI flashable installer (custom recovery).
# Args: $1 = recovery API version, $2 = command pipe fd, $3 = zip path.
#
OUTFD="$2"
ZIP="$3"

ui_print() { echo "ui_print $1" >> /proc/self/fd/$OUTFD; echo "ui_print" >> /proc/self/fd/$OUTFD; }
abort()    { ui_print "$1"; exit 1; }

ui_print " "
ui_print "============================================"
ui_print " Experience UI 1.0.3 (Android 11 GSI)"
ui_print "============================================"
ui_print " "

# Locate a writable system block device (A-only / non-dynamic devices).
SLOT="$(getprop ro.boot.slot_suffix 2>/dev/null)"
SYS=""
for p in /dev/block/by-name/system$SLOT /dev/block/by-name/system \
         /dev/block/bootdevice/by-name/system$SLOT /dev/block/bootdevice/by-name/system; do
    [ -e "$p" ] && { SYS="$p"; break; }
done

if [ -z "$SYS" ]; then
    ui_print "No directly writable 'system' partition was found."
    ui_print "This device uses dynamic partitions (super)."
    ui_print " "
    ui_print "A recovery zip cannot resize a logical partition."
    ui_print "Flash the image from fastbootd instead:"
    ui_print "   adb reboot fastboot"
    ui_print "   fastboot flash system system.img"
    ui_print "   fastboot -w && fastboot reboot"
    ui_print " "
    ui_print "The system image is inside this zip as system.img."
    abort "Stopped: use fastbootd for this device."
fi

ui_print "Extracting system image..."
mkdir -p /tmp/experience || abort "cannot write to /tmp"
unzip -o "$ZIP" system.img -d /tmp/experience >/dev/null 2>&1 || abort "failed to extract system.img"
IMG=/tmp/experience/system.img
[ -f "$IMG" ] || abort "system.img missing from package"

ui_print "Writing Experience UI to $SYS ..."
dd if="$IMG" of="$SYS" bs=4M 2>/dev/null || abort "dd failed writing system"
sync
rm -f "$IMG"
ui_print " "
ui_print "Done. Reboot and complete Experience setup."
ui_print "(If it does not boot, disable AVB: fastboot --disable-verity --disable-verification flash vbmeta vbmeta.img)"
exit 0
"""

README = """Experience UI 1.0.3 - flashable zip ({name})
======================================================================

Contents: system.img (Experience UI, Android 11 ARM64 A/B GSI) in a recovery-style
installer, signed with the PUBLIC AOSP test key.

WILL IT INSTALL FROM realme's "Local update" / stock recovery?  NO.
  Stock updaters only accept packages signed with realme's own private OTA key. This
  zip is AOSP test-key signed, so the stock updater rejects it at verification
  ("verification failed" / "installation failed"). That is expected and unavoidable
  without realme's private key, which is not public.

Even past verification, the RMX3941 (and most phones from Android 10 on) uses dynamic
partitions: the 'system' partition lives inside 'super' and must be flashed with
'fastboot flash system' in fastbootd, not written by a recovery zip. The installer in
this zip detects that and tells you to use fastbootd instead of failing silently.

HOW TO ACTUALLY INSTALL EXPERIENCE UI (needs an unlocked bootloader):
  1. Unlock the bootloader (realme Deep Testing app, if available for your model).
  2. unzip {name}.zip system.img
  3. adb reboot fastboot            # fastbootd
  4. fastboot flash system system.img
  5. fastboot -w && fastboot reboot
  If it does not boot, flash your stock vbmeta with verity/verification disabled first:
     fastboot --disable-verity --disable-verification flash vbmeta vbmeta.img
  NOTE: Experience UI is Android 11. A GSI must be >= your vendor's Android version to
  boot. If your phone shipped on Android 13/14/15, this Android 11 image will not boot;
  you need a GSI matching that version.

This build has not been booted on any device.
"""


# Experience UI 2.0 (--profile pe12): the same installer, with the Android 12 banner and the
# data-wipe warning. It still wipes nothing itself.
UPDATE_BINARY_PE12 = UPDATE_BINARY.replace(
    'ui_print " Experience UI 1.0.3 (Android 11 GSI)"\nui_print "============================================"\nui_print " "\n',
    'ui_print " Experience UI 2.0 (Android 12 GSI)"\nui_print "============================================"\nui_print " "\n'
    'ui_print "Experience UI 2.0 is Android 12."\n'
    'ui_print "Coming from Android 11 (Experience UI 1.x or any"\n'
    'ui_print "other Android 11 ROM) you MUST FORMAT DATA"\n'
    'ui_print "(factory reset) after this, or it will not boot."\n'
    'ui_print "This installer does not wipe anything."\n'
    'ui_print " "\n').replace(
    'ui_print "Done. Reboot and complete Experience setup."',
    'ui_print "Done. Coming from Android 11: FORMAT DATA now."\nui_print "Then reboot and complete Experience setup."')
assert UPDATE_BINARY_PE12.count("FORMAT DATA") == 2

README_PE12 = """Experience UI 2.0 - flashable zip ({name})
======================================================================

Contents: system.img (Experience UI 2.0, Android 12L ARM64 A/B GSI built on ponces'
Pixel Experience 12.1) in a recovery-style installer, signed with the PUBLIC AOSP test key.

DATA WIPE REQUIRED when coming from Android 11 (Experience UI 1.x or any other Android 11
ROM): Experience UI 2.0 is Android 12 and cannot use Android 11 user data. Back up, flash,
then FORMAT DATA (TWRP > Wipe > Format Data, or fastboot -w). The installer wipes nothing.

Stock recoveries and "local update" apps reject this zip: they only accept packages signed
with the vendor's private OTA key. Use a custom recovery, or fastbootd on devices with
dynamic partitions (the installer detects those and prints the fastboot steps):
  1. unzip {name}.zip system.img
  2. adb reboot fastboot
  3. fastboot flash system system.img
  4. fastboot -w && fastboot reboot
  If it does not boot, flash your stock vbmeta with verity/verification disabled:
     fastboot --disable-verity --disable-verification flash vbmeta vbmeta.img

A GSI must be at least the Android version of the device's vendor: this image is Android 12
and needs a vendor of Android 12 or older that phh's TrebleDroid supports.

This build has not been booted on any device.
"""

PROFILES = {"lineage18": (UPDATE_BINARY, README), "pe12": (UPDATE_BINARY_PE12, README_PE12)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--image", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--keystore", required=True, help="PKCS12 keystore holding the signing key")
    ap.add_argument("--storepass", required=True)
    ap.add_argument("--alias", required=True)
    ap.add_argument("--jarsigner", default="jarsigner")
    ap.add_argument("--manifest")
    ap.add_argument("--update-binary", help="device installer template replacing the generic one; "
                    "@IMAGE_BYTES@, @IMAGE_SHA256@ and @TITLE@ are filled in")
    ap.add_argument("--readme", help="README template replacing the generic one ({name} is filled in)")
    ap.add_argument("--title", default="Experience UI 1.0.3 (Android 11 GSI)")
    ap.add_argument("--profile", choices=sorted(PROFILES), default="lineage18",
                    help="generic installer texts: lineage18 (1.0.3, Android 11, default) or pe12 (2.0, Android 12)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    unsigned = os.path.join(a.out, a.name + ".unsigned.zip")
    signed = os.path.join(a.out, a.name + ".zip")

    update_binary, readme = PROFILES[a.profile]
    if a.update_binary:
        sha = hashlib.sha256()
        with open(a.image, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 22), b""):
                sha.update(chunk)
        update_binary = (open(a.update_binary).read().replace("@IMAGE_BYTES@", str(os.path.getsize(a.image)))
                         .replace("@IMAGE_SHA256@", sha.hexdigest()).replace("@TITLE@", a.title))
        if "@" + "IMAGE_" in update_binary or "@TITLE@" in update_binary:
            sys.exit("unfilled placeholder in " + a.update_binary)
    if a.readme:
        readme = open(a.readme).read()
    updater_script = f'ui_print("{a.title}");\nui_print("Installation is handled by update-binary.");\n'

    print(f"[zip] packaging {a.image} ({os.path.getsize(a.image) / 2**20:.0f} MiB)")
    with zipfile.ZipFile(unsigned, "w", zipfile.ZIP_DEFLATED, allowZip64=True, compresslevel=6) as z:
        zi = zipfile.ZipInfo("META-INF/com/google/android/update-binary")
        zi.external_attr = 0o755 << 16
        z.writestr(zi, update_binary)
        z.writestr("META-INF/com/google/android/updater-script", updater_script)
        z.writestr("experience-README.txt", readme.format(name=a.name))
        if a.manifest and os.path.isfile(a.manifest):
            z.write(a.manifest, "experience-build-info.json")
        # The payload last, stored at a predictable name for the installer and fastboot.
        z.write(a.image, "system.img")

    print("[zip] signing with the AOSP test key (jarsigner, v1/JAR signature)")
    shutil.copyfile(unsigned, signed)
    subprocess.run([a.jarsigner, "-keystore", a.keystore, "-storetype", "PKCS12",
                    "-storepass", a.storepass, "-sigalg", "SHA256withRSA", "-digestalg", "SHA-256",
                    signed, a.alias], check=True)
    subprocess.run([a.jarsigner, "-verify", "-keystore", a.keystore, "-storetype", "PKCS12",
                    "-storepass", a.storepass, signed], check=True, stdout=subprocess.DEVNULL)
    os.remove(unsigned)

    sha = hashlib.sha256()
    with open(signed, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            sha.update(chunk)
    digest = sha.hexdigest()
    with open(signed + ".sha256", "w") as f:
        f.write(f"{digest}  {a.name}.zip\n")
    info = {"zip": a.name + ".zip", "sha256": digest, "bytes": os.path.getsize(signed),
            "signed_with": "AOSP public test key (testkey), JAR/v1 signature",
            "installable_via_stock_local_update": False,
            "reason": "stock updater requires the vendor's private OTA key; this is AOSP test-key signed",
            "requires": "unlocked bootloader + fastbootd (dynamic partitions); GSI Android version >= vendor"}
    with open(os.path.join(a.out, a.name + ".info.json"), "w") as f:
        json.dump(info, f, indent=2)
    print(f"[zip] {signed} ({os.path.getsize(signed) / 2**20:.0f} MiB), sha256 {digest}")


if __name__ == "__main__":
    main()
