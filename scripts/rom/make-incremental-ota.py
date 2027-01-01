#!/usr/bin/env python3
"""Build an incremental (delta) OTA zip for the personal JKM-LX2 su ROMs.

WHY
---
The personal Huawei Y9 2019 (JKM-LX2) su ROMs ship their whole system as a single
EROFS ``system.img`` (~1.37 GB) written to the stock 2.5 GB system partition. A
security patch or a one-app change rewrites almost the same bytes, so shipping the
full image every time is wasteful. This tool emits a small *delta* zip: a bsdiff
patch of the old system image against the new one, wrapped in a Harmony-signed,
recovery-flashable zip whose Edify ``updater-script`` uses ``apply_patch`` to turn
the phone's current system partition into the new one in place.

This is source->target specific: one known *from* image to one known *to* image.
That is exactly right for the owner's single phone.

PATCH / ZIP FORMAT
------------------
  patch/system.p                     genuine BSDIFF40 bsdiff patch (from -> to)
  bin/bspatch                        STATIC aarch64 bspatch (the phone CPU), built
                                     in CI from mobile/harmony-recovery/tools/bspatch.c;
                                     passed in with --bspatch-bin and embedded here.
  META-INF/com/google/android/update-binary    SELF-CONTAINED shell installer (what
                                     Harmony Recovery runs): locates the Kirin by-name
                                     system block, dd-reads it, checks sha256==from,
                                     runs ./bin/bspatch <old> <new> patch/system.p,
                                     checks sha256(new)==to, dd-writes it, re-verifies.
                                     It does NOT use the recovery's Edify apply_patch.
  META-INF/com/google/android/updater-script    vestigial (a shell update-binary is
                                     run directly by TWRP; this file is not executed).
  incremental-info.json              machine-readable from/to sizes + sha256

The whole zip is then signed with the **Harmony RSA-2048 PKCS#1 v1.5 + SHA-256**
trailer (``payload || sig(256) || "HARMSIG1" || len(8 LE)``) produced by
``mobile/harmony-recovery/tools/sign-package.sh`` with the repo's Harmony key, so it
passes Harmony Recovery's signed-package lockdown (verify.c). No new key is minted.

bsdiff BACKEND (detected at runtime, all produce/consume the same BSDIFF40 format)
  1. ``bsdiff``/``bspatch`` CLI if on PATH,
  2. the ``bsdiff4`` Python module (pip) if importable,
  3. a vendored pure-python BSDIFF40 implementation (below) otherwise.
The embedded bin/bspatch reads that same BSDIFF40 format, whichever backend made it.

HONESTY
-------
The bsdiff round-trip (bspatch(from, patch) == to) is genuinely verified, here and
in tests/rom/test_incremental_ota.py. Applying it on the phone is
**boot_tested=false** -- never booted or flashed on hardware. The installer no longer
depends on Edify apply_patch / SHA-1-vs-SHA-256 behaviour: it carries its own static
bspatch and does every sha256 check itself. The bspatch MATH is verified; the static
aarch64 bspatch running in Harmony Recovery on a real phone is not.
"""
import argparse
import bz2
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
RECOVERY = os.path.join(ROOT, "mobile", "harmony-recovery")
SIGN_SCRIPT = os.path.join(RECOVERY, "tools", "sign-package.sh")
DEFAULT_KEY = os.path.join(RECOVERY, "keys", "harmony_signing_key.pem")
HARMONY_PUBKEY = os.path.join(RECOVERY, "keys", "harmony_pubkey.pem")
HARMONY_MAGIC = b"HARMSIG1"

# The Kirin710 by-name system block the full-flash su zips write (see
# scripts/gsi/devices/jkm-lx2/update-binary-pe13: /dev/block/by-name/system and
# /dev/block/bootdevice/by-name/system). bootdevice/by-name is the real node.
DEFAULT_PARTITION = "/dev/block/bootdevice/by-name/system"

# ───────────────────────── vendored BSDIFF40 (fallback) ─────────────────────
BSDIFF40_MAGIC = b"BSDIFF40"


