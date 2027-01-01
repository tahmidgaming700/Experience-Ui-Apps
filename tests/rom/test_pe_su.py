"""The su (phh-su / root) variant wired into the JKM-LX2 personal Pixel Experience builds.

Structural checks (no root/network): the pe13 and pe-pure workflows gained a `su` input that
injects phh-su into the EROFS content at build time, via
`make-erofs-system.py build --add-manifest scripts/gsi/phh-su/manifest.json` (the same mechanism
the PixelOS 14 build uses), as a separate release family. The same `compare` that checks the image
is identical to the base also receives the additions, so su is verified, not hidden from the
integrity check. The heavy image build itself runs only in CI (it needs the upstream PE base).

Run: python3 -m unittest discover -s tests/rom -p 'test_pe_su.py'
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
WF = os.path.join(REPO, ".github", "workflows")

try:
    import yaml
except ImportError:
    yaml = None


def read(p):
    with open(p) as f:
        return f.read()


class PeSuWiring(unittest.TestCase):
    cases = {
        "pe13": os.path.join(WF, "jkm-lx2-personal-pe13.yml"),
        "pe-pure": os.path.join(WF, "jkm-lx2-personal-pe-pure.yml"),
    }

    def test_su_input_present(self):
        for name, path in self.cases.items():
            src = read(path)
            self.assertRegex(src, r"\n\s+su:\n", f"{name}: no su input")
            self.assertIn("Add phh su (root)", src, f"{name}: no phh-su step")

    def test_su_injected_via_add_manifest(self):
        # su is injected into the EROFS content at build time (the same manifest the PixelOS 14
        # build uses), not applied to an ext4 image afterwards. The add is gated on $SU in bash,
        # so plain builds never add su, and the EROFS build receives "${add[@]}".
        for name, path in self.cases.items():
            src = read(path)
            self.assertIn('add=(--add-manifest scripts/gsi/phh-su/manifest.json --add-manifest "$WORK/updater/updater-add.json" --add-manifest "$WORK/bootanim/bootanim-add.json" --system-date-utc-plus "$SYS_PLUS")', src,
                          f"{name}: no phh-su + updater --add-manifest in the EROFS build")
            # The su build stamps ro.system.build.date.utc to the actual build time (base date +
            # (now - base)), so every re-roll of the same GSI is genuinely newer and the Updater offers it.
            self.assertIn("SYS_PLUS=$(( $(date -u +%s) - BASE ))", src, f"{name}: build time not computed for the date bump")
            self.assertIn("sed -n 's/^ro\\.system\\.build\\.date\\.utc=//p'", src, f"{name}: base date not read from the GSI build.prop")
            self.assertIn('if [[ "$SU" == true ]]; then', src, f"{name}: su add not gated on $SU")
            self.assertIn('"${excl[@]}" "${add[@]}" --partition-bytes', src,
                          f"{name}: the EROFS build does not receive the su additions")

    def test_su_preinstalls_the_updater(self):
        # Every phh-su build (pe12.1-su, pe13-su) also preinstalls the Harmony/EarthOS Updater as a
        # /system/app via a second --add-manifest. The APK is one-off signed, so it is fetched from
        # the published release and its SHA-256 is computed at build time (not pinned in the repo).
        for name, path in self.cases.items():
            src = read(path)
            self.assertIn("UPDATER_TAG: experience-updater-", src, f"{name}: no UPDATER_TAG")
            self.assertIn("scripts/gsi/updater-app/make-add-manifest.py", src,
                          f"{name}: updater add-manifest helper not invoked")
            self.assertIn("ExperienceUpdater", src, f"{name}: updater APK not fetched")
            self.assertRegex(src, r"releases/download/\$\{UPDATER_TAG\}",
                             f"{name}: updater APK not downloaded from the release")

    def test_concurrency_group_is_su_aware(self):
        for name, path in self.cases.items():
            self.assertIn("${{ inputs.su && '-su' || '' }}", read(path),
                          f"{name}: concurrency group not su-aware")

    def test_plain_and_su_are_separate_tag_families(self):
        for name, path in self.cases.items():
            src = read(path)
            # Both a plain and an su branch exist in the tag-validation step.
            self.assertIn('if [[ "$SU" == true ]]; then', src, f"{name}: no su tag branch")
            self.assertRegex(src, r"-su\b", f"{name}: no -su tag family")

    def test_su_is_verified_by_the_same_compare_not_hidden(self):
        # su is added on top of the pure base, never hidden from the integrity check: the same
        # make-erofs-system.py compare that checks every kept path is identical to the base also
        # receives the additions ("${add[@]}"), so the su files are verified against their pins.
        for name, path in self.cases.items():
            src = read(path)
            self.assertIn('"${excl[@]}" "${add[@]}" --expect-release', src,
                          f"{name}: compare does not receive the su additions")

    def test_image_fits_partition(self):
        # EROFS is compressed and SMALLER than the partition: the static check verifies the image
        # FITS the stock partition (<=), not that it equals the size (the old ext4 assertion).
        for name, path in self.cases.items():
            src = read(path)
            self.assertIn('test "$(stat -c %s "$WORK/out/system.img")" -le "$PARTITION_BYTES"', src,
                          f"{name}: static check does not verify the EROFS image fits the partition")

    def test_pe13_su_release_doc_exists(self):
        doc = os.path.join(REPO, "docs", "releases", "jkm-lx2-personal-pe13-su.md")
        self.assertTrue(os.path.exists(doc), "pe13 su release doc missing")
        body = read(doc)
        self.assertIn("phh su", body)
        self.assertIn("boot_tested", body.replace("`", ""))
        # Honesty: plain root, no attestation spoofing.
        self.assertRegex(body, r"no .*(Play Integrity|SafetyNet|attestation|integrity spoofing)")

    @unittest.skipIf(yaml is None, "PyYAML not installed")
    def test_workflows_are_valid_yaml(self):
        for name, path in self.cases.items():
            yaml.safe_load(read(path))

    def test_no_bare_negated_check_swallowed_by_set_e(self):
        # A line like `! cmd` under set -e is ignored; our negated checks must use [[ ! ... ]] || ...
        for name, path in self.cases.items():
            for ln in read(path).splitlines():
                s = ln.strip()
                if s.startswith("! "):
                    self.fail(f"{name}: bare negated check swallowed by set -e: {s}")


if __name__ == "__main__":
    unittest.main()
