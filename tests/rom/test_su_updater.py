"""The Harmony/EarthOS Updater preinstalled into the phh-su builds (pe12.1-su, pe13-su).

Pure structural tests (no root, no erofs-utils, no network):
  * scripts/gsi/updater-app/make-add-manifest.py writes a valid add-phh-su.py style manifest for a
    fetched Updater APK, computing its SHA-256 at build time (the APK is one-off signed) and placing
    it at /system/app/ExperienceUpdater with the standard system_file label;
  * make-erofs-system.py's load_all_additions merges several --add-manifest (phh-su + the updater),
    and refuses a path added by more than one manifest;
  * the pe12.1-su / pe13-su workflows fetch the APK and pass a second --add-manifest (also checked
    in test_pe_su.py / test_pe_pure.py).

Run: python3 -m unittest discover -s tests/rom -p 'test_su_updater.py'
"""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
GSI = os.path.join(REPO, "scripts", "gsi")
EROFS = os.path.join(GSI, "make-erofs-system.py")
HELPER = os.path.join(GSI, "updater-app", "make-add-manifest.py")
PHH_MANIFEST = os.path.join(GSI, "phh-su", "manifest.json")
BOOTANIM_MAN = os.path.join(GSI, "earthos-extras", "make-bootanim-manifest.py")

_spec = importlib.util.spec_from_file_location("make_erofs_system", EROFS)
_mk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mk)


