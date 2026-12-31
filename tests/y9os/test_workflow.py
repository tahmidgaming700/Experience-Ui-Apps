"""Static checks of .github/workflows/altura-os-y9.yml: triggers, permissions, job graph, artifact
names (design 4.9), the publish guard, and that a push never publishes.

Needs PyYAML (python3-yaml); the workflow's checks job installs it.

    python3 -m unittest discover -s tests/y9os -p 'test_workflow.py' -v
"""
import os
import re
import sys
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
WORKFLOW = os.path.join(REPO, ".github", "workflows", "altura-os-y9.yml")
PUBLISH_SCRIPT = os.path.join(REPO, "scripts", "ci", "publish-assets-addonly.sh")
sys.dont_write_bytecode = True

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

with open(os.path.join(REPO, "mobile", "y9-os", "VERSION")) as _f:
    VERSION = _f.read().strip()

NEEDS = {
    "checks": set(),
    "initramfs-build": {"checks"},
    "initramfs-test": {"initramfs-build"},
    "kernel": {"initramfs-build"},
    "qemu49": {"initramfs-build"},
    "rootfs": {"checks"},
    # boottest reads initramfs-test.json for qemu-results.json (initramfs_scenarios)
    "boottest": {"rootfs", "initramfs-build", "initramfs-test", "qemu49"},
    "zips": {"kernel", "rootfs"},
    "dfe": {"checks"},
    # Plasma Mobile edition: the same real mmdebstrap build as rootfs, ALTURA_EDITION=plasma
    "rootfs-plasma": {"checks"},
    "zips-plasma": {"kernel", "rootfs-plasma"},
    "publish": {"checks", "initramfs-build", "initramfs-test", "kernel", "qemu49", "rootfs",
                "boottest", "zips", "dfe", "rootfs-plasma", "zips-plasma"},
}
ARM_JOBS = {"rootfs", "boottest", "rootfs-plasma"}
ARTIFACTS = {  # design 4.9 (producer job -> artifact name), plus the disable-encryption check report
    "initramfs-build": "y9os-initramfs",
    "initramfs-test": "y9os-initramfs-test",
    "kernel": "y9os-kernel",
    "qemu49": "y9os-qemu49",
    "rootfs": "y9os-rootfs",
    "boottest": "y9os-boottest",
    "zips": "y9os-zips",
    "dfe": "y9os-dfe",
    "rootfs-plasma": "y9os-rootfs-plasma",
    "zips-plasma": "y9os-zips-plasma",
}
TITLE = "Altura OS Mobile for Huawei Y9 2019 $VERSION (experimental, not tested on a phone)"


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


