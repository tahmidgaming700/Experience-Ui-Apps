"""EarthOS security-patch DELTA workflow: .github/workflows/jkm-lx2-earthos-delta.yml.

Structural checks (no root / no network / no image build), in the spirit of test_earthos_rom.py.
The delta workflow rebuilds EarthOS on a NEWER SHA-pinned ponces Pixel Experience 13 slim GSI base
(same four EarthOS app APKs + spark boot animation + phh-su, keeping the NEW base's real lowest
security patch - never a fake bump), then bsdiffs the CURRENT published EarthOS system image up to
the new one with scripts/rom/make-incremental-ota.py (JAR-signed, NOT the HARMSIG1 trailer),
publishes a pre-release, and OFFERS the delta in pixel-experience-jkm-lx2.json with the full zip
kept as the fallback. The heavy build runs only in CI. boot_tested stays false.

IMPORTANT REALITY CHECK (2027-01-02): ponces published NO arm64-ab-slim 13 GSI newer than
v2023.09.14 (already the EarthOS base) at a patch newer than 2023-08-05. So the NEW_PE_* base pins
are intentionally EMPTY and the verify-newer-base gate ABORTS the run rather than fake a patch.
These tests assert that honest-abort design is present and that the patch is never faked.

Run: python3 -m pytest tests/rom/test_earthos_delta.py -q
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
WF = os.path.join(REPO, ".github", "workflows", "jkm-lx2-earthos-delta.yml")
EARTHOS_WF = os.path.join(REPO, ".github", "workflows", "jkm-lx2-earthos.yml")

try:
    import yaml
except ImportError:
    yaml = None


def read(p):
    with open(p) as f:
        return f.read()


SRC = read(WF)

APPS = {
    "settings": ("com.experience.settings", "ExperienceSettings", "app"),
    "setupwizard": ("com.experience.setupwizard", "ExperienceSetupWizard", "priv-app"),
    "intelligence": ("com.experience.intelligence", "ExperienceIntelligence", "app"),
    "faceunlock": ("com.experience.faceunlock", "ExperienceFaceUnlock", "app"),
}


class WorkflowStructure(unittest.TestCase):
    def test_workflow_present(self):
        self.assertTrue(os.path.isfile(WF), "jkm-lx2-earthos-delta.yml missing")

    @unittest.skipIf(yaml is None, "PyYAML not installed")
    def test_workflow_is_valid_yaml(self):
        doc = yaml.safe_load(SRC)
        self.assertIn("jobs", doc)
        self.assertEqual(set(doc["jobs"]), {"verify-newer-base", "apps", "build", "release"})
        # Gate first, then apps -> build -> release.
        self.assertEqual(doc["jobs"]["apps"]["needs"], "verify-newer-base")
        self.assertEqual(doc["jobs"]["build"]["needs"], "apps")
        self.assertEqual(doc["jobs"]["release"]["needs"], "build")

    @unittest.skipIf(yaml is None, "PyYAML not installed")
    def test_gated_to_dispatch_plus_self_push_registration(self):
        doc = yaml.safe_load(SRC)
        on = doc[True] if True in doc else doc["on"]  # YAML parses bare `on:` as True
        # push registration trigger limited to THIS workflow file (like jkm-lx2-earthos.yml).
        self.assertEqual(on["push"]["paths"], [".github/workflows/jkm-lx2-earthos-delta.yml"])
        self.assertIn("workflow_dispatch", on)
        # Every real job is gated to workflow_dispatch.
        for job in ("verify-newer-base", "apps", "build", "release"):
            self.assertIn("github.event_name == 'workflow_dispatch'", doc["jobs"][job]["if"],
                          f"{job} not gated to workflow_dispatch")


class NewerBasePinnedWithShaOrHonestAbort(unittest.TestCase):
    """The defining property: a delta only ships on a base GENUINELY newer than 2023-08-05, pinned
    by SHA; otherwise the run aborts. As of now no such base exists, so the pins are empty and the
    gate aborts - which is exactly what these tests require."""

    def test_base_pinned_by_sha_env(self):
        # The newer base is referenced by a SHA-256 pin (even if currently empty), and the download
        # step verifies size + SHA-256 before use - never an unpinned fetch.
        self.assertIn("NEW_PE_SHA256:", SRC, "newer base has no SHA-256 pin var")
        self.assertIn("NEW_PE_URL:", SRC)
        self.assertIn("NEW_PE_BYTES:", SRC)
        self.assertIn('echo "$NEW_PE_SHA256  $CACHE/$NEW_PE_FILE" | sha256sum -c -', SRC,
                      "newer base download not SHA-256 verified")
        self.assertIn('test "$(stat -c %s "$CACHE/$NEW_PE_FILE")" = "$NEW_PE_BYTES"', SRC,
                      "newer base download not size-verified")

    def test_verify_newer_base_gate_enforces_strictly_newer_patch(self):
        # A dedicated gate job refuses to build unless the new base's patch is a valid date STRICTLY
        # newer than the current base's 2023-08-05.
        self.assertIn('CUR_SECURITY_PATCH: "2023-08-05"', SRC, "current base patch not recorded")
        self.assertIn('[[ ! "$NEW_PE_SECURITY_PATCH" > "$CUR_SECURITY_PATCH" ]]', SRC,
                      "gate does not require the new patch to be strictly newer")
        self.assertRegex(SRC, r"grep -Eq '\^\[0-9\]\{4\}-\[0-9\]\{2\}-\[0-9\]\{2\}\$'",
                         "gate does not validate the patch date format")
        # The new base must differ from the current one (not the same image relabelled).
        self.assertIn('if [ "$NEW_PE_SHA256" = "$CUR_PE_SHA256" ]', SRC,
                      "gate does not reject a base identical to the current one")

    def test_honest_abort_when_no_newer_base(self):
        # With no newer base pinned the gate must abort (exit 1) with an honest message, not proceed.
        self.assertIn('if [ "$miss" = 1 ]; then', SRC)
        self.assertRegex(SRC, r"ABORTS? rather than fake a patch", "gate abort message missing")
        # The workflow documents plainly that, as researched, no newer ponces slim-13 base exists.
        self.assertIn("v2023.09.14", SRC, "workflow does not record the researched base finding")
        self.assertIn("2023-08-05", SRC)
        low = SRC.lower()
        self.assertTrue("no newer" in low or "nothing newer" in low or "no such release exists" in low,
                        "workflow does not plainly state no newer base exists")

    def test_never_fakes_a_patch_bump(self):
        # The patch comes only from the real new base; the image is asserted to carry NEW_PE_SECURITY_PATCH,
        # and no synthetic patch flag is ever passed to the repack.
        self.assertIn('--expect-security-patch "$NEW_PE_SECURITY_PATCH"', SRC,
                      "compare does not assert the NEW base's real patch")
        self.assertNotIn("--system-patch", SRC, "workflow bumps the security patch (it must not)")
        self.assertNotIn("security-patch-utc", SRC, "workflow bumps the security patch (it must not)")
        self.assertRegex(SRC, r"never (a )?fake", "workflow does not state it never fakes a patch")


class DeltaFromCurrentEarthOS(unittest.TestCase):
    def test_delta_from_current_earthos_build(self):
        # The delta starts from the CURRENT published EarthOS build named in the task.
        self.assertIn("FROM_TAG: jkm-lx2-earthos", SRC, "delta FROM tag not the current EarthOS")
        self.assertIn("FROM_ZIP: ExperienceUpdate-jkm-lx2-earthos.zip", SRC, "delta FROM zip wrong")
        self.assertIn("EOS13.202701021014", SRC, "delta does not reference the current EarthOS build number")
        # It fetches that zip and reassembles the previous EROFS system image from its pieces.
        self.assertIn("$FROM_TAG/$FROM_ZIP", SRC, "delta does not fetch the current EarthOS zip")
        self.assertIn("system.prev.img", SRC, "delta does not reassemble the previous system image")
        self.assertIn("cat \"$WORK/prev/ex\"/system.img.[0-9][0-9][0-9]", SRC,
                      "delta does not concatenate the split system image pieces")

    def test_delta_step_runs_make_incremental_ota(self):
        self.assertIn("scripts/rom/make-incremental-ota.py", SRC, "delta not built with make-incremental-ota.py")
        self.assertIn('--from-img "$WORK/prev/system.prev.img" --to-img "$WORK/out/system.img"', SRC,
                      "delta not FROM the current image TO the new one")
        self.assertIn("--bspatch-bin", SRC, "delta does not embed a static bspatch")

    def test_delta_is_jar_signed_not_harmsig1(self):
        # The delta is JAR-signed with the SAME AOSP test key as the full zip (testkey.p12); the old
        # HARMSIG1 trailer (which the recovery rejected) must NOT be used.
        self.assertIn('--keystore "$WORK/keys/testkey.p12" --storepass android --alias testkey', SRC,
                      "delta not jar-signed with the AOSP test key")
        self.assertNotIn("HARMONY_KEY", SRC, "delta uses the Harmony signing path")
        self.assertNotIn("sign-package.sh", SRC, "delta uses the HARMSIG1 signer")

    def test_realistic_delta_size_documented(self):
        # Honesty: a base rebase rewrites most of /system, so the delta is a few hundred MB, not tiny.
        low = SRC.lower()
        self.assertIn("few hundred", low, "realistic (few-hundred-MB) delta size not documented")
        self.assertTrue("not tiny" in low or "not a tiny" in low or "not sub-mb" in low or "not the sub-mb" in low,
                        "workflow does not say the delta is not sub-MB")


class OffersDeltaWithFullFallback(unittest.TestCase):
    def test_full_zip_built_and_offered_as_entry_url(self):
        self.assertIn("make-flashable-zip.py", SRC, "full flashable zip not built")
        self.assertIn("scripts/rom/make-pe-manifest.py", SRC, "manifest writer not invoked")
        self.assertIn("--android-version 13 --sdk 33", SRC, "not offered as the Android-13 build")
        self.assertIn('--version "$MANIFEST_VERSION"', SRC)
        self.assertIn("MANIFEST_VERSION: EarthOS", SRC)

    def test_delta_linked_into_manifest(self):
        self.assertIn("--incremental-json assets/incremental.json", SRC,
                      "delta not linked into the manifest")
        self.assertIn("assets/incremental.json", SRC)
        self.assertIn('b["incremental"]["url"].endswith("-delta.zip")', SRC,
                      "manifest verify does not confirm the delta is offered")
        self.assertIn('b["url"].endswith(".zip") and not b["url"].endswith("-delta.zip")', SRC,
                      "manifest verify does not confirm the full zip is kept as the fallback")

    def test_release_refuses_without_a_delta(self):
        # This workflow exists to ship a delta: the release job refuses a full-only publish.
        self.assertIn("test -f assets/incremental.json && test -f \"assets/$NAME-delta.zip\"", SRC,
                      "release does not require the delta to exist")

    def test_own_tag_family_not_the_from_tag(self):
        self.assertIn(r"^jkm-lx2-earthos([.-][A-Za-z0-9._-]+)?$", SRC, "tag family not guarded")
        self.assertIn('[[ "$TAG" != "$FROM_TAG" ]]', SRC,
                      "delta may publish onto the FROM tag and delete the source zip")
        self.assertIn("group: ota-pixel-experience-jkm-lx2", SRC, "OTA publish not in the shared concurrency group")


class HonestyAndContinuity(unittest.TestCase):
    def test_boot_tested_stays_false(self):
        self.assertNotIn("--boot-tested", SRC, "delta claims a boot test")
        self.assertIn("Not boot-tested", SRC, "honesty note missing")
        self.assertIn("boot_tested:false", SRC, "incremental.json does not record boot_tested false")

    def test_same_four_apps_phh_su_bootanim_as_earthos(self):
        for m, (app_id, soong, _) in APPS.items():
            self.assertIn(f":{m}:assembleRelease", SRC, f"{m}: not built")
            self.assertIn(f"--app-id {app_id}", SRC, f"{m}: add-manifest not invoked")
            self.assertIn(f"{soong}.apk", SRC, f"{m}: signed APK not embedded")
        self.assertRegex(SRC, r"com\.experience\.setupwizard --priv-app", "setup wizard not priv-app")
        self.assertIn("--add-manifest scripts/gsi/phh-su/manifest.json", SRC, "phh-su not added")
        self.assertIn("make-earthos-bootanimation.py", SRC, "spark boot animation not built")
        self.assertIn("--width 1080 --height 2340", SRC, "boot animation not at device resolution")

    def test_ids_stay_com_experience(self):
        for app_id, _, _ in APPS.values():
            self.assertTrue(app_id.startswith("com.experience."), app_id)
            self.assertIn(app_id, SRC)

    def test_build_number_is_eos13(self):
        self.assertIn(r'[[ "$bn" =~ ^EOS13\.[0-9]{12}$ ]]', SRC, "build number not validated as EOS13")

    def test_same_partition_and_profile_as_earthos(self):
        # Same stock partition and earthos13 base profile as the full EarthOS build.
        self.assertIn('PARTITION_BYTES: "2508193792"', SRC, "partition size differs from EarthOS")
        self.assertIn("--profile earthos13", SRC, "not using the earthos13 base profile")


if __name__ == "__main__":
    unittest.main()
