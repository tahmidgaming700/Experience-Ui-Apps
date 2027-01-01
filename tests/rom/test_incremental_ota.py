"""Tests for scripts/rom/make-incremental-ota.py — incremental (delta) OTA foundation.

The core guarantee is round-trip correctness: the bsdiff patch in the delta zip,
applied independently to the "from" system image bytes, must reproduce the "to"
system image bytes exactly. These tests also check the recovery-flashable zip
structure, the self-contained shell update-binary, and — crucially — the signing.

SIGNING (why this file was rewritten)
-------------------------------------
The delta used to be signed with the Harmony ``HARMSIG1`` trailer, which appends
272 bytes (sig(256) + magic(8) + len(8)) AFTER the zip's end-of-central-directory.
The owner's recovery rejected that as "updater script corrupt", while the FULL zip
— JAR-signed (v1) with the AOSP test key, signature inside META-INF, clean archive
— installs fine. So make-incremental-ota.py now JAR-signs the delta with the SAME
AOSP test key, leaving a clean archive with no trailing bytes. These tests prove:
  (a) assert_clean_zip passes — NO bytes after the EOCD;
  (b) the zip carries META-INF/<alias>.RSA + <alias>.SF (v1 jar signature) plus
      META-INF/com/google/android/update-binary;
  (c) ``jarsigner -verify`` succeeds on the output;
  (d) the bsdiff round-trip still holds (bspatch(from, patch) == to);
  (e) bin/bspatch and patch/system.p are present.

No phone is needed: everything here is host-side. Where mkfs.erofs is available the
two images are REAL EROFS filesystems differing by one file (simulating a one-app /
build.prop change); otherwise the test falls back to byte blobs that still prove the
round-trip. boot_tested=false: nothing here is flashed or booted on hardware.

Written as unittest.TestCase classes so they run GREEN under both
``python3 -m pytest tests/rom/test_incremental_ota.py -q`` and ``unittest``.
"""

import hashlib
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
import zipfile

try:  # CI may run this under `unittest discover` without pytest installed.
    import pytest  # noqa: F401
except ModuleNotFoundError:
    pytest = None

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "rom" / "make-incremental-ota.py"

ALIAS = "testkey"
STOREPASS = "android"

# The delta is now always JAR-signed, so producing a delta zip needs jarsigner and a
# way to mint a throwaway PKCS12 keystore (keytool, or openssl to build one). When
# neither is present the delta-building tests are skipped; the pure round-trip / bsdiff
# tests (which do not build a zip) always run.
HAVE_JARSIGNER = shutil.which("jarsigner") is not None
HAVE_KEYSTORE_TOOL = shutil.which("keytool") is not None or shutil.which("openssl") is not None
CAN_BUILD_DELTA = HAVE_JARSIGNER and HAVE_KEYSTORE_TOOL


def _load_module():
    spec = importlib.util.spec_from_file_location("make_incremental_ota", str(SCRIPT))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MOD = _load_module()