@unittest.skipIf(yaml is None, "PyYAML not installed")
class Workflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = read(WORKFLOW)
        cls.wf = yaml.safe_load(cls.text)
        # YAML 1.1 reads the key "on" as True
        cls.on = cls.wf.get("on", cls.wf.get(True))
        cls.jobs = cls.wf["jobs"]

    def steps(self, job):
        return self.jobs[job].get("steps", [])

    def runs(self, job):
        return "\n".join(s.get("run", "") for s in self.steps(job))

    def uses(self, job):
        return [s for s in self.steps(job) if "uses" in s]

    # triggers -------------------------------------------------------------------------------
    def test_push_only_this_file(self):
        self.assertEqual(self.on["push"], {"paths": [".github/workflows/altura-os-y9.yml"]})
        self.assertEqual(set(self.on), {"push", "workflow_dispatch"})

    def test_dispatch_inputs(self):
        inputs = self.on["workflow_dispatch"]["inputs"]
        self.assertEqual(set(inputs), {"publish", "tag"})
        self.assertEqual(inputs["publish"]["type"], "boolean")
        self.assertIs(inputs["publish"]["default"], False)
        self.assertEqual(inputs["tag"]["type"], "string")
        self.assertEqual(inputs["tag"]["default"], f"altura-os-y9-{VERSION}")

    def test_version_env_matches(self):
        self.assertEqual(self.wf["env"]["Y9OS_VERSION"], VERSION)
        self.assertEqual(self.wf["env"]["Y9OS_NAME"], f"AlturaOS-Mobile-Y9-{VERSION}")

    # permissions ----------------------------------------------------------------------------
    def test_top_level_permissions_read_only(self):
        self.assertEqual(self.wf["permissions"], {"contents": "read"})

    def test_only_publish_can_write(self):
        for name, job in self.jobs.items():
            perms = job.get("permissions")
            if name == "publish":
                self.assertEqual(perms, {"contents": "write"})
            else:
                self.assertIsNone(perms, f"{name} must not set permissions")
        self.assertEqual(self.text.count("contents: write"), 1)
        self.assertNotIn("write-all", self.text)

    def test_concurrency(self):
        self.assertIn("altura-os-y9", self.wf["concurrency"]["group"])
        self.assertIs(self.wf["concurrency"]["cancel-in-progress"], False)

    def test_actions_pinned_by_version(self):
        for use in re.findall(r"uses: (\S+)", self.text):
            self.assertRegex(use, r"^[\w.-]+/[\w./-]+@v\d+(\.\d+)*$", use)

    def test_no_secrets_besides_the_job_token(self):
        self.assertNotRegex(self.text, r"secrets\.(?!GITHUB_TOKEN)")

    # job graph ------------------------------------------------------------------------------
    def test_job_set(self):
        self.assertEqual(set(self.jobs), set(NEEDS))

    def test_needs(self):
        for name, want in NEEDS.items():
            got = self.jobs[name].get("needs", [])
            got = {got} if isinstance(got, str) else set(got)
            self.assertEqual(got, want, name)

    def test_runners(self):
        for name, job in self.jobs.items():
            want = "ubuntu-24.04-arm" if name in ARM_JOBS else "ubuntu-24.04"
            self.assertEqual(job["runs-on"], want, name)
            self.assertIn("timeout-minutes", job, name)
        self.assertEqual(self.jobs["boottest"]["timeout-minutes"], 120)

    def test_checkout_everywhere(self):
        for name in self.jobs:
            self.assertEqual(self.uses(name)[0]["uses"], "actions/checkout@v5", name)

    # what each job runs ---------------------------------------------------------------------
    def test_checks_runs_all_suites(self):
        run = self.runs("checks")
        for suite in ("tests/y9os", "tests/y9kernel", "tests/altura", "tests/y9dfe"):
            self.assertIn(f"unittest discover -s {suite}", run)
        self.assertIn("shellcheck -s sh", run)
        self.assertIn("bash -n", run)
        self.assertIn("sh -n", run)
        self.assertIn("py_compile", run)

    def test_tools_installed(self):
        for pkg in ("lz4", "erofs-utils", "f2fs-tools", "exfatprogs", "qemu-system-arm", "zstd",
                    "mmdebstrap"):
            self.assertRegex(self.text, rf"apt-get install[^\n]*(\\\n[^\n]*)*\b{re.escape(pkg)}\b", pkg)
        self.assertIn("mmdebstrap", self.runs("rootfs"))
        # the embedded cpio is gzip in this tree (RD_GZIP wins); build.sh needs lz4 only if it would use it
        self.assertIn("gzip", self.runs("kernel"))
        self.assertIn("mtools", self.runs("initramfs-test"))   # mmd/mcopy/mdir for the vfat SD image

    def test_kernel_os_profile(self):
        env = self.jobs["kernel"]["env"]
        self.assertEqual(env["Y9_PROFILE"], "os")
        run = self.runs("kernel")
        self.assertIn("INITRAMFS_CPIO=", run)
        self.assertIn("scripts/y9-kernel/build.sh", run)
        self.assertIn("25165824", run)

    def test_job_scripts(self):
        self.assertIn("scripts/y9-os/build-initramfs.sh", self.runs("initramfs-build"))
        self.assertIn("scripts/y9-os/build-test-modules.sh", self.runs("initramfs-build"))
        self.assertIn("scripts/y9-os/qemu-initramfs-test.py", self.runs("initramfs-test"))
        self.assertIn("scripts/y9-os/build-qemu-kernel.sh", self.runs("qemu49"))
        self.assertIn("scripts/y9-os/build-rootfs.sh", self.runs("rootfs"))
        self.assertIn("scripts/y9-os/make-rootfs-image.sh", self.runs("rootfs"))
        self.assertIn("scripts/y9-os/check-rootfs.py", self.runs("rootfs"))
        self.assertIn("scripts/y9-os/boottest.py", self.runs("boottest"))
        self.assertIn("scripts/y9-os/make-zips.py", self.runs("zips"))
        self.assertIn("mobile/y9-os/installer/check-installer.sh", self.runs("zips"))
        self.assertIn("scripts/y9-dfe/check-dfe.sh", self.runs("dfe"))
        self.assertIn("tests/y9dfe", self.runs("dfe"))
        pub = self.runs("publish")
        self.assertIn("scripts/y9-os/fetch-sources.sh", pub)
        self.assertIn("scripts/y9-os/release_assets.py", pub)

    def test_plasma_edition_wiring(self):
        # rootfs-plasma is the same real mmdebstrap build with ALTURA_EDITION=plasma
        rp = self.runs("rootfs-plasma")
        self.assertIn("ALTURA_EDITION=plasma", rp)
        self.assertIn("scripts/y9-os/build-rootfs.sh", rp)
        self.assertIn("scripts/y9-os/make-rootfs-image.sh", rp)
        # zips-plasma packs the real plasma images and runs the (name-agnostic) installer gate
        zp = self.runs("zips-plasma")
        self.assertIn("scripts/y9-os/make-zips.py", zp)
        self.assertIn("--version 1.1-plasma", zp)
        self.assertIn("mobile/y9-os/installer/check-installer.sh", zp)
        # publish attaches the real plasma zips (checksummed) to the same release
        pub = self.runs("publish")
        self.assertIn("y9os-zips-plasma", pub)
        self.assertIn("SHA256SUMS-plasma", pub)
        self.assertIn('gh release upload "$TAG"', pub)

    def test_initramfs_scenarios_all_required(self):
        run = self.runs("initramfs-test")
        # qemu-initramfs-test.py writes S1..S14; S13 holds the S13a and S13b checks
        self.assertIn('["S%d" % i for i in range(1, 15)]', run)
        self.assertIn('("P1", "P2", "P4")', self.runs("qemu49"))
        self.assertIn("results_problems", self.runs("boottest"))

    # artifacts ------------------------------------------------------------------------------
    def test_artifact_names(self):
        uploads = {}
        for name in self.jobs:
            for s in self.uses(name):
                if s["uses"].startswith("actions/upload-artifact@"):
                    uploads.setdefault(name, []).append(s["with"]["name"])
        self.assertEqual({k: v for k, v in uploads.items()},
                         {job: [art] for job, art in ARTIFACTS.items()})
        known = set(ARTIFACTS.values())
        for name in self.jobs:
            for s in self.uses(name):
                if s["uses"].startswith("actions/download-artifact@"):
                    art = s["with"]["name"]
                    self.assertIn(art, known)
                    producer = [j for j, a in ARTIFACTS.items() if a == art][0]
                    self.assertIn(producer, NEEDS[name], f"{name} downloads {art} without needing {producer}")

    def test_big_artifacts_uncompressed(self):
        for job in ("rootfs", "zips"):
            up = [s for s in self.uses(job) if s["uses"].startswith("actions/upload-artifact@")][0]
            self.assertEqual(up["with"]["compression-level"], 0, job)

    def test_test_reports_uploaded_on_failure(self):
        for job in ("initramfs-test", "qemu49", "boottest"):
            up = [s for s in self.uses(job) if s["uses"].startswith("actions/upload-artifact@")][0]
            self.assertEqual(up.get("if"), "${{ always() }}", job)

    def test_publish_downloads_everything(self):
        got = {s["with"]["name"] for s in self.uses("publish")
               if s["uses"].startswith("actions/download-artifact@")}
        self.assertEqual(got, set(ARTIFACTS.values()))

    # publish guard --------------------------------------------------------------------------
    def test_publish_only_on_dispatch(self):
        cond = self.jobs["publish"]["if"]
        self.assertIn("github.event_name == 'workflow_dispatch'", cond)
        self.assertIn("inputs.publish", cond)
        for job in ("initramfs-test", "qemu49", "boottest", "zips", "dfe"):
            self.assertIn(f"needs.{job}.result == 'success'", cond)
        self.assertNotIn("always()", cond)
        self.assertNotIn("failure()", cond)
        # nothing else publishes or writes releases
        for name in self.jobs:
            if name != "publish":
                self.assertNotIn("publish-assets-addonly.sh", self.runs(name))
                code = "\n".join(l for l in self.runs(name).splitlines() if not l.strip().startswith("#"))
                self.assertNotRegex(code, r"gh release (create|upload|edit|delete)")

    def test_publish_guard_in_checks(self):
        step = [s for s in self.steps("checks") if "Publish inputs" in s.get("name", "")][0]
        self.assertEqual(step["if"], "${{ github.event_name == 'workflow_dispatch' && inputs.publish }}")
        run = step["run"]
        self.assertIn('"altura-os-y9-$v"', run)
        self.assertIn("mobile/y9-os/VERSION", run)
        self.assertIn("grep -cx '> BOOT_TEST_RESULT'", run)
        self.assertIn('[[ "$n" == 1 ]]', run)
        self.assertIn("git/matching-refs/tags/$TAG", run)
        self.assertIn('gh release view "$TAG"', run)
        # 1.0 has no disable-encryption zip, so publishing must not depend on a DFE build script
        self.assertNotIn("scripts/y9-dfe/build.sh", run)

    def test_publish_guard_in_publish(self):
        run = self.runs("publish")
        self.assertEqual(run.count("git/matching-refs/tags/$TAG"), 2)  # before assembly and before upload
        self.assertEqual(run.count('gh release view "$TAG"'), 2)
        self.assertIn('"altura-os-y9-$v"', run)
        self.assertIn("grep -cx '> BOOT_TEST_RESULT'", run)
        self.assertIn("refusing to reuse it", run)

    def test_publish_add_only_prerelease(self):
        run = self.runs("publish")
        self.assertIn("bash scripts/ci/publish-assets-addonly.sh", run)
        self.assertIn(TITLE, run)
        script = read(PUBLISH_SCRIPT)
        self.assertIn("--prerelease", script)
        self.assertIn("--latest=false", script)
        self.assertNotIn("--clobber", script)

    def test_never_released_assets_guard(self):
        run = self.runs("publish")
        for name in ("*planb*", "tests-modules.cpio", "Image-4.9-qemu*", "vmlinuz*"):
            self.assertIn(name, run)
        self.assertIn("2047M", run)
        self.assertIn("sha256sum -c SHA256SUMS", run)
        self.assertIn("'> BOOT_TEST_RESULT'", run)
        self.assertIn("Not tested on any phone", run)

    def test_no_dfe_zip(self):
        """1.0 ships no disable-encryption zip (docs/y9-dfe/README.md): the dfe job only checks the
        material, the publish job refuses a DFE zip and requires the check to have passed."""
        dfe = self.runs("dfe")
        self.assertIn("python3 -m unittest discover -s tests/y9dfe", dfe)
        self.assertIn("sh scripts/y9-dfe/check-dfe.sh", dfe)
        self.assertIn("dfe-check.txt", dfe)
        self.assertNotIn("bash scripts/y9-dfe/build.sh", self.text)
        pub = self.runs("publish")
        self.assertIn("grep -qx 'check-dfe: OK'", pub)
        self.assertIn("1.1 releases no disable-encryption zip", pub)
        self.assertNotIn("SHA256SUMS-dfe", self.text)
        self.assertFalse(os.path.exists(os.path.join(REPO, "scripts", "y9-dfe", "build.sh")))

    def test_kernel_size_gate_and_no_resize(self):
        self.assertIn('-le 25165824', self.runs("kernel"))

    def test_no_phone_claim(self):
        low = self.text.lower()
        for bad in ("tested on the phone", "works on the phone", "boots on the phone"):
            self.assertNotIn(bad, low)
        self.assertIn("Nothing here has run on a phone", self.text)


class PublishScriptUnchanged(unittest.TestCase):
    def test_add_only(self):
        s = read(PUBLISH_SCRIPT)
        self.assertIn("refusing to replace it", s)
        self.assertNotRegex(s, r"gh release delete|delete-asset")


if __name__ == "__main__":
    unittest.main()