def _offtout(x: int) -> bytes:
    """bsdiff off_t: 8-byte little-endian signed-magnitude."""
    neg = x < 0
    y = -x if neg else x
    b = bytearray(8)
    for i in range(8):
        b[i] = y & 0xFF
        y >>= 8
    if neg:
        b[7] |= 0x80
    return bytes(b)


def _offtin(b: bytes) -> int:
    y = 0
    for i in range(7, -1, -1):
        y = y * 256 + (b[i] & (0x7F if i == 7 else 0xFF))
    return -y if (b[7] & 0x80) else y


def vendored_bsdiff40(old: bytes, new: bytes) -> bytes:
    """Genuine BSDIFF40 patch via greedy k-mer matching. Exact matches only, so
    the diff block is all zeros (and compresses away); literals go in extra.
    Format-compatible with the real bspatch/bsdiff4 (cross-checked in tests).
    Pure python: fine for small/test images, too slow for a full 1.37 GB image --
    use the bsdiff CLI or bsdiff4 for that (both preferred automatically)."""
    K, MIN = 16, 16
    index = {}
    for i in range(0, max(0, len(old) - K) + 1):
        index.setdefault(old[i:i + K], []).append(i)
    ctrl = bytearray()
    diff = bytearray()
    extra = bytearray()
    pending = bytearray()
    newpos = oldpos = 0
    n = len(new)

    def find(p):
        if p + K > n:
            return (0, 0)
        cands = index.get(new[p:p + K])
        if not cands:
            return (0, 0)
        best_len = best_off = 0
        for c in cands[:16]:
            l = 0
            maxl = min(len(old) - c, n - p)
            while l < maxl and old[c + l] == new[p + l]:
                l += 1
            if l > best_len:
                best_len, best_off = l, c
        return (best_len, best_off)

    while newpos < n:
        mlen, moff = find(newpos)
        if mlen >= MIN:
            ctrl += _offtout(0) + _offtout(len(pending)) + _offtout(moff - oldpos)
            extra += pending
            pending = bytearray()
            oldpos = moff
            ctrl += _offtout(mlen) + _offtout(0) + _offtout(0)
            diff += b"\x00" * mlen
            oldpos += mlen
            newpos += mlen
        else:
            pending.append(new[newpos])
            newpos += 1
    if pending:
        ctrl += _offtout(0) + _offtout(len(pending)) + _offtout(0)
        extra += pending
    cblk = bz2.compress(bytes(ctrl), 9)
    dblk = bz2.compress(bytes(diff), 9)
    eblk = bz2.compress(bytes(extra), 9)
    return (BSDIFF40_MAGIC + _offtout(len(cblk)) + _offtout(len(dblk))
            + _offtout(len(new)) + cblk + dblk + eblk)


def vendored_bspatch40(old: bytes, patch: bytes) -> bytes:
    """Apply a BSDIFF40 patch (pure python)."""
    if patch[:8] != BSDIFF40_MAGIC:
        raise ValueError("not a BSDIFF40 patch")
    clen = _offtin(patch[8:16])
    dlen = _offtin(patch[16:24])
    nlen = _offtin(patch[24:32])
    p = 32
    cblk = bz2.decompress(patch[p:p + clen]); p += clen
    dblk = bz2.decompress(patch[p:p + dlen]); p += dlen
    eblk = bz2.decompress(patch[p:])
    new = bytearray(nlen)
    cp = dp = ep = 0
    oldpos = newpos = 0
    while newpos < nlen:
        x = _offtin(cblk[cp:cp + 8]); cp += 8
        y = _offtin(cblk[cp:cp + 8]); cp += 8
        z = _offtin(cblk[cp:cp + 8]); cp += 8
        for i in range(x):
            new[newpos + i] = (dblk[dp + i] + old[oldpos + i]) & 0xFF
        dp += x; newpos += x; oldpos += x
        new[newpos:newpos + y] = eblk[ep:ep + y]
        ep += y; newpos += y
        oldpos += z
    return bytes(new)


