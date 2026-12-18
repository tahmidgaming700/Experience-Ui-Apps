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

--recovery-image IMG (opt-in, used only by the JKM-LX2 personal pure Pixel Experience build with
--update-binary scripts/gsi/devices/jkm-lx2/update-binary-pe-pure) also stores IMG as recovery.img
(before system.img) and fills @RECOVERY_BYTES@ and @RECOVERY_SHA256@ in the installer. Without it
the zip is exactly as before, and an installer that names @RECOVERY_ placeholders is refused.

--kernel-image IMG (opt-in, used only by the JKM-LX2 personal PixelOS 14 build with --update-binary
scripts/gsi/devices/jkm-lx2/update-binary-pixelos14) likewise stores IMG as kernel.img (before
system.img) and fills @KERNEL_BYTES@ and @KERNEL_SHA256@; without it an installer that names
@KERNEL_ placeholders is refused.

--split-mib N (opt-in, used by the JKM-LX2 ext4 builds, whose image is the whole 22,573,744,128-byte
repartitioned system partition) stores the system image as system.img.000, system.img.001, ...,
each exactly N MiB except the last, instead of one system.img entry, and fills @IMAGE_PARTS@ (the
number of pieces) and @IMAGE_PART_BYTES@ (N MiB in bytes) in the installer. The recovery's unzip
(ziptool from TWRP's libziparchive) extracts an entry to a pipe by first allocating the whole
uncompressed entry in memory, so a 22 GB entry could never be streamed; one piece at a time it
needs at most N MiB, and no entry needs ZIP64. The installer must name @IMAGE_PARTS@ when
--split-mib is given, and an installer that names it is refused without --split-mib.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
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


# Experience UI 2.0 (--profile pe12). The 2.0 image (about 3.3 GB) is much larger than 1.x, so
# the generic installer gets the JKM-LX2 installer's safety steps instead of the 1.x
# extract-to-/tmp-and-dd: it checks the partition is large enough and the image read out of the
# zip matches its SHA-256 BEFORE writing (TWRP's /tmp is RAM, too small for the image), streams
# the image from the zip, and verifies the written partition. @IMAGE_BYTES@ and @IMAGE_SHA256@
# are filled in from --image. It never wipes data and never says a wipe is required: an upgrade
# from Experience UI 1.x keeps apps and data (a dirty Android 11 -> 12 upgrade, untested), and
# formatting data is only mentioned as a last resort if the phone does not boot.
UPDATE_BINARY_PE12 = r"""#!/sbin/sh
#
# Experience UI 2.0 flashable installer (custom recovery).
# Args: $1 = recovery API version, $2 = command pipe fd, $3 = zip path.
#
# Writes ONLY the system partition, and only after checking that the image fits it and that
# the image read out of the zip matches its SHA-256. Streams the image from the zip (TWRP's
# /tmp is RAM, too small for it) and verifies the written partition afterwards.
# It never wipes or formats data.
#
OUTFD="$2"
ZIP="$3"
IMG_BYTES=@IMAGE_BYTES@
IMG_SHA256=@IMAGE_SHA256@

ui_print() { echo "ui_print $1" >> /proc/self/fd/$OUTFD; echo "ui_print" >> /proc/self/fd/$OUTFD; }
abort()    { ui_print " "; ui_print "ERROR: $1"; exit 1; }

ui_print " "
ui_print "============================================"
ui_print " Experience UI 2.0 (Android 12 GSI)"
ui_print "============================================"
ui_print " "
ui_print "Your data is kept: this installer writes only"
ui_print "the system partition and wipes nothing."
ui_print "Upgrading from Experience UI 1.x (Android 11)"
ui_print "keeps your apps and data. It is a dirty upgrade"
ui_print "to Android 12 that has not been tested: back up"
ui_print "your files and app data first. TWRP can back up"
ui_print "Data only if it can decrypt it on this phone."
ui_print " "

# Locate a writable system block device (A-only / non-dynamic devices).
SLOT="$(getprop ro.boot.slot_suffix 2>/dev/null)"
SYS=""
for p in /dev/block/by-name/system$SLOT /dev/block/by-name/system \
         /dev/block/bootdevice/by-name/system$SLOT /dev/block/bootdevice/by-name/system; do
    [ -e "$p" ] && { SYS="$(readlink -f "$p")"; break; }
done

if [ -z "$SYS" ]; then
    ui_print "No directly writable 'system' partition was found."
    ui_print "This device uses dynamic partitions (super)."
    ui_print " "
    ui_print "A recovery zip cannot resize a logical partition."
    ui_print "Flash the image from fastbootd instead:"
    ui_print "   adb reboot fastboot"
    ui_print "   fastboot flash system system.img"
    ui_print "   fastboot reboot"
    ui_print "(fastboot -w erases all data: use it only when"
    ui_print " switching from a different ROM.)"
    ui_print " "
    ui_print "The system image is inside this zip as system.img."
    abort "Stopped: use fastbootd for this device. Nothing was written."
fi

PART_BYTES="$(blockdev --getsize64 "$SYS" 2>/dev/null)"
case "$PART_BYTES" in ''|*[!0-9]*) abort "cannot read the size of $SYS. Nothing was written." ;; esac
ui_print "System partition: $SYS ($PART_BYTES bytes)"
ui_print "Image:            $IMG_BYTES bytes"
if [ "$PART_BYTES" -lt "$IMG_BYTES" ]; then
    ui_print "The image does not fit this phone's system partition."
    ui_print "Use a device-specific Experience UI build if there is one."
    abort "the image is larger than the system partition. Nothing was written."
fi

ZIP_BYTES="$(unzip -l "$ZIP" system.img 2>/dev/null | awk '$NF=="system.img"{print $1; exit}')"
[ "$ZIP_BYTES" = "$IMG_BYTES" ] || abort "system.img in the zip is '$ZIP_BYTES' bytes, expected $IMG_BYTES. Nothing was written."

# Dry run: read the whole image out of the zip and check it, so a recovery whose unzip
# cannot handle this large (zip64) entry stops here, before the partition is touched.
ui_print " "
ui_print "Checking the image inside the zip (a few minutes)..."
GOT="$(unzip -p "$ZIP" system.img | sha256sum | cut -d' ' -f1)"
[ "$GOT" = "$IMG_SHA256" ] || abort "the image read from the zip does not match its SHA-256 (got '$GOT'). Re-download the zip. Nothing was written."
ui_print "Image OK."

# Unmount system if the recovery mounted it.
for m in /system_root /system /mnt/system; do umount "$m" 2>/dev/null; done

ui_print " "
ui_print "Writing Experience UI to $SYS (a few minutes)..."
unzip -p "$ZIP" system.img | dd of="$SYS" bs=4194304 2>/dev/null
sync

ui_print "Verifying the written system partition..."
GOT="$(head -c "$IMG_BYTES" "$SYS" | sha256sum | cut -d' ' -f1)"
if [ "$GOT" != "$IMG_SHA256" ]; then
    ui_print " "
    ui_print "ERROR: the written system does not match the image."
    ui_print "  expected $IMG_SHA256"
    ui_print "  got      $GOT"
    ui_print "Do not reboot. Flash this zip again, or restore your backup of System."
    exit 1
fi
ui_print "Verified (SHA-256 matches)."
ui_print " "
ui_print "Done. Data was kept (nothing was wiped)."
ui_print "Reboot System; the first Android 12 boot takes longer."
ui_print "If the phone does not boot after the upgrade, restore"
ui_print "your TWRP backup of System AND Data if TWRP could make"
ui_print "one (System alone is unlikely to bring 1.x back);"
ui_print "otherwise, as a last resort, Format Data (this erases"
ui_print "all your data)."
ui_print "(If it does not boot, disable AVB: fastboot --disable-verity --disable-verification flash vbmeta vbmeta.img)"
exit 0
"""
assert "FORMAT DATA" not in UPDATE_BINARY_PE12 and "fastboot -w &&" not in UPDATE_BINARY_PE12

README_PE12 = """Experience UI 2.0 - flashable zip ({name})
======================================================================

Contents: system.img (Experience UI 2.0, Android 12L ARM64 A/B GSI built on ponces'
Pixel Experience 12.1, with phh-su) in a recovery-style installer, signed with the PUBLIC AOSP
test key.

YOUR DATA IS KEPT. The installer writes only the system partition and never wipes or formats
anything. Upgrading from Experience UI 1.x (Android 11, LineageOS 18.1 base) keeps your apps
and data: this is a dirty upgrade from Android 11 to Android 12 on a different base (Pixel
Experience 12.1). It has not been tested and you do it at your own risk, so BACK UP FIRST:
your files and app data from Android (to a microSD card or a computer), and in TWRP > Backup
System, plus Data if your TWRP can decrypt it (many TWRP builds cannot read encrypted data and
do not offer it). If the phone does not boot after the upgrade, restore a TWRP backup of System
AND Data if you have one; restoring System alone is unlikely to bring 1.x back, because Android
12 may already have upgraded the data. Otherwise, as a last resort, Format Data (this erases
everything on the phone).

If you added Magisk to 1.x, remove it before upgrading (Magisk-uninstall.zip in TWRP, or flash
your stock boot image): 2.0 has phh-su built in, and Android 11 Magisk modules can stop Android
12 from booting.

Before writing anything the installer checks that the system partition is at least as large as
the image (about 3.5 GB) and that the image read out of the zip matches its SHA-256; it then
writes only the system partition, streamed from the zip, and verifies it. A phone whose system
partition is smaller than the image is refused and nothing is written.

Stock recoveries and "local update" apps reject this zip: they only accept packages signed
with the vendor's private OTA key. Use a custom recovery (TWRP), or fastbootd on devices with
dynamic partitions (the installer detects those and prints the fastboot steps):
  1. unzip {name}.zip system.img
  2. adb reboot fastboot
  3. fastboot flash system system.img
  4. fastboot reboot
  Only when switching from a different ROM (not Experience UI 1.x): fastboot -w before the
  reboot, which erases all user data.
  If it does not boot, flash your stock vbmeta with verity/verification disabled:
     fastboot --disable-verity --disable-verification flash vbmeta vbmeta.img

Root: phh-su (phh's Superuser) is built in, as in the 1.x bgS builds; apps ask for root through
the Superuser app. Magisk is not included and not needed.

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
    ap.add_argument("--recovery-image", help="also package this recovery image as recovery.img and fill "
                    "@RECOVERY_BYTES@ / @RECOVERY_SHA256@ (opt-in; needs --update-binary)")
    ap.add_argument("--kernel-image", help="also package this kernel boot image as kernel.img and fill "
                    "@KERNEL_BYTES@ / @KERNEL_SHA256@ (opt-in; needs --update-binary)")
    ap.add_argument("--split-mib", type=int, default=0,
                    help="store the system image as system.img.NNN pieces of this many MiB and fill "
                    "@IMAGE_PARTS@ / @IMAGE_PART_BYTES@ (opt-in; needs --update-binary)")
    ap.add_argument("--title", default="Experience UI 1.0.3 (Android 11 GSI)")
    ap.add_argument("--profile", choices=sorted(PROFILES), default="lineage18",
                    help="generic installer texts: lineage18 (1.0.3, Android 11, default) or pe12 (2.0, Android 12)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    unsigned = os.path.join(a.out, a.name + ".unsigned.zip")
    signed = os.path.join(a.out, a.name + ".zip")

    update_binary, readme = PROFILES[a.profile]
    if a.update_binary:
        update_binary = open(a.update_binary).read()
    image_bytes = os.path.getsize(a.image)
    parts = []   # (entry name, offset, length) of each piece with --split-mib
    if a.split_mib:
        if not a.update_binary or "@IMAGE_PARTS@" not in update_binary:
            sys.exit("--split-mib needs an --update-binary that reads @IMAGE_PARTS@ pieces")
        if not 1 <= a.split_mib <= 1024:
            sys.exit("--split-mib must be 1..1024 (MiB)")
        piece = a.split_mib << 20
        count = -(-image_bytes // piece)
        if not 1 <= count <= 999:
            sys.exit(f"{image_bytes} bytes in {a.split_mib} MiB pieces is {count} pieces (1..999 allowed)")
        parts = [(f"system.img.{i:03d}", i * piece, min(piece, image_bytes - i * piece)) for i in range(count)]
        update_binary = (update_binary.replace("@IMAGE_PARTS@", str(count))
                         .replace("@IMAGE_PART_BYTES@", str(piece)))
    # The device installers and the 2.0 generic installer carry the image size and SHA-256;
    # the 1.0.3 generic installer has no placeholders and is written unchanged.
    if a.update_binary or "@IMAGE_" in update_binary:
        sha = hashlib.sha256()
        with open(a.image, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 22), b""):
                sha.update(chunk)
        update_binary = (update_binary.replace("@IMAGE_BYTES@", str(image_bytes))
                         .replace("@IMAGE_SHA256@", sha.hexdigest()).replace("@TITLE@", a.title))
    if a.recovery_image:
        if not a.update_binary or "@RECOVERY_SHA256@" not in update_binary:
            sys.exit("--recovery-image needs an --update-binary that checks @RECOVERY_SHA256@")
        with open(a.recovery_image, "rb") as f:
            rec = f.read()
        if rec[:8] != b"ANDROID!":
            sys.exit(f"{a.recovery_image} is not an Android boot image (no ANDROID! magic)")
        update_binary = (update_binary.replace("@RECOVERY_BYTES@", str(len(rec)))
                         .replace("@RECOVERY_SHA256@", hashlib.sha256(rec).hexdigest()))
    if a.kernel_image:
        if not a.update_binary or "@KERNEL_SHA256@" not in update_binary:
            sys.exit("--kernel-image needs an --update-binary that checks @KERNEL_SHA256@")
        with open(a.kernel_image, "rb") as f:
            kern = f.read()
        if kern[:8] != b"ANDROID!":
            sys.exit(f"{a.kernel_image} is not an Android boot image (no ANDROID! magic)")
        update_binary = (update_binary.replace("@KERNEL_BYTES@", str(len(kern)))
                         .replace("@KERNEL_SHA256@", hashlib.sha256(kern).hexdigest()))
    # Checked after the option rules above, so a wrong --kernel-image/--recovery-image pairing is
    # named as such; an @IMAGE_PARTS@ installer built without --split-mib stops here.
    if "@" + "IMAGE_" in update_binary or "@TITLE@" in update_binary:
        sys.exit("unfilled placeholder in " + (a.update_binary or "the generic installer"))
    if "@" + "KERNEL_" in update_binary:
        sys.exit("unfilled @KERNEL_ placeholder in " + (a.update_binary or "the generic installer")
                 + " (pass --kernel-image)")
    if "@" + "RECOVERY_" in update_binary:
        sys.exit("unfilled @RECOVERY_ placeholder in " + (a.update_binary or "the generic installer")
                 + " (pass --recovery-image)")
    if a.readme:
        readme = open(a.readme).read()
    updater_script = f'ui_print("{a.title}");\nui_print("Installation is handled by update-binary.");\n'

    print(f"[zip] packaging {a.image} ({image_bytes / 2**20:.0f} MiB"
          + (f", as {len(parts)} pieces of at most {a.split_mib} MiB)" if parts else ")"))
    with zipfile.ZipFile(unsigned, "w", zipfile.ZIP_DEFLATED, allowZip64=True, compresslevel=6) as z:
        zi = zipfile.ZipInfo("META-INF/com/google/android/update-binary")
        zi.external_attr = 0o755 << 16
        z.writestr(zi, update_binary)
        z.writestr("META-INF/com/google/android/updater-script", updater_script)
        z.writestr("experience-README.txt", readme.format(name=a.name))
        if a.manifest and os.path.isfile(a.manifest):
            z.write(a.manifest, "experience-build-info.json")
        if a.recovery_image:
            z.write(a.recovery_image, "recovery.img")
        if a.kernel_image:
            z.write(a.kernel_image, "kernel.img")
        # The payload last, stored at a predictable name for the installer and fastboot.
        if not parts:
            z.write(a.image, "system.img")
        else:
            # Read piece by piece (the image may be a 22 GB sparse file); never held in memory.
            with open(a.image, "rb") as src:
                for name, off, length in parts:
                    zi = zipfile.ZipInfo(name, date_time=time.localtime(os.path.getmtime(a.image))[:6])
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zi.external_attr = 0o644 << 16
                    zi.file_size = length
                    src.seek(off)
                    left = length
                    with z.open(zi, "w") as dst:
                        while left:
                            buf = src.read(min(left, 1 << 22))
                            if not buf:
                                sys.exit(f"{a.image} ended early in {name}")
                            dst.write(buf)
                            left -= len(buf)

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
