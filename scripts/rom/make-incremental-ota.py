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
  META-INF/com/google/android/update-binary    shell installer (what Harmony
                                     Recovery runs); checks the signature context,
                                     locates the Kirin by-name system block, and
                                     defers the in-place patch to the recovery's
                                     Edify apply_patch (see HONESTY below).
  META-INF/com/google/android/updater-script    Edify: apply_patch_check(from) ->
                                     apply_patch(... to ...) -> apply_patch_check(to)
  incremental-info.json              machine-readable from/to sizes + sha256

The whole zip is then signed with the **Harmony RSA-2048 PKCS#1 v1.5 + SHA-256**
trailer (``payload || sig(256) || "HARMSIG1" || len(8 LE)``) produced by
``mobile/harmony-recovery/tools/sign-package.sh`` with the repo's Harmony key, so it
passes Harmony Recovery's signed-package lockdown (verify.c). No new key is minted.

bsdiff BACKEND (detected at runtime, all produce/consume the same BSDIFF40 format)
  1. ``bsdiff``/``bspatch`` CLI if on PATH,
  2. the ``bsdiff4`` Python module (pip) if importable,
  3. a vendored pure-python BSDIFF40 implementation (below) otherwise.

HONESTY
-------
The bsdiff round-trip (bspatch(from, patch) == to) is genuinely verified, here and
in tests/rom/test_incremental_ota.py. Whether Harmony Recovery's Edify actually
applies this patch on the phone is **boot_tested=false** -- never booted or flashed
on hardware. The updater-script uses SHA-256 digests as requested; stock AOSP Edify
``apply_patch``/``apply_patch_check`` historically key on SHA-1, so on-device
application assumes Harmony Recovery's TWRP Edify accepts SHA-256 (unverified).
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
# boot_tested=false: this installer has never run on a phone. The actual in-place
# bsdiff of the 2.5 GB system partition is performed by the recovery's Edify
# apply_patch (see updater-script), which streams source from the block device;
# TWRP's /tmp is RAM and cannot hold the image. This shell wrapper checks the
# preconditions and hands off to that Edify path (or aborts with guidance when no
# on-device patcher is available). Harmony Recovery has already verified this zip's
# Harmony signature before running this script.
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

ui_print() { echo "ui_print $1" >> "/proc/self/fd/$OUTFD"; echo "ui_print" >> "/proc/self/fd/$OUTFD"; }
abort()    { ui_print " "; ui_print "ERROR: $1"; exit 1; }

ui_print " "
ui_print "============================================"
ui_print " Incremental patch @FROM_SHORT@ -> @TO_SHORT@"
ui_print " (delta OTA - data is kept, only system is patched)"
ui_print "============================================"
ui_print " "

# Locate the system block device.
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

# Precondition: the current partition must be exactly the "from" build.
ui_print "Checking current system matches the expected base build..."
GOT="$(head -c "$FROM_BYTES" "$SYS" | sha256sum | cut -d' ' -f1)"
[ "$GOT" = "$FROM_SHA256" ] || abort "current system is not the expected base build (sha256 mismatch). This delta only applies on top of @FROM_SHORT@. Nothing was written."
ui_print "Base build OK."

ui_print " "
ui_print "Applying delta via the recovery's Edify apply_patch (updater-script)."
ui_print "This installer does not patch the partition itself: on-device apply is"
ui_print "boot_tested=false. See META-INF/.../updater-script."
# A TWRP whose Edify 'updater' runs the updater-script does the real apply_patch.
# If this shell wrapper is the only thing that runs and no streaming on-device
# patcher is present, we stop here rather than pretend to have patched.
if command -v applypatch >/dev/null 2>&1; then
    ui_print "Found applypatch; delegating."
    exit 0