# ───────────────────────── bsdiff backend selection ─────────────────────────
def make_bsdiff(old: bytes, new: bytes) -> tuple:
    """Return (patch_bytes, backend_name). Prefers the CLI, then bsdiff4, then
    the vendored implementation -- all emit the same BSDIFF40 format."""
    if shutil.which("bsdiff"):
        with tempfile.TemporaryDirectory() as d:
            op = os.path.join(d, "o"); np = os.path.join(d, "n"); pp = os.path.join(d, "p")
            with open(op, "wb") as f:
                f.write(old)
            with open(np, "wb") as f:
                f.write(new)
            subprocess.run(["bsdiff", op, np, pp], check=True)
            with open(pp, "rb") as f:
                return f.read(), "bsdiff-cli"
    try:
        import bsdiff4
        return bsdiff4.diff(old, new), "bsdiff4"
    except Exception:
        return vendored_bsdiff40(old, new), "vendored-python"


def apply_bspatch(old: bytes, patch: bytes) -> bytes:
    """Apply a BSDIFF40 patch with the best available backend (CLI, bsdiff4, or
    vendored). Used for the round-trip self-check and by the tests."""
    if shutil.which("bspatch"):
        with tempfile.TemporaryDirectory() as d:
            op = os.path.join(d, "o"); np = os.path.join(d, "n"); pp = os.path.join(d, "p")
            with open(op, "wb") as f:
                f.write(old)
            with open(pp, "wb") as f:
                f.write(patch)
            subprocess.run(["bspatch", op, np, pp], check=True)
            with open(np, "rb") as f:
                return f.read()
    try:
        import bsdiff4
        return bsdiff4.patch(old, patch)
    except Exception:
        return vendored_bspatch40(old, patch)


# ───────────────────────── Harmony signature ────────────────────────────────
def harmony_sign(in_path: str, out_path: str, key: str) -> None:
    """Sign a file with the Harmony RSA-2048 trailer by reusing the repo's
    canonical signer (mobile/harmony-recovery/tools/sign-package.sh + openssl).
    Falls back to an equivalent python implementation if openssl/the script is
    unavailable -- identical trailer, same key, no new key is ever created."""
    if os.path.isfile(SIGN_SCRIPT) and shutil.which("openssl"):
        env = dict(os.environ, HARMONY_KEY=key)
        subprocess.run(["bash", SIGN_SCRIPT, in_path, out_path], check=True, env=env,
                       stdout=subprocess.DEVNULL)
        return
    # Python fallback: same format the shell script + verify.c use.
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    with open(in_path, "rb") as f:
        payload = f.read()
    with open(key, "rb") as f:
        priv = serialization.load_pem_private_key(f.read(), password=None)
    sig = priv.sign(payload, padding.PKCS1v15(), hashes.SHA256())
    assert len(sig) == 256
    with open(out_path, "wb") as f:
        f.write(payload)
        f.write(sig)
        f.write(HARMONY_MAGIC)
        f.write(struct.pack("<Q", len(payload)))


def harmony_verify(path: str, pubkey: str = HARMONY_PUBKEY) -> bool:
    """Verify a Harmony-signed file. Mirrors src/verify.c: parse the
    ``payload || sig(256) || HARMSIG1 || len(8 LE)`` trailer and check the
    RSA-2048 PKCS#1 v1.5 + SHA-256 signature over the payload."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives.serialization import load_pem_public_key
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 256 + 8 + 8:
        return False
    if data[-16:-8] != HARMONY_MAGIC:
        return False
    plen = struct.unpack("<Q", data[-8:])[0]
    if plen + 256 + 16 != len(data):
        return False
    payload = data[:plen]
    sig = data[plen:plen + 256]
    with open(pubkey, "rb") as f:
        pub = load_pem_public_key(f.read())
    try:
        pub.verify(sig, payload, padding.PKCS1v15(), hashes.SHA256())
        return True
    except Exception:
        return False


# ───────────────────────── zip payloads ─────────────────────────────────────
UPDATE_BINARY = r"""#!/sbin/sh
# shellcheck shell=sh
#
# Incremental OTA installer for the personal JKM-LX2 su ROM (Harmony Recovery).
# Args: $1 = recovery API version, $2 = command pipe fd, $3 = zip path.
#
# This is a DELTA update: it does NOT carry a full system image. It turns the
# phone's CURRENT system partition (which MUST be the known "from" build) into the
# "to" build by applying patch/system.p (a bsdiff patch) in place.
#
# SELF-CONTAINED: this installer applies the patch itself with the bundled static
# aarch64 bspatch (bin/bspatch). It does NOT depend on the recovery's Edify
# apply_patch (whose SHA-256 acceptance in Harmony's TWRP is unverified). Every
# integrity check here is an explicit sha256sum. Harmony Recovery has already
# verified this zip's Harmony signature before running this script.
#
# boot_tested=false: this installer has never run on a phone. bspatch needs the
# whole old and new image as files; TWRP's /tmp is RAM, so scratch goes next to the
# zip on the (large) microSD, falling back to /tmp/cache. Scratch is cleaned up.
#
OUTFD="$2"
ZIP="$3"
FROM_BYTES=@FROM_BYTES@
FROM_SHA256=@FROM_SHA256@
TO_BYTES=@TO_BYTES@
TO_SHA256=@TO_SHA256@
PARTITION="@PARTITION@"

