"""The Altura Mobile OTA manifest generator, the updater's Altura/reboot/local wiring, and the
su-build UPDATER_TAG bump, all checked without an Android toolchain (Kotlin runs in CI)."""
import importlib.util
import json
import os
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(REPO, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ALT = _load("scripts/altura/make-altura-ota-manifest.py", "make_altura_ota_manifest")


class AlturaManifest(unittest.TestCase):
    def test_both_editions(self):
        m = ALT.make_manifest({
            "phosh": {"version": "2.0", "date": "2026-12-30", "url": "https://x/phosh.zip", "size": 32376, "sha256": "a" * 64},
            "plasma": {"version": "2.0", "date": "2026-12-30", "url": "https://x/plasma.zip", "size": 32377},
        })
        self.assertEqual(m["schema_version"], 1)
        self.assertEqual(m["device"], "jkm-lx2")
        self.assertEqual(m["product"], "Altura OS Mobile")
        self.assertEqual(set(m["editions"]), {"phosh", "plasma"})
        self.assertEqual(m["editions"]["phosh"]["version"], "2.0")
        self.assertEqual(m["editions"]["phosh"]["size"], 32376)
        self.assertEqual(m["editions"]["phosh"]["sha256"], "a" * 64)
        self.assertEqual(m["editions"]["phosh"]["url"], "https://x/phosh.zip")
        # No sha given for plasma -> key omitted (the updater treats it as optional).
        self.assertNotIn("sha256", m["editions"]["plasma"])
        # Serializes to valid JSON the updater's AlturaReleases.parse expects.
        json.loads(json.dumps(m))

    def test_missing_or_blank_edition_dropped(self):
        m = ALT.make_manifest({"phosh": {"version": "2.0"}, "plasma": {"version": ""}})
        self.assertEqual(list(m["editions"]), ["phosh"])
        self.assertEqual(ALT.make_manifest({})["editions"], {})

    def test_hash_of_a_real_file(self, ):
        import tempfile, hashlib
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"altura installer")
            path = f.name
        try:
            size, sha = ALT._hash(path)
            self.assertEqual(size, len(b"altura installer"))
            self.assertEqual(sha, hashlib.sha256(b"altura installer").hexdigest())
            self.assertEqual(ALT._hash("")[0], 0)
            self.assertIsNone(ALT._hash("")[1])
        finally:
            os.unlink(path)