def _sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _make_keystore(dirpath: pathlib.Path, alias: str = ALIAS,
                   storepass: str = STOREPASS) -> pathlib.Path:
    """Mint a throwaway self-signed PKCS12 keystore for jar-signing the test delta.
    Prefers keytool; falls back to openssl (self-signed cert -> `pkcs12 -export`).
    This key never leaves the test's temp dir."""
    ks = dirpath / "testkey.p12"
    if shutil.which("keytool"):
        subprocess.run(
            ["keytool", "-genkeypair", "-keystore", str(ks), "-storetype", "PKCS12",
             "-storepass", storepass, "-keypass", storepass, "-alias", alias,
             "-keyalg", "RSA", "-keysize", "2048", "-validity", "3650",
             "-dname", "CN=Incremental OTA test key"],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return ks
    # openssl fallback: self-signed cert, then export a PKCS12 keystore under <alias>.
    key = dirpath / "k.pem"
    crt = dirpath / "c.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
         "-keyout", str(key), "-out", str(crt), "-days", "3650",
         "-subj", "/CN=Incremental OTA test key"],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(
        ["openssl", "pkcs12", "-export", "-inkey", str(key), "-in", str(crt),
         "-name", alias, "-out", str(ks), "-passout", "pass:" + storepass],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return ks


def _build_images(dirpath: pathlib.Path):
    """Return (from_img, to_img) paths. Real EROFS if mkfs.erofs exists, else blobs.
    The two differ only in a small 'build.prop'-like file; a large stable blob is
    shared so the delta is a small fraction of the whole image."""
    # A deterministic ~512 KiB stable payload shared by both images.
    stable = bytes((i * 2654435761) & 0xFF for i in range(512 * 1024))
    if shutil.which("mkfs.erofs"):
        src_from = dirpath / "from"
        src_to = dirpath / "to"
        for s in (src_from, src_to):
            s.mkdir(parents=True)
            (s / "stable.bin").write_bytes(stable)
        (src_from / "build.prop").write_text(
            "ro.build.version.incremental=1001\nro.build.version.security_patch=2026-12-01\n")
        (src_to / "build.prop").write_text(
            "ro.build.version.incremental=1002\nro.build.version.security_patch=2027-01-01\n")
        from_img = dirpath / "from.img"
        to_img = dirpath / "to.img"
        subprocess.run(["mkfs.erofs", str(from_img), str(src_from)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["mkfs.erofs", str(to_img), str(src_to)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return from_img, to_img, True
    # Fallback: byte blobs differing by one small region.
    from_b = bytearray(stable)
    to_b = bytearray(stable)
    tag_from = b"ro.build.security_patch=2026-12-01\x00"
    tag_to = b"ro.build.security_patch=2027-01-01\x00"
    from_b[1000:1000 + len(tag_from)] = tag_from
    to_b[1000:1000 + len(tag_to)] = tag_to
    from_img = dirpath / "from.img"
    to_img = dirpath / "to.img"
    from_img.write_bytes(bytes(from_b))
    to_img.write_bytes(bytes(to_b))
    return from_img, to_img, False


def _dummy_bspatch(dirpath: pathlib.Path) -> pathlib.Path:
    """A stand-in for the static aarch64 bspatch. The unit tests check packaging,
    not the aarch64 compile (done in CI), so any bytes with an ELF-ish header do.
    It is embedded at bin/bspatch and never executed here."""
    p = dirpath / "bspatch.aarch64"
    p.write_bytes(b"\x7fELF" + b"\x00dummy-aarch64-bspatch-for-packaging-tests\x00" * 4)
    return p


def _make_delta(workdir: pathlib.Path, from_img, to_img, partition=None, bspatch=None,
                keystore=None):
    out = workdir / "delta.zip"
    if bspatch is None:
        bspatch = _dummy_bspatch(workdir)
    if keystore is None:
        keystore = _make_keystore(workdir)
    cmd = ["python3", "-I", str(SCRIPT), "--from-img", str(from_img),
           "--to-img", str(to_img), "--bspatch-bin", str(bspatch), "--out", str(out),
           "--keystore", str(keystore), "--storepass", STOREPASS, "--alias", ALIAS]
    if partition:
        cmd += ["--partition", partition]
    res = subprocess.run(cmd, check=True, capture_output=True, text=True)
    info = json.loads(res.stdout.strip().splitlines()[-1])
    return out, info


class TestRoundTrip(unittest.TestCase):
    """The critical proof: independently bspatch(from, patch) == to."""

    @unittest.skipUnless(CAN_BUILD_DELTA, "jarsigner/keystore tool unavailable")
    def test_patch_roundtrip_reproduces_target(self):
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            from_img, to_img, is_erofs = _build_images(d)
            out, info = _make_delta(d, from_img, to_img)
            from_bytes = from_img.read_bytes()
            to_bytes = to_img.read_bytes()

            with zipfile.ZipFile(out) as z:
                patch = z.read("patch/system.p")
            # Independent application (backend-agnostic: CLI, bsdiff4 or vendored).
            result = MOD.apply_bspatch(from_bytes, patch)
            self.assertEqual(result, to_bytes,
                             "bspatch(from, patch) must equal the to-image exactly")
            # Also prove the vendored pure-python applier alone reconstructs it,
            # so the guarantee holds even with no bsdiff CLI or bsdiff4 present.
            self.assertEqual(MOD.vendored_bspatch40(from_bytes, patch), to_bytes)

            # Sanity: the reported shas match the real files.
            self.assertEqual(info["from_sha"], _sha256(from_bytes))
            self.assertEqual(info["to_sha"], _sha256(to_bytes))

    def test_vendored_bsdiff_is_bsdiff40_and_roundtrips(self):
        old = bytes((i * 48271) & 0xFF for i in range(100000))
        new = bytearray(old)
        new[50000:50050] = b"X" * 50
        new = bytes(new)
        patch = MOD.vendored_bsdiff40(old, new)
        self.assertEqual(patch[:8], b"BSDIFF40")
        self.assertEqual(MOD.vendored_bspatch40(old, patch), new)


@unittest.skipUnless(CAN_BUILD_DELTA, "jarsigner/keystore tool unavailable")
class TestZipStructure(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        d = pathlib.Path(self._td.name)
        self.partition = "/dev/block/bootdevice/by-name/system"
        self.keystore = _make_keystore(d)
        self.from_img, self.to_img, self.is_erofs = _build_images(d)
        self.out, self.info = _make_delta(d, self.from_img, self.to_img, self.partition,
                                          keystore=self.keystore)
        self.from_sha = _sha256(self.from_img.read_bytes())
        self.to_sha = _sha256(self.to_img.read_bytes())
        self.from_bytes = self.from_img.stat().st_size
        self.to_bytes = self.to_img.stat().st_size

    def tearDown(self):
        self._td.cleanup()

    def test_contains_update_binary_patch_and_bspatch(self):
        with zipfile.ZipFile(self.out) as z:
            names = set(z.namelist())
        self.assertIn("META-INF/com/google/android/update-binary", names)
        self.assertIn("META-INF/com/google/android/updater-script", names)
        self.assertIn("patch/system.p", names)
        # The self-contained installer carries its own static bspatch.
        self.assertIn("bin/bspatch", names)

    def test_bspatch_binary_is_present_and_executable(self):
        with zipfile.ZipFile(self.out) as z:
            self.assertIn("bin/bspatch", z.namelist())
            self.assertGreater(len(z.read("bin/bspatch")), 0, "bin/bspatch is empty")
            mode = (z.getinfo("bin/bspatch").external_attr >> 16) & 0o777
            self.assertTrue(mode & 0o111, f"bin/bspatch is not executable (mode {mode:o})")

    def test_update_binary_is_a_self_contained_bspatch_installer(self):
        with zipfile.ZipFile(self.out) as z:
            ub = z.read("META-INF/com/google/android/update-binary").decode()
        self.assertTrue(ub.startswith("#!/sbin/sh"))
        self.assertIn("by-name/system", ub)
        self.assertIn("boot_tested=false", ub)
        # Self-contained: it runs the bundled bspatch, never Edify apply_patch.
        self.assertIn("bin/bspatch", ub)
        self.assertIn('"$BSPATCH" "$OLD" "$NEW" "$PATCH"', ub)
        # No Edify apply_patch / apply_patch_check CALLS (the comments may name the
        # mechanism to explain it is deliberately not used).
        self.assertNotIn("apply_patch(", ub)
        self.assertNotIn("apply_patch_check", ub)
        # Both sha256 checks: current system == FROM, and patched image == TO, each
        # compared against the real digests; plus a post-write re-verify.
        self.assertIn("sha256", ub)
        self.assertIn('[ "$GOT" = "$FROM_SHA256" ]', ub)
        self.assertIn('[ "$GOT" = "$TO_SHA256" ]', ub)
        self.assertIn(f"FROM_SHA256={self.from_sha}", ub)
        self.assertIn(f"TO_SHA256={self.to_sha}", ub)
        self.assertIn(f"FROM_BYTES={self.from_bytes}", ub)
        self.assertIn(f"TO_BYTES={self.to_bytes}", ub)
        self.assertIn('head -c "$TO_BYTES" "$SYS"', ub)  # post-write re-verify

    def test_updater_script_is_vestigial_and_names_no_apply_patch(self):
        with zipfile.ZipFile(self.out) as z:
            us = z.read("META-INF/com/google/android/updater-script").decode()
        self.assertIn("Incremental patch", us)
        self.assertIn("bspatch", us)
        # The new installer does not use Edify apply_patch at all.
        self.assertNotIn("apply_patch", us)

    def test_info_json_fields(self):
        with zipfile.ZipFile(self.out) as z:
            info = json.loads(z.read("incremental-info.json"))
        self.assertEqual(info["from_sha256"], self.from_sha)
        self.assertEqual(info["to_sha256"], self.to_sha)
        self.assertEqual(info["partition"], self.partition)
        self.assertFalse(info["boot_tested"])
        self.assertEqual(info["patch_format"], "BSDIFF40")
        # The delta is JAR-signed with the AOSP test key (same as the full zip),
        # not the old HARMSIG1 trailer.
        self.assertIn("jarsigner", info["signed_with"].lower())

    def test_delta_is_jar_signed_clean_zip_no_trailing_bytes(self):
        """The central fix: the signed delta is a CLEAN archive (v1 jar signature inside
        META-INF, no bytes after the end-of-central-directory), unlike the old HARMSIG1
        trailer the recovery rejected as 'updater script corrupt'."""
        # (a) assert_clean_zip (the generator's own guard) accepts it.
        MOD.assert_clean_zip(str(self.out))  # raises SystemExit on any trailing bytes

        # (b) the file ends EXACTLY at the end-of-central-directory record: no trailing
        #     bytes at all, and specifically no HARMSIG1 trailer.
        raw = self.out.read_bytes()
        eocd = raw.rfind(b"PK\x05\x06")
        self.assertGreaterEqual(eocd, 0, "no end-of-central-directory record")
        comment_len = int.from_bytes(raw[eocd + 20:eocd + 22], "little")
        self.assertEqual(eocd + 22 + comment_len, len(raw),
                         "there are trailing bytes after the zip's EOCD")
        self.assertNotIn(b"HARMSIG1", raw[-512:],
                         "delta must NOT carry the HARMSIG1 trailer any more")

        # (c) the v1 JAR signature files are inside META-INF, plus the update-binary.
        #     jarsigner derives the block/SF name from the alias, upper-cased (e.g.
        #     alias "testkey" -> META-INF/TESTKEY.RSA), so match case-insensitively.
        with zipfile.ZipFile(self.out) as z:
            names = z.namelist()
        upper = [n.upper() for n in names]
        self.assertIn(f"META-INF/{ALIAS.upper()}.RSA", upper, "missing v1 jar signature block")
        self.assertIn(f"META-INF/{ALIAS.upper()}.SF", upper, "missing v1 jar signature file")
        self.assertIn("META-INF/MANIFEST.MF", upper)
        self.assertIn("META-INF/com/google/android/update-binary", names)

    @unittest.skipUnless(HAVE_JARSIGNER, "jarsigner unavailable")
    def test_jarsigner_verify_succeeds(self):
        """`jarsigner -verify` accepts the signed delta — the real tool agrees the v1
        signature is valid over every entry."""
        res = subprocess.run(
            ["jarsigner", "-verify", "-keystore", str(self.keystore),
             "-storetype", "PKCS12", "-storepass", STOREPASS, str(self.out)],
            capture_output=True, text=True)
        self.assertEqual(res.returncode, 0,
                         f"jarsigner -verify failed:\n{res.stdout}\n{res.stderr}")
        self.assertIn("jar verified", res.stdout)

    def test_signed_zip_is_still_a_readable_zip(self):
        # A clean jar-signed archive: unzip/ZipFile read it with no warnings and every
        # entry's CRC checks out.
        with zipfile.ZipFile(self.out) as z:
            self.assertIsNone(z.testzip())

    def test_delta_is_far_smaller_than_full_image(self):
        zip_size = self.out.stat().st_size
        ratio = zip_size / self.to_bytes
        self.assertLess(ratio, 0.25,
                        f"delta zip {zip_size} should be <25% of to-image "
                        f"{self.to_bytes} (got {ratio:.1%})")


class TestHonesty(unittest.TestCase):
    def test_script_declares_boot_tested_false(self):
        body = SCRIPT.read_text()
        self.assertIn("boot_tested=false", body)
        # It must say it was never flashed/booted on hardware, not claim testing.
        self.assertIn("never flashed or booted on a phone", body)

    def test_delta_jar_signed_with_aosp_test_key_no_new_key(self):
        # The delta is JAR-signed (v1) with the SAME AOSP test key as the full zip,
        # via jarsigner — NOT a freshly minted key, and NOT the old HARMSIG1 trailer
        # that the owner's recovery rejected as "updater script corrupt".
        body = SCRIPT.read_text()
        self.assertIn("jar_sign", body)
        self.assertIn("jarsigner", body)
        self.assertIn("assert_clean_zip", body)
        self.assertIn("AOSP test key", body)
        # The script receives the keystore (it does not generate its own key).
        self.assertIn("--keystore", body)


if __name__ == "__main__":
    unittest.main()