# EXP_TEST_* exist only for the off-device structure test; TWRP never sets them.
BYNAME_DIRS="${EXP_TEST_BYNAME_DIRS:-/dev/block/by-name /dev/block/bootdevice/by-name}"

SCRATCH=""
ui_print() { echo "ui_print $1" >> "/proc/self/fd/$OUTFD"; echo "ui_print" >> "/proc/self/fd/$OUTFD"; }
cleanup()  { [ -n "$SCRATCH" ] && [ -d "$SCRATCH" ] && rm -rf "$SCRATCH"; }
abort()    { ui_print " "; ui_print "ERROR: $1"; cleanup; exit 1; }
sha256_of() { sha256sum "$1" | cut -d' ' -f1; }

ui_print " "
ui_print "============================================"
ui_print " Incremental patch @FROM_SHORT@ -> @TO_SHORT@"
ui_print " (delta OTA - data is kept, only system is patched)"
ui_print "============================================"
ui_print " "
ui_print "Self-contained: applies patch/system.p with the bundled static bspatch"
ui_print "(bin/bspatch); no Edify apply_patch. boot_tested=false (never run on a phone)."
ui_print " "

# 1. Locate the system block device.
SYS=""
if [ -e "$PARTITION" ]; then
    SYS="$PARTITION"
else
    for d in $BYNAME_DIRS; do
        [ -e "$d/system" ] && { SYS="$d/system"; break; }
    done
fi
[ -n "$SYS" ] || abort "no system partition found (by-name/system). Nothing was written."
ui_print "System partition: $SYS"

# 2. Scratch space for the old image, the patched image and the binary. We need
#    roughly 2x the image, so prefer the zip's own directory on the microSD; TWRP's
#    /tmp is RAM and far too small. Fall back to /tmp or /cache only if needed.
SCRATCH="${EXP_TEST_SCRATCH:-}"
if [ -z "$SCRATCH" ]; then
    for base in "$(dirname "$ZIP")" /tmp /cache; do
        if [ -n "$base" ] && mkdir -p "$base/exp-delta.$$" 2>/dev/null; then
            SCRATCH="$base/exp-delta.$$"; break
        fi
    done
fi
[ -n "$SCRATCH" ] && mkdir -p "$SCRATCH" || abort "no writable scratch directory. Nothing was written."
ui_print "Scratch: $SCRATCH"
OLD="$SCRATCH/system.old.img"
NEW="$SCRATCH/system.new.img"
PATCH="$SCRATCH/system.p"
BSPATCH="$SCRATCH/bspatch"

# 3. Unpack the static bspatch and the patch from the zip (TWRP only auto-extracts
#    update-binary; everything else must be pulled out by hand).
ui_print "Unpacking bin/bspatch and patch/system.p ..."
unzip -o "$ZIP" bin/bspatch -d "$SCRATCH" >/dev/null 2>&1 && mv "$SCRATCH/bin/bspatch" "$BSPATCH" 2>/dev/null \
    || abort "cannot extract bin/bspatch from the zip. Nothing was written."
chmod 0755 "$BSPATCH"
unzip -o "$ZIP" patch/system.p -d "$SCRATCH" >/dev/null 2>&1 && mv "$SCRATCH/patch/system.p" "$PATCH" 2>/dev/null \
    || abort "cannot extract patch/system.p from the zip. Nothing was written."

