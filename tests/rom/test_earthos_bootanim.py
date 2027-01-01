"""The EarthOS boot animation generator and its su-build add-manifest.

  * make-earthos-bootanimation.py writes a valid Android bootanimation.zip (desc.txt first and
    STORED, three parts, a valid desc line).
  * make-bootanim-manifest.py writes an add-phh-su.py style manifest placing it at
    /system/product/media/bootanimation.zip (0644, system_file label, pinned sha256). The base GSI
    already ships a bootanimation there, so ours REPLACES it: the manifest does NOT set
    refuse_if_present, and the workflow also passes --exclude of that same path (exclude + add =
    replace in make-erofs-system.py).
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
    def _first_frame_size(self, z, names, part):
        from PIL import Image
        import io
        frame = next(n for n in names if n.startswith(part + "/") and n.endswith(".png"))
        return Image.open(io.BytesIO(z.read(frame))).size

    @unittest.skipUnless(HAS_PIL, "Pillow not installed")
    def test_generates_valid_bootanimation_at_device_resolution(self):
        # The Huawei Y9 2019 (JKM-LX2) panel is 1080x2340 (FHD+). The frames MUST be that portrait
        # resolution and desc.txt's first line MUST match the PNG frame size exactly, or the player
        # rejects the animation and the stock dots / a white screen show instead.
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "bootanimation.zip")
            subprocess.run([sys.executable, GEN, "--out", out], check=True,
                           cwd=REPO, stdout=subprocess.DEVNULL)
            z = zipfile.ZipFile(out)
            names = z.namelist()
            self.assertEqual(names[0], "desc.txt")  # the player needs desc.txt first
            self.assertTrue(all(i.compress_type == zipfile.ZIP_STORED for i in z.infolist()))
            desc = z.read("desc.txt").decode()
            header = desc.splitlines()[0].split()
            w, h, fps = int(header[0]), int(header[1]), int(header[2])
            # The default is the device's real portrait resolution.
            self.assertEqual((w, h), (1080, 2340))
            for part in ("part0", "part1", "part2"):
                self.assertIn(part, desc)  # the part is named in desc.txt
                self.assertTrue(any(n.startswith(part + "/") and n.endswith(".png") for n in names))
                # The header geometry matches every frame's real PNG size (the load-bearing invariant).
                self.assertEqual(self._first_frame_size(z, names, part), (w, h))

    @unittest.skipUnless(HAS_PIL, "Pillow not installed")
    def test_desc_header_matches_frame_size_at_any_resolution(self):
        # Same invariant at an explicit (small, fast) --width/--height: the header always equals the
        # rendered frame size, never a square fallback.
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "bootanimation.zip")
            subprocess.run([sys.executable, GEN, "--out", out, "--width", "120", "--height", "260"],
                           check=True, cwd=REPO, stdout=subprocess.DEVNULL)
            z = zipfile.ZipFile(out)
            names = z.namelist()
            self.assertRegex(z.read("desc.txt").decode(), r"^120 260 \d+\n")
            for part in ("part0", "part1", "part2"):
                self.assertEqual(self._first_frame_size(z, names, part), (120, 260))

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
            subprocess.run([sys.executable, GEN, "--out", z, "--width", "96", "--height", "208"],
                           check=True, cwd=REPO, stdout=subprocess.DEVNULL)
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
        # The path REPLACES the base's bootanimation (the workflow --exclude's it too), so the
        # manifest must NOT refuse a base that already has it.
        self.assertNotIn("refuse_if_present", man)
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

    def test_both_su_workflows_exclude_base_bootanimation(self):
        # The base GSI ships its own /system/product/media/bootanimation.zip, so ours is a
        # replacement: the workflow adds --exclude of that path (gated on SU) to the excl array,
        # which make-erofs-system.py's build and compare both receive (build directly via
        # "${excl[@]}", compare via the EXCLUDES env it exports). exclude + add = replace.
        for wf in ("jkm-lx2-personal-pe-pure.yml", "jkm-lx2-personal-pe13.yml"):
            w = open(os.path.join(REPO, ".github", "workflows", wf)).read()
            self.assertIn("excl+=(--exclude /system/product/media/bootanimation.zip)", w, wf)


if __name__ == "__main__":
    unittest.main()