def make_updater_manifest(out_dir, body=b"UPDATERAPKBYTES"):
    apk = os.path.join(out_dir, "ExperienceUpdater.apk")
    with open(apk, "wb") as f:
        f.write(body)
    r = subprocess.run([sys.executable, "-I", HELPER, "--apk", apk, "--out-dir", out_dir],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return os.path.join(out_dir, "updater-add.json"), apk, body


class UpdaterHelper(unittest.TestCase):
    def test_manifest_shape_and_computed_hash(self):
        with tempfile.TemporaryDirectory() as d:
            man_path, apk, body = make_updater_manifest(d)
            man = json.load(open(man_path))
            self.assertEqual(man["app"]["applicationId"], "com.experience.updater")
            self.assertEqual(len(man["dirs"]), 1)
            self.assertEqual(len(man["files"]), 1)
            f = man["files"][0]
            self.assertEqual(f["path"], "/system/app/ExperienceUpdater/ExperienceUpdater.apk")
            self.assertEqual(f["selinux"], "u:object_r:system_file:s0")
            self.assertEqual(f["mode"], "0644")
            # The hash is computed from the fetched APK, not pinned.
            self.assertEqual(f["sha256"], hashlib.sha256(body).hexdigest())
            self.assertEqual(f["size"], len(body))
            # The payload copy is in place, relative to the manifest's own directory.
            self.assertTrue(os.path.isfile(os.path.join(d, f["payload"])))
            self.assertEqual(man["dirs"][0]["selinux"], "u:object_r:system_file:s0")

    def test_empty_apk_refused(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "e.apk"), "wb").close()
            r = subprocess.run([sys.executable, "-I", HELPER, "--apk", os.path.join(d, "e.apk"),
                                "--out-dir", d], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("empty", r.stderr)


class MultiAddManifest(unittest.TestCase):
    def test_updater_manifest_loads_on_its_own(self):
        with tempfile.TemporaryDirectory() as d:
            man_path, _, body = make_updater_manifest(d)
            triples, merged = _mk.load_all_additions([man_path], [])
            rels = {a["rel"] for a in merged}
            self.assertIn("system/app/ExperienceUpdater", rels)
            self.assertIn("system/app/ExperienceUpdater/ExperienceUpdater.apk", rels)
            apk = next(a for a in merged if a["rel"].endswith(".apk"))
            self.assertEqual(apk["sha256"], hashlib.sha256(body).hexdigest())
            self.assertEqual(apk["selinux"], "u:object_r:system_file:s0")

    def test_phh_su_and_updater_merge(self):
        # Both the pinned phh-su manifest and the on-the-fly updater manifest, together.
        with tempfile.TemporaryDirectory() as d:
            man_path, _, _ = make_updater_manifest(d)
            _, merged = _mk.load_all_additions([PHH_MANIFEST, man_path], [])
            rels = {a["rel"] for a in merged}
            self.assertIn("system/xbin/su", rels)                                   # phh-su
            self.assertIn("system/app/ExperienceUpdater/ExperienceUpdater.apk", rels)  # updater
            # phh-su: 2 dirs + 4 files; updater: 1 dir + 1 file.
            self.assertEqual(len(merged), 8)

    def test_duplicate_path_across_manifests_refused(self):
        # Two manifests that add the same path must be refused (no silent overwrite).
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            m1, _, _ = make_updater_manifest(d1)
            m2, _, _ = make_updater_manifest(d2)
            with self.assertRaises(SystemExit) as cm:
                _mk.load_all_additions([m1, m2], [])
            self.assertIn("more than one manifest adds", str(cm.exception))


def make_bootanim_manifest(out_dir, body=b"PK\x03\x04bootanim-bytes"):
    z = os.path.join(out_dir, "bootanimation.zip")
    open(z, "wb").write(body)
    r = subprocess.run([sys.executable, "-I", BOOTANIM_MAN, "--zip", z, "--out-dir", out_dir],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return os.path.join(out_dir, "bootanim-add.json")


def touch(root, rel, content=b"base-bytes"):
    p = os.path.join(root, rel.lstrip("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(content)


class ReplaceExistingBasePath(unittest.TestCase):
    """The boot animation REPLACES the base GSI's /system/product/media/bootanimation.zip. make-
    erofs-system.py allows a path to be both added and --exclude'd (a replacement): the addition's
    content wins over the base's at that path. These exercise that gate without erofs tools."""

    REL = "system/product/media/bootanimation.zip"

    def _base_and_add(self, stack, base_has_bootanim=True):
        src = tempfile.mkdtemp()
        stack.append(src)
        touch(src, "/system/build.prop", b"ro.system.build.date.utc=1000\n")
        # The base always carries the /system/product/media directory (GSIs keep media there);
        # only whether it holds the bootanimation file varies.
        os.makedirs(os.path.join(src, "system", "product", "media"), exist_ok=True)
        if base_has_bootanim:
            touch(src, "/" + self.REL, b"the-base-animation")
        man_dir = tempfile.mkdtemp()
        stack.append(man_dir)
        add_path = make_bootanim_manifest(man_dir)
        triples, _ = _mk.load_all_additions([add_path], [])
        man, adds, payload = triples[0]
        return src, man, adds, payload

    def setUp(self):
        self._dirs = []

    def tearDown(self):
        for d in self._dirs:
            __import__("shutil").rmtree(d, ignore_errors=True)

    def test_bootanim_manifest_has_no_refuse_if_present(self):
        # It is a replacement, so the base is EXPECTED to already have the path.
        src, man, _, _ = self._base_and_add(self._dirs)
        self.assertNotIn("refuse_if_present", man)

    def test_base_already_having_the_path_is_refused_without_replace(self):
        src, man, adds, payload = self._base_and_add(self._dirs)
        with self.assertRaises(SystemExit) as cm:
            _mk.check_base_for_additions(src, man, adds, payload)
        self.assertIn("the base already has", str(cm.exception))

    def test_replace_allows_the_path_the_base_already_has(self):
        src, man, adds, payload = self._base_and_add(self._dirs)
        # Declaring the path replaced (it is also --exclude'd) makes the overlap allowed.
        _mk.check_base_for_additions(src, man, adds, payload, replaced={self.REL})

    def test_replace_of_a_path_absent_from_base_also_fine(self):
        # If the base happens NOT to have it, the addition is still valid with or without replace.
        src, man, adds, payload = self._base_and_add(self._dirs, base_has_bootanim=False)
        _mk.check_base_for_additions(src, man, adds, payload)
        _mk.check_base_for_additions(src, man, adds, payload, replaced={self.REL})


if __name__ == "__main__":
    unittest.main()