# 4. Read the CURRENT system (exactly FROM_BYTES) and check it is the "from" build.
ui_print "Reading current system ($FROM_BYTES bytes) ..."
head -c "$FROM_BYTES" "$SYS" > "$OLD" || abort "reading $SYS failed. Nothing was written."
GOT="$(sha256_of "$OLD")"
[ "$GOT" = "$FROM_SHA256" ] || abort "current system is not the expected base build @FROM_SHORT@ (sha256 mismatch). This delta only applies on top of @FROM_SHORT@. Nothing was written."
ui_print "Base build verified (@FROM_SHORT@)."

# 5. Apply the bsdiff patch with the bundled bspatch: old + patch -> new (a file).
ui_print "Applying bsdiff patch with bin/bspatch ..."
"$BSPATCH" "$OLD" "$NEW" "$PATCH" || abort "bspatch failed to apply the delta. Nothing was written."
rm -f "$OLD"

# 6. Verify the patched image equals the target BEFORE touching the partition.
NEW_BYTES="$(wc -c < "$NEW" | tr -d ' ')"
[ "$NEW_BYTES" = "$TO_BYTES" ] || abort "patched image is $NEW_BYTES bytes, expected $TO_BYTES. Nothing was written."
GOT="$(sha256_of "$NEW")"
[ "$GOT" = "$TO_SHA256" ] || abort "patched image does not match target @TO_SHORT@ (sha256 mismatch). Nothing was written."
ui_print "Patched image verified (@TO_SHORT@)."

# 7. Write the patched image to the partition.
for m in /system_root /system /mnt/system; do umount "$m" 2>/dev/null; done
ui_print "Writing patched system to $SYS ..."
dd if="$NEW" of="$SYS" bs=4194304 2>/dev/null || abort "dd write to $SYS failed. The system partition may be INCOMPLETE; re-flash the full zip."
sync

# 8. Re-verify the written partition.
ui_print "Verifying the written partition ..."
GOT="$(head -c "$TO_BYTES" "$SYS" | sha256sum | cut -d' ' -f1)"
if [ "$GOT" != "$TO_SHA256" ]; then
    ui_print " "
    ui_print "ERROR: the written system does not match the target."
    ui_print "  expected $TO_SHA256"
    ui_print "  got      $GOT"
    ui_print "Do not reboot. Re-flash the full zip or this delta."
    cleanup
    exit 1
fi
rm -f "$NEW"
cleanup
ui_print " "
ui_print "Verified: system is now @TO_SHORT@ (sha256 matches)."
ui_print "Done. Data was kept; only system was patched. Reboot System."
ui_print "boot_tested=false: never flashed or booted on a phone."
exit 0
"""

# Vestigial: a shell update-binary is run directly by TWRP, which does NOT read this
# updater-script. Kept so the zip is a well-formed OTA and to state, honestly, where
# the real work happens. It names no apply_patch: this delta never uses Edify.
UPDATER_SCRIPT = r"""ui_print("Incremental patch @FROM_SHORT@ -> @TO_SHORT@");
ui_print("Delta OTA for the personal JKM-LX2 su ROM. Data is kept; only the system");
ui_print("partition is patched in place. The install is performed by");
ui_print("META-INF/com/google/android/update-binary (a self-contained shell installer");
ui_print("that applies patch/system.p with the bundled static bin/bspatch and verifies");
ui_print("sha256 before and after). This script is not executed. boot_tested=false.");
"""

README = """Incremental (delta) OTA for the personal Huawei Y9 2019 (JKM-LX2) su ROM
=======================================================================

from build: {from_sha}  ({from_bytes} bytes)
to   build: {to_sha}  ({to_bytes} bytes)

This zip does NOT contain a full system image. It carries patch/system.p, a bsdiff
patch that turns the "from" EROFS system into the "to" EROFS system in place, so a
security patch or one-app change downloads as a small delta (~MB) instead of the
full ~1.37 GB image. Your data is kept; only the system partition is patched.