class AlturaManifestV2(unittest.TestCase):
    def _editions(self):
        return {
            "phosh": {
                "version": "1.1", "date": "2027-01-01",
                "installer": {"url": "https://x/AlturaOS-Mobile-Y9-1.1-install.zip", "size": 32376, "sha256": "a" * 64},
                "rootfs": [
                    {"name": "part1", "url": "https://x/AlturaOS-Mobile-Y9-1.1-rootfs-part1.zip", "size": 900000000, "sha256": "b" * 64},
                ],
                "to_altura": {"url": "https://x/AlturaOS-Mobile-Y9-1.1-to-altura.zip", "size": 1000, "sha256": "c" * 64},
                "to_android": {"url": "https://x/AlturaOS-Mobile-Y9-1.1-to-android.zip", "size": 1001, "sha256": "d" * 64},
            },
            "plasma": {
                "version": "1.1", "date": "2027-01-01",
                "installer": {"url": "https://x/AlturaOS-Mobile-Y9-1.1-plasma-install.zip", "size": 32400, "sha256": "e" * 64},
                "rootfs": [
                    {"name": "part1", "url": "https://x/AlturaOS-Mobile-Y9-1.1-plasma-rootfs-part1.zip", "size": 900000001, "sha256": "f" * 64},
                    {"name": "part2", "url": "https://x/AlturaOS-Mobile-Y9-1.1-plasma-rootfs-part2.zip", "size": 800000002, "sha256": "1" * 64},
                ],
                "to_altura": {"url": "https://x/AlturaOS-Mobile-Y9-1.1-to-altura.zip", "size": 1000, "sha256": "c" * 64},
                "to_android": {"url": "https://x/AlturaOS-Mobile-Y9-1.1-to-android.zip", "size": 1001, "sha256": "d" * 64},
            },
        }

    def _kernel(self):
        return {"release": "4.9.148-altura-os", "url": "https://x/AlturaOS-Mobile-Y9-1.1-kernel.img", "size": 12345678, "sha256": "9" * 64}

    def test_schema_version_and_kernel_block(self):
        m = ALT.make_manifest_v2(self._editions(), self._kernel())
        self.assertEqual(m["schema_version"], 2)
        self.assertEqual(m["product"], "Altura OS Mobile")
        self.assertEqual(m["device"], "jkm-lx2")
        k = m["kernel"]
        self.assertEqual(k["release"], "4.9.148-altura-os")
        self.assertTrue(k["url"].endswith("-kernel.img"))
        self.assertGreater(k["size"], 0)
        self.assertEqual(len(k["sha256"]), 64)
        json.loads(json.dumps(m))

    def test_rootfs_lists_and_plasma_two_parts(self):
        m = ALT.make_manifest_v2(self._editions(), self._kernel())
        phosh = m["editions"]["phosh"]
        self.assertEqual([p["name"] for p in phosh["rootfs"]], ["part1"])
        plasma = m["editions"]["plasma"]
        self.assertEqual([p["name"] for p in plasma["rootfs"]], ["part1", "part2"])
        for ed in (phosh, plasma):
            for part in ed["rootfs"]:
                self.assertGreater(part["size"], 0)
                self.assertEqual(len(part["sha256"]), 64)
                self.assertTrue(part["url"].endswith(".zip"))

    def test_installer_switch_zips_and_legacy_fields(self):
        m = ALT.make_manifest_v2(self._editions(), self._kernel())
        phosh = m["editions"]["phosh"]
        self.assertTrue(phosh["installer"]["url"].endswith("-install.zip"))
        self.assertTrue(phosh["to_altura"]["url"].endswith("-to-altura.zip"))
        self.assertTrue(phosh["to_android"]["url"].endswith("-to-android.zip"))
        for art in (phosh["installer"], phosh["to_altura"], phosh["to_android"]):
            self.assertGreater(art["size"], 0)
            self.assertEqual(len(art["sha256"]), 64)
        # Legacy per-edition url/size/sha256 = the installer, so v1 Updaters keep working.
        self.assertEqual(phosh["url"], phosh["installer"]["url"])
        self.assertEqual(phosh["size"], phosh["installer"]["size"])
        self.assertEqual(phosh["sha256"], phosh["installer"]["sha256"])

    def test_missing_edition_dropped_v2(self):
        eds = self._editions()
        eds["plasma"]["version"] = ""
        m = ALT.make_manifest_v2(eds, self._kernel())
        self.assertEqual(list(m["editions"]), ["phosh"])
        self.assertEqual(ALT.make_manifest_v2({}, self._kernel())["editions"], {})


class UpdaterWiring(unittest.TestCase):
    """Grep-level checks of the Kotlin (compiled in CI) and the ROM workflows."""

    def _read(self, rel):
        return open(os.path.join(REPO, rel)).read()

    def test_reboot_to_recovery_uses_root_not_a_permission(self):
        # RecoveryPaths moved into the shared :updater-core library (folded into both the standalone
        # updater and Settings); the standalone app still uses it via that dependency.
        rp = self._read("apps/experience-suite/updater-core/src/main/java/com/experience/updater/logic/RecoveryPaths.kt")
        self.assertIn("rebootRecoveryScript", rp)
        self.assertIn("reboot recovery", rp)
        self.assertIn("sys.powerctl reboot,recovery", rp)
        manifest = self._read("apps/experience-suite/updater/src/main/AndroidManifest.xml")
        for perm in ("REBOOT", "RECOVERY", "WRITE_SECURE_SETTINGS"):
            self.assertNotIn(perm, manifest)

    def test_root_detection_covers_all_paths(self):
        root = self._read("apps/experience-suite/updater/src/main/java/com/experience/updater/system/Root.kt")
        for d in ("/system/bin", "/system/xbin", "/data/local/tmp"):
            self.assertIn(d, root)
        self.assertIn("phh-su", root)

    def test_altura_lane_and_local_update_present(self):
        screen = self._read("apps/experience-suite/updater/src/main/java/com/experience/updater/ui/UpdaterScreen.kt")
        self.assertIn("Local update", screen)
        self.assertIn("Reboot to recovery", screen)
        self.assertIn("AlturaEdition", screen)
        # AlturaReleases moved into the shared :updater-core library.
        altura = self._read("apps/experience-suite/updater-core/src/main/java/com/experience/updater/logic/AlturaReleases.kt")
        self.assertIn("altura-mobile-jkm-lx2.json", altura)
        self.assertIn("Plasma Mobile", altura)

    def test_su_builds_embed_updater(self):
        for wf in ("jkm-lx2-personal-pe-pure.yml", "jkm-lx2-personal-pe13.yml"):
            w = self._read(os.path.join(".github", "workflows", wf))
            self.assertIn("UPDATER_TAG: experience-updater-1.8.3", w)
            self.assertNotIn("experience-updater-1.4", w)


if __name__ == "__main__":
    unittest.main()