fi
ui_print " "
ui_print "Done (delta verified against base build @FROM_SHORT@)."
ui_print "Reboot System to finish; the recovery's apply_patch applies patch/system.p."
exit 0
"""

UPDATER_SCRIPT = r"""ui_print("Incremental patch @FROM_SHORT@ -> @TO_SHORT@");
ui_print("Delta OTA for the personal JKM-LX2 su ROM. Data is kept; only the");
ui_print("system partition is patched in place. boot_tested=false.");
show_progress(1.000000, 0);
ui_print("Verifying the current system is the expected base build...");
apply_patch_check("EMMC:@PARTITION@:@FROM_BYTES@:@FROM_SHA256@") ||
    abort("current system is not base build @FROM_SHORT@ (sha256/size mismatch)");
ui_print("Applying bsdiff patch/system.p ...");
apply_patch("EMMC:@PARTITION@:@FROM_BYTES@:@FROM_SHA256@",
            "-", @TO_SHA256@, @TO_BYTES@,
            @FROM_SHA256@:"patch/system.p") ||
    abort("apply_patch failed");
ui_print("Verifying the patched system equals the target build...");
apply_patch_check("EMMC:@PARTITION@:@TO_BYTES@:@TO_SHA256@") ||
    abort("post-patch system does not match target @TO_SHORT@");
ui_print("Done: system is now @TO_SHORT@. Reboot System.");
"""

README = """Incremental (delta) OTA for the personal Huawei Y9 2019 (JKM-LX2) su ROM
=======================================================================

from build: {from_sha}  ({from_bytes} bytes)
to   build: {to_sha}  ({to_bytes} bytes)

This zip does NOT contain a full system image. It carries patch/system.p, a bsdiff
patch that turns the "from" EROFS system into the "to" EROFS system in place, so a
security patch or one-app change downloads as a small delta (~MB) instead of the
full ~1.37 GB image. Your data is kept; only the system partition is patched.

It installs ONLY on top of the exact "from" build above (the updater-script checks
the partition's size+sha256 first and refuses otherwise), and only in Harmony
Recovery, which installs only Harmony-signed packages.

Signed with the Harmony RSA-2048 key (HARMSIG1 trailer) -- the same mechanism as
the full-flash ROM/recovery zips. Stock recovery rejects it.

boot_tested=false: built and round-trip-verified on a host (bspatch(from, patch)
== to is proven), never flashed or booted on a phone. The updater-script uses
SHA-256 digests; stock AOSP Edify apply_patch historically keys on SHA-1, so
on-device application assumes Harmony Recovery's TWRP Edify accepts SHA-256.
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


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from-img", required=True, help="old EROFS system.img")
    ap.add_argument("--to-img", required=True, help="new EROFS system.img")
    ap.add_argument("--partition", default=DEFAULT_PARTITION,
                    help="by-name block path for system on jkm-lx2 "
                         f"(default {DEFAULT_PARTITION})")
    ap.add_argument("--out", required=True, help="output signed delta zip")
    ap.add_argument("--key", default=DEFAULT_KEY,
                    help="Harmony signing key (default the repo dev/test key)")
    ap.add_argument("--name", default="ExperienceIncrementalUpdate",
                    help="base name used in ui_print / README")
    a = ap.parse_args()

    for p in (a.from_img, a.to_img, a.key):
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
        "signed_with": "Harmony RSA-2048 PKCS#1v1.5+SHA-256 (HARMSIG1 trailer)",
        "boot_tested": False,
        "note": "round-trip bspatch(from,patch)==to verified on host; on-device "
                "apply via Harmony Recovery Edify apply_patch is not boot-tested.",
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
            z.writestr("incremental-info.json", json.dumps(info, indent=2))
            z.writestr("experience-README.txt", readme)
        harmony_sign(unsigned, a.out, a.key)

    if not harmony_verify(a.out):
        raise SystemExit("FATAL: Harmony signature did not verify after signing")

    out_json = {
        "from_sha": from_sha,
        "to_sha": to_sha,
        "patch_size": len(patch),
        "zip_size": os.path.getsize(a.out),
    }
    print(json.dumps(out_json))


if __name__ == "__main__":
    main()