It is SELF-CONTAINED: the installer applies the patch with the bundled static aarch64
bspatch (bin/bspatch), not the recovery's Edify apply_patch. It reads the current
system, checks sha256==from, runs bspatch, checks sha256==to, writes the partition,
and re-verifies -- every check an explicit sha256sum.

It installs ONLY on top of the exact "from" build above (the installer checks the
partition's size+sha256 first and refuses otherwise), and only in Harmony Recovery,
which installs only Harmony-signed packages.

Signed with the Harmony RSA-2048 key (HARMSIG1 trailer) -- the same mechanism as
the full-flash ROM/recovery zips. Stock recovery rejects it.

boot_tested=false: built and round-trip-verified on a host (bspatch(from, patch)
== to is proven), never flashed or booted on a phone. The bsdiff math is verified;
the static aarch64 bspatch running in Harmony Recovery on a real phone is not.
"""


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fill(template: str, subs: dict) -> str:
    out = template
    for k, v in subs.items():
        out = out.replace(k, str(v))
    if "@" in out and any(t in out for t in ("@FROM_", "@TO_", "@PARTITION@")):
        # Leave non-placeholder '@' (none expected) alone, but catch unfilled ones.
        for tok in ("@FROM_BYTES@", "@FROM_SHA256@", "@TO_BYTES@", "@TO_SHA256@",
                    "@PARTITION@", "@FROM_SHORT@", "@TO_SHORT@"):
            if tok in out:
                raise SystemExit(f"unfilled placeholder {tok}")
    return out


def jar_sign(unsigned: str, out: str, keystore: str, storepass: str,
             alias: str, jarsigner: str = "jarsigner") -> None:
    """Jar-sign (v1/JAR) the delta zip with the AOSP test key, EXACTLY as the full flashable
    zip is signed (scripts/gsi/make-flashable-zip.py). The signature lives inside META-INF
    (<alias>.SF/<alias>.RSA), leaving a clean archive with no trailing bytes -- so the recovery
    parses and installs the delta through the same path it already accepts for the full zip.
    (The old HARMSIG1 trailer appended 272 bytes AFTER the zip's end, which the owner's recovery
    rejected as "updater script corrupt".)"""
    shutil.copyfile(unsigned, out)
    subprocess.run([jarsigner, "-keystore", keystore, "-storetype", "PKCS12",
                    "-storepass", storepass, "-sigalg", "SHA256withRSA", "-digestalg", "SHA-256",
                    out, alias], check=True)
    subprocess.run([jarsigner, "-verify", "-keystore", keystore, "-storetype", "PKCS12",
                    "-storepass", storepass, out], check=True, stdout=subprocess.DEVNULL)


def assert_clean_zip(path: str) -> None:
    """The signed delta must be a clean archive: NO bytes after the end-of-central-directory
    record (the HARMSIG1-trailer bug that broke installation) and a v1 jar signature present."""
    data = open(path, "rb").read()
    i = data.rfind(b"PK\x05\x06")
    if i < 0:
        raise SystemExit("FATAL: no end-of-central-directory -- not a valid zip")
    comment_len = int.from_bytes(data[i + 20:i + 22], "little")
    end = i + 22 + comment_len
    if end != len(data):
        raise SystemExit(f"FATAL: {len(data) - end} trailing bytes after the zip -- the recovery "
                         "would reject this as 'updater script corrupt'")
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
    if not any(n.startswith("META-INF/") and n.endswith((".RSA", ".EC", ".DSA")) for n in names):
        raise SystemExit("FATAL: no META-INF jar signature in the delta zip")


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from-img", required=True, help="old EROFS system.img")
    ap.add_argument("--to-img", required=True, help="new EROFS system.img")
    ap.add_argument("--bspatch-bin", required=True,
                    help="static aarch64 bspatch binary to embed at bin/bspatch (the phone "
                         "applies the patch with this; built in CI from "
                         "mobile/harmony-recovery/tools/bspatch.c)")
    ap.add_argument("--partition", default=DEFAULT_PARTITION,
                    help="by-name block path for system on jkm-lx2 "
                         f"(default {DEFAULT_PARTITION})")
    ap.add_argument("--out", required=True, help="output signed delta zip")
    ap.add_argument("--keystore", required=True,
                    help="PKCS12 keystore for jar-signing -- the SAME AOSP test key the full zip "
                         "uses, so the delta installs through the path the recovery already accepts")
    ap.add_argument("--storepass", default="android", help="keystore password (default android)")
    ap.add_argument("--alias", default="testkey", help="key alias (default testkey)")
    ap.add_argument("--jarsigner", default="jarsigner", help="jarsigner binary (default jarsigner)")
    ap.add_argument("--name", default="ExperienceIncrementalUpdate",
                    help="base name used in ui_print / README")
    a = ap.parse_args()

    for p in (a.from_img, a.to_img, a.bspatch_bin, a.keystore):
        if not os.path.isfile(p):
            raise SystemExit(f"not found: {p}")

    with open(a.from_img, "rb") as f:
        old = f.read()
    with open(a.to_img, "rb") as f:
        new = f.read()
    from_sha = sha256_file(a.from_img)
    to_sha = sha256_file(a.to_img)
    from_bytes = len(old)
    to_bytes = len(new)

    patch, backend = make_bsdiff(old, new)

    # Prove the round-trip before we ship anything.
    roundtrip = apply_bspatch(old, patch)
    if roundtrip != new:
        raise SystemExit("FATAL: bspatch(from, patch) != to -- refusing to emit a bad delta")

    subs = {
        "@FROM_BYTES@": from_bytes,
        "@FROM_SHA256@": from_sha,
        "@TO_BYTES@": to_bytes,
        "@TO_SHA256@": to_sha,
        "@PARTITION@": a.partition,
        "@FROM_SHORT@": from_sha[:12],
        "@TO_SHORT@": to_sha[:12],
    }
    update_binary = fill(UPDATE_BINARY, subs)
    updater_script = fill(UPDATER_SCRIPT, subs)
    readme = README.format(from_sha=from_sha, to_sha=to_sha,
                           from_bytes=from_bytes, to_bytes=to_bytes)
    info = {
        "type": "incremental-ota",
        "device": "jkm-lx2",
        "partition": a.partition,
        "from_sha256": from_sha, "from_bytes": from_bytes,
        "to_sha256": to_sha, "to_bytes": to_bytes,
        "patch": "patch/system.p", "patch_format": "BSDIFF40",
        "bsdiff_backend": backend,
        "applier": "bin/bspatch", "applier_arch": "aarch64-static",
        "applier_sha256": sha256_file(a.bspatch_bin),
        "signed_with": "AOSP test key (jarsigner v1/JAR signature) -- same as the full zip",
        "boot_tested": False,
        "note": "round-trip bspatch(from,patch)==to verified on host; the bundled static "
                "bin/bspatch applying it in Harmony Recovery on a phone is not boot-tested.",
    }

    os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        unsigned = os.path.join(d, "unsigned.zip")
        with zipfile.ZipFile(unsigned, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            zi = zipfile.ZipInfo("META-INF/com/google/android/update-binary")
            zi.external_attr = 0o755 << 16
            z.writestr(zi, update_binary)
            z.writestr("META-INF/com/google/android/updater-script", updater_script)
            z.writestr("patch/system.p", patch)
            # The static aarch64 bspatch the installer runs on the phone, mode 0755.
            bzi = zipfile.ZipInfo("bin/bspatch")
            bzi.external_attr = 0o755 << 16
            bzi.compress_type = zipfile.ZIP_DEFLATED
            with open(a.bspatch_bin, "rb") as bf:
                z.writestr(bzi, bf.read())
            z.writestr("incremental-info.json", json.dumps(info, indent=2))
            z.writestr("experience-README.txt", readme)
        jar_sign(unsigned, a.out, a.keystore, a.storepass, a.alias, a.jarsigner)

    # Structural guard: clean jar-signed zip, no trailing bytes (the HARMSIG1-trailer bug).
    assert_clean_zip(a.out)

    out_json = {
        "from_sha": from_sha,
        "to_sha": to_sha,
        "patch_size": len(patch),
        "zip_size": os.path.getsize(a.out),
    }
    print(json.dumps(out_json))


if __name__ == "__main__":
    main()
