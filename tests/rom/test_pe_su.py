"""The su (phh-su / root) variant wired into the JKM-LX2 personal Pixel Experience builds.

Structural checks (no root/network): the pe13 and pe-pure workflows gained a `su` input that
injects phh-su via scripts/gsi/add-phh-su.py after the pure image is verified, as a separate
release family. The heavy image build itself runs only in CI (it needs the upstream PE base).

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

    def test_su_step_runs_add_phh_su_apply_and_verify(self):
        for name, path in self.cases.items():
            src = read(path)
            self.assertIn("add-phh-su.py apply --image", src, f"{name}: no su apply")
            self.assertIn("add-phh-su.py verify --image", src, f"{name}: no su verify")
            # The su step is gated on the input, so plain builds never add su.
            self.assertIn("if: ${{ inputs.su }}", src, f"{name}: su step not gated")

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

    def test_su_injects_after_pure_verify_not_before(self):
        # verify-system-image (pure check) must appear before the phh-su step: su is added on top
        # of a verified pure image, never hidden from the integrity check.
        for name, path in self.cases.items():
            src = read(path)
            v = src.index("verify-system-image.py")
            s = src.index("Add phh su (root)")
            self.assertLess(v, s, f"{name}: phh-su added before the pure image is verified")

    def test_image_size_unchanged_by_su(self):
        # The ext4 image keeps its partition size; the su step asserts it.
        for name, path in self.cases.items():
            src = read(path)
            self.assertIn('test "$(stat -c %s "$WORK/out/system.img")" = "$PARTITION_BYTES"', src,
                          f"{name}: su step does not re-assert PARTITION_BYTES")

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
