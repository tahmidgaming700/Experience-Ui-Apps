"""The EarthOS boot animation generator and its su-build add-manifest.

  * make-earthos-bootanimation.py writes a valid Android bootanimation.zip (desc.txt first and
    STORED, three parts, a valid desc line).
  * make-bootanim-manifest.py writes an add-phh-su.py style manifest placing it at
    /system/product/media/bootanimation.zip (0644, system_file label, pinned sha256), refusing a
    base that already has one there.
  * both pe12.1-su and pe13-su workflows generate and inject it in the su path.
"""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
GEN = os.path.join(REPO, "scripts", "gsi", "make-earthos-bootanimation.py")
MAN = os.path.join(REPO, "scripts", "gsi", "earthos-extras", "make-bootanim-manifest.py")
HAS_PIL = importlib.util.find_spec("PIL") is not None


class BootAnim(unittest.TestCase):
    @unittest.skipUnless(HAS_PIL, "Pillow not installed")
    def test_generates_valid_bootanimation(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "bootanimation.zip")
            subprocess.run([sys.executable, GEN, "--out", out, "--size", "64"], check=True,
                           cwd=REPO, stdout=subprocess.DEVNULL)
            z = zipfile.ZipFile(out)
            names = z.namelist()
            self.assertEqual(names[0], "desc.txt")  # the player needs desc.txt first
            self.assertTrue(all(i.compress_type == zipfile.ZIP_STORED for i in z.infolist()))
            desc = z.read("desc.txt").decode()
            self.assertRegex(desc, r"^64 64 30\n")
            for part in ("part0", "part1", "part2"):
                self.assertIn(part, desc)  # the part is named in desc.txt
                self.assertTrue(any(n.startswith(part + "/") and n.endswith(".png") for n in names))

    def test_manifest_shape(self):
        if not HAS_PIL:
            # The manifest script doesn't need Pillow; hand it any file as the "zip".
            with tempfile.TemporaryDirectory() as d:
                z = os.path.join(d, "bootanimation.zip")
                open(z, "wb").write(b"PK\x03\x04dummy-bootanim-bytes")
                self._check_manifest(z, d)
            return
        with tempfile.TemporaryDirectory() as d:
            z = os.path.join(d, "bootanimation.zip")
            subprocess.run([sys.executable, GEN, "--out", z, "--size", "64"], check=True,
                           cwd=REPO, stdout=subprocess.DEVNULL)
            self._check_manifest(z, d)

    def _check_manifest(self, zip_path, d):
        out = os.path.join(d, "ba")
        subprocess.run([sys.executable, MAN, "--zip", zip_path, "--out-dir", out], check=True,
                       cwd=REPO, stdout=subprocess.DEVNULL)
        man = json.load(open(os.path.join(out, "bootanim-add.json")))
        f = man["files"][0]
        self.assertEqual(f["path"], "/system/product/media/bootanimation.zip")
        self.assertEqual(f["mode"], "0644")
        self.assertEqual(f["selinux"], "u:object_r:system_file:s0")
        self.assertIn("/system/product/media/bootanimation.zip", man["refuse_if_present"])
        payload = os.path.join(out, "payload", "system", "product", "media", "bootanimation.zip")
        self.assertTrue(os.path.isfile(payload))
        self.assertEqual(f["size"], os.path.getsize(payload))
        self.assertEqual(f["sha256"], hashlib.sha256(open(payload, "rb").read()).hexdigest())

    def test_both_su_workflows_inject_bootanimation(self):
        for wf in ("jkm-lx2-personal-pe-pure.yml", "jkm-lx2-personal-pe13.yml"):
            w = open(os.path.join(REPO, ".github", "workflows", wf)).read()
            self.assertIn("make-earthos-bootanimation.py", w, wf)
            self.assertIn("make-bootanim-manifest.py", w, wf)
            self.assertIn('--add-manifest "$WORK/bootanim/bootanim-add.json"', w, wf)


if __name__ == "__main__":
    unittest.main()
