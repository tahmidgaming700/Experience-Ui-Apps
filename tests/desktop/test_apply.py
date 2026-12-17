"""Tests for Experience UI Desktop Kit's gbOS86 tooling (tools/desktop-kit).

  python3 -m unittest discover -s tests/desktop -v

apply.sh runs against tiny mock GPT disk images built here (sparse files, sfdisk, mkfs.fat --offset, mtools):
no gbOS86 or Google file is used, nothing is mounted and nothing needs root. The checkout tests use a temporary git
repository whose stub files hold only the short tokens apply.sh greps for (never gbOS86 code). They need sfdisk,
mkfs.fat, mtools and git on PATH (skipped otherwise).

GBOS86_CHECKOUT=/path/to/gbos-x86 also runs a dry run against a real gbOS86 checkout at the pinned commit.
"""
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
KIT = os.path.join(REPO, "tools", "desktop-kit")
APPLY = os.path.join(KIT, "apply.sh")
TEMPLATE = os.path.join(KIT, "private-build.yml")
README = os.path.join(KIT, "README.md")
STRINGS = os.path.join(REPO, "apps", "experience-suite", "desktopkit", "src", "main", "res", "values", "strings.xml")
PIN = "68f7b82084bf70b62e0d9629dcb76f712c6434ec"
DEST = "::/gbos/apps/ExperienceDesktopKit.apk"
ESP = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"
BASIC = "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7"
LINUX = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"
TOOLS = ("sfdisk", "mkfs.fat", "mlabel", "mdir", "mmd", "mcopy", "mdel")
HAVE_TOOLS = all(shutil.which(t) for t in TOOLS)
MT_ENV = dict(os.environ, MTOOLS_SKIP_CHECK="1")

# Stub files for a fake gbOS86 checkout: only the short tokens apply.sh's contract checks grep for.
STUBS = {
    "tools/make_gbos86_image.sh": "-n GBOS x\n-n GBOSSYS x\ngbos/gbos/super.img\n$G/apps\nNAME.img.sha256\n",
    "usb/hook.sh": "apps_install.sh\n/apps\"/*.apk\n",
    "usb/apps_install.sh": "pm install -r\n",
}


def slurp(path, mode="r"):
    with open(path, mode) as f:
        return f.read()


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sh(*cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, env=MT_ENV, **kw)


GBOS_HOOK_FILES = ("hook.sh", "apps_install.sh")


def make_image(path, parts):
    """parts: list of (gpt_type, fat_label or None for no filesystem, size_mib, with_gbos_files).

    with_gbos_files puts placeholders (a line of text or empty, never gbOS86 content) at ::/gbos/super.img,
    ::/gbos/hook.sh and ::/gbos/apps_install.sh, the files apply.sh requires on a finished image."""
    total = 1 + sum(p[2] for p in parts) + 1
    with open(path, "wb") as f:
        f.truncate(total * 1048576)
    script = "label: gpt\n"
    start = 2048
    starts = []
    for i, (ptype, _label, mib, _sup) in enumerate(parts):
        script += "%ssize=%d, type=%s, name=\"p%d\"\n" % ("start=2048, " if i == 0 else "", mib * 2048, ptype, i + 1)
        starts.append(start)
        start += mib * 2048
    sh("sfdisk", "-q", path, input=script)
    for (ptype, label, mib, with_super), s in zip(parts, starts):
        if label is None:
            continue
        sh("mkfs.fat", "--offset", str(s), "-n", label, path, str(mib * 1024))
        vol = "%s@@%d" % (path, s * 512)
        if with_super:
            sh("mmd", "-i", vol, "::/gbos")
            dummy = path + ".super"
            with open(dummy, "wb") as f:
                f.write(b"not a real super.img\n")
            sh("mcopy", "-i", vol, dummy, "::/gbos/super.img")
            with open(dummy, "wb"):
                pass
            for name in GBOS_HOOK_FILES:
                sh("mcopy", "-i", vol, dummy, "::/gbos/" + name)
            os.unlink(dummy)
    return path


def make_apk(path, payload=b"dex\n"):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("AndroidManifest.xml", b"\x03\x00\x08\x00manifest")
        z.writestr("classes.dex", payload)
    return path


def volume_offsets(img):
    pt = json.loads(sh("sfdisk", "--json", img).stdout)["partitiontable"]
    return [p["start"] * pt.get("sectorsize", 512) for p in pt["partitions"]]


def read_file(img, offset, path, out):
    subprocess.run(["mcopy", "-n", "-i", "%s@@%d" % (img, offset), path, out], check=True, env=MT_ENV,
                   capture_output=True)
    return out


def make_checkout(root, stubs=STUBS):
    os.makedirs(root)
    for rel, text in stubs.items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
    for cmd in (["git", "init", "-q"], ["git", "add", "-A"], ["git", "commit", "-q", "-m", "stub"]):
        subprocess.run(cmd, cwd=root, check=True, env=env, capture_output=True)
    return root


STANDARD = [(ESP, "EFI", 2, False), (BASIC, "GBOS", 8, True)]
LOOPER = [(ESP, "GBOS_EFI", 2, False), (BASIC, "GBOSSYS", 8, True), (LINUX, None, 1, False), (LINUX, None, 2, False)]


@unittest.skipUnless(HAVE_TOOLS, "needs sfdisk, mkfs.fat and mtools")
class Apply(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="desktopkit-")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.dist = os.path.join(self.tmp, "dist")
        os.makedirs(self.dist)
        self.kit = os.path.join(self.tmp, "kit")
        os.makedirs(self.kit)
        self.apk = make_apk(os.path.join(self.kit, "ExperienceDesktopKit-1.0.apk"), os.urandom(3000))

    def image(self, parts=STANDARD, name="gbOS86-20261217.img", with_sum=False):
        img = make_image(os.path.join(self.dist, name), parts)
        if with_sum:
            subprocess.run("sha256sum %s > %s.sha256" % (name, name), shell=True, cwd=self.dist, check=True)
        return img

    def run_apply(self, *args, ok=True):
        r = subprocess.run(["bash", APPLY] + list(args), capture_output=True, text=True)
        out = r.stdout + r.stderr
        if ok:
            self.assertEqual(r.returncode, 0, out)
        else:
            self.assertNotEqual(r.returncode, 0, out)
        return out

    def assert_installed(self, img, index=1):
        back = read_file(img, volume_offsets(img)[index], DEST, os.path.join(self.tmp, "back.apk"))
        self.assertEqual(sha(back), sha(self.apk))

    # -------------------------------------------------------------- success paths
    def test_copies_apk_and_verifies_read_back(self):
        img = self.image()
        out = self.run_apply("--image", img, "--apk", self.apk)
        self.assertIn("gbOS86 volume: p2, FAT label GBOS", out)
        self.assertIn("create ::/gbos/apps", out)
        self.assertIn("Copied and verified: " + DEST + " (" + sha(self.apk) + ")", out)
        self.assert_installed(img)
        for note in ("installs\n    ExperienceDesktopKit.apk as a normal app", "over-the-air update", "--auto",
                     "DEVICE_MODEL", "not tested on a device"):
            self.assertIn(note, out)

    def test_regenerates_image_sha256_in_gbos86_format(self):
        img = self.image(with_sum=True)
        before = slurp(img + ".sha256")
        out = self.run_apply("--image", img, "--apk", self.apk)
        self.assertIn("Regenerated", out)
        self.assertNotIn("did not match", out)
        after = slurp(img + ".sha256")
        self.assertNotEqual(before, after)
        self.assertEqual(after, "%s  %s\n" % (sha(img), os.path.basename(img)))

    def test_gbossys_looper_layout(self):
        img = self.image(LOOPER, name="gbOS86-looper-20261217.img")
        out = self.run_apply("--image", img, "--apk", self.apk)
        self.assertIn("FAT label GBOSSYS", out)
        self.assertIn('FAT label "GBOS_EFI"', out)   # listed, never selected
        self.assert_installed(img)

    def test_existing_apps_dir_and_replacement(self):
        img = self.image()
        vol = "%s@@%d" % (img, volume_offsets(img)[1])
        sh("mmd", "-i", vol, "::/gbos/apps")
        old = make_apk(os.path.join(self.tmp, "old.apk"), b"old build")
        sh("mcopy", "-i", vol, old, DEST)
        out = self.run_apply("--image", img, "--apk", self.apk)
        self.assertNotIn("create ::/gbos/apps", out)
        self.assertIn("another build", out)
        self.assert_installed(img)

    def test_second_run_changes_nothing(self):
        img = self.image(with_sum=True)
        self.run_apply("--image", img, "--apk", self.apk)
        h, s = sha(img), slurp(img + ".sha256")
        out = self.run_apply("--image", img, "--apk", self.apk)
        self.assertIn("Nothing changed", out)
        self.assertEqual((sha(img), slurp(img + ".sha256")), (h, s))

    def test_dry_run_changes_nothing(self):
        img = self.image(with_sum=True)
        h, s = sha(img), slurp(img + ".sha256")
        out = self.run_apply("--image", img, "--apk", self.apk, "--dry-run")
        self.assertIn("dry run: nothing changed", out)
        self.assertIn("regenerate", out)
        self.assertEqual((sha(img), slurp(img + ".sha256")), (h, s))

    def test_checksums(self):
        img = self.image()
        good = sha(self.apk)
        self.run_apply("--image", img, "--apk", self.apk, "--apk-sha256", good.upper(), "--dry-run")
        out = self.run_apply("--image", img, "--apk", self.apk, "--apk-sha256", "0" * 64, ok=False)
        self.assertIn("not the expected", out)
        self.run_apply("--image", img, "--apk", self.apk, "--apk-sha256", "xyz", ok=False)
        with open(os.path.join(self.kit, "SHA256SUMS"), "w") as f:
            f.write("%s  ExperienceDesktopKit-1.0.apk\n" % good)
        self.assertIn("matches", self.run_apply("--image", img, "--apk", self.apk, "--dry-run"))
        with open(os.path.join(self.kit, "SHA256SUMS"), "w") as f:
            f.write("%s  ExperienceDesktopKit-1.0.apk\n" % ("1" * 64))
        h = sha(img)
        self.assertIn("SHA256SUMS says", self.run_apply("--image", img, "--apk", self.apk, ok=False))
        self.assertEqual(sha(img), h)

    # -------------------------------------------------------------- refusals
    def assert_refused(self, img, needle, *extra, apk=None):
        h = sha(img)
        out = self.run_apply("--image", img, "--apk", apk or self.apk, *extra, ok=False)
        self.assertIn(needle, out)
        self.assertEqual(sha(img), h, "a refused run changed the image")
        return out

    def test_refuses_without_gbos_label(self):
        img = self.image([(ESP, "EFI", 2, False), (BASIC, "DATA", 8, True)])
        self.assert_refused(img, "no FAT partition labelled GBOS or GBOSSYS")

    def test_refuses_two_matching_volumes(self):
        img = self.image([(ESP, "EFI", 2, False), (BASIC, "GBOS", 8, True), (BASIC, "GBOSSYS", 8, True)])
        self.assert_refused(img, "2 FAT partitions are labelled")

    def test_refuses_without_super_img(self):
        img = self.image([(ESP, "EFI", 2, False), (BASIC, "GBOS", 8, False)])
        self.assert_refused(img, "no ::/gbos/super.img")

    def test_refuses_without_hook_or_apps_installer(self):
        for name in GBOS_HOOK_FILES:
            img = self.image(name="gbOS86-no-%s.img" % name.replace(".", "-"))
            sh("mdel", "-i", "%s@@%d" % (img, volume_offsets(img)[1]), "::/gbos/" + name)
            out = self.assert_refused(img, "no ::/gbos/%s: this gbOS86 image does not install gbos/apps/*.apk" % name)
            self.assertNotIn("Copied", out)

    def test_refuses_image_not_matching_its_sha256(self):
        img = self.image(with_sum=True)
        with open(img + ".sha256", "w") as f:
            f.write("%s  %s\n" % ("0" * 64, os.path.basename(img)))
        s = slurp(img + ".sha256")
        for extra in (("--dry-run",), ()):
            out = self.assert_refused(img, "does not match", *extra)
            self.assertIn("Rebuild the image", out)
            self.assertNotIn("Plan:", out)
            self.assertEqual(slurp(img + ".sha256"), s, "a refused run rewrote the .sha256")
        # the image itself changed after it was built (its .sha256 is from before)
        img2 = self.image(name="gbOS86-20261218.img", with_sum=True)
        vol = "%s@@%d" % (img2, volume_offsets(img2)[1])
        extra_file = os.path.join(self.tmp, "x.txt")
        with open(extra_file, "w") as f:
            f.write("changed\n")
        sh("mcopy", "-i", vol, extra_file, "::/gbos/x.txt")
        s2 = slurp(img2 + ".sha256")
        self.assert_refused(img2, "does not match")
        self.assertEqual(slurp(img2 + ".sha256"), s2)
        r = subprocess.run(["sha256sum", "-c", os.path.basename(img2) + ".sha256"], cwd=self.dist,
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0, "the changed image must still fail its own .sha256")

    def test_refuses_non_gpt_image(self):
        img = os.path.join(self.dist, "plain.img")
        with open(img, "wb") as f:
            f.truncate(8 * 1048576)
        sh("mkfs.fat", "-n", "GBOS", img)
        self.assert_refused(img, "not a GPT disk image")

    def test_refuses_bad_apk(self):
        img = self.image()
        notzip = os.path.join(self.tmp, "x.apk")
        with open(notzip, "wb") as f:
            f.write(b"\x7fELF not a zip")
        self.assert_refused(img, "not a zip file", apk=notzip)
        nomanifest = os.path.join(self.tmp, "y.apk")
        with zipfile.ZipFile(nomanifest, "w") as z:
            z.writestr("hello.txt", "hi")
        self.assert_refused(img, "no AndroidManifest.xml", apk=nomanifest)

    def test_refuses_missing_inputs_and_bad_options(self):
        img = self.image()
        self.run_apply("--image", os.path.join(self.tmp, "nope.img"), "--apk", self.apk, ok=False)
        self.run_apply("--image", img, "--apk", os.path.join(self.tmp, "nope.apk"), ok=False)
        self.run_apply("--apk", self.apk, ok=False)
        self.run_apply("--image", img, ok=False)
        self.run_apply("--image", img, "--apk", self.apk, "--bogus", ok=False)
        self.assert_refused(img, "only makes sense with --checkout", "--allow-other-commit")

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root can write any file")
    def test_refuses_read_only_image(self):
        img = self.image()
        os.chmod(img, stat.S_IRUSR | stat.S_IRGRP)
        self.assert_refused(img, "not writable by you")

    # -------------------------------------------------------------- gbOS86 checkout contract
    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_checkout_other_commit_refused_unless_allowed(self):
        img = self.image()
        co = make_checkout(os.path.join(self.tmp, "gbos-x86"))
        out = self.assert_refused(img, "not the pinned commit " + PIN, "--checkout", co)
        self.assertNotIn("Copied", out)
        out = self.run_apply("--image", img, "--apk", self.apk, "--checkout", co, "--allow-other-commit")
        self.assertRegex(out, r"WARNING: gbOS86 checkout is at [0-9a-f]{40}, not the pinned " + PIN)
        self.assertIn("contract checks: all passed", out)
        self.assert_installed(img)

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_checkout_contract_token_missing(self):
        img = self.image()
        for rel, token in (("usb/apps_install.sh", "pm install -r"), ("tools/make_gbos86_image.sh", "-n GBOSSYS "),
                           ("usb/hook.sh", "apps_install.sh")):
            stubs = dict(STUBS)
            stubs[rel] = stubs[rel].replace(token, "something else")
            co = make_checkout(os.path.join(self.tmp, "co-" + rel.replace("/", "_")), stubs)
            out = self.assert_refused(img, "no longer matches", "--checkout", co, "--allow-other-commit")
            self.assertIn("CHANGED  " + rel, out)
        stubs = {k: v for k, v in STUBS.items() if k != "usb/apps_install.sh"}
        co = make_checkout(os.path.join(self.tmp, "co-missing"), stubs)
        out = self.assert_refused(img, "no longer matches", "--checkout", co, "--allow-other-commit")
        self.assertIn("MISSING  usb/apps_install.sh", out)

    def test_checkout_not_git(self):
        img = self.image()
        d = os.path.join(self.tmp, "notgit")
        os.makedirs(d)
        self.assert_refused(img, "not a git checkout", "--checkout", d)

    @unittest.skipUnless(os.environ.get("GBOS86_CHECKOUT"), "set GBOS86_CHECKOUT to a gbOS86 checkout at the pin")
    def test_real_checkout_at_pin(self):
        co = os.environ["GBOS86_CHECKOUT"]
        img = self.image()
        out = self.run_apply("--image", img, "--apk", self.apk, "--checkout", co, "--dry-run")
        self.assertIn("at the pinned commit " + PIN, out)
        self.assertIn("contract checks: all passed", out)


def code_lines(text):
    """The lines of a shell script or workflow that are not comments."""
    return [l for l in text.splitlines() if not l.lstrip().startswith("#")]


class Script(unittest.TestCase):
    def setUp(self):
        self.text = slurp(APPLY)

    def test_bash_syntax(self):
        subprocess.run(["bash", "-n", APPLY], check=True)
        self.assertTrue(os.access(APPLY, os.X_OK), "apply.sh should be executable")
        self.assertIn("set -euo pipefail", self.text)

    @unittest.skipUnless(shutil.which("shellcheck"), "shellcheck not installed")
    def test_shellcheck(self):
        r = subprocess.run(["shellcheck", APPLY], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_pin_and_short_contract_tokens(self):
        self.assertIn("PIN=" + PIN + "\n", self.text)
        block = re.search(r"CONTRACT='(.*?)'\n", self.text, re.S).group(1)
        rows = [l.split("|") for l in block.splitlines()]
        self.assertGreaterEqual(len(rows), 6)
        for row in rows:
            self.assertEqual(len(row), 3, row)
            self.assertLessEqual(len(row[1]), 24, "contract tokens stay short grep patterns: %r" % row[1])
        # the stubs above cover exactly the tokens apply.sh checks
        for f, tok, _why in rows:
            self.assertIn(tok, STUBS[f])

    def test_closing_note_uses_the_app_label(self):
        label = re.search(r'<string name="app_name">([^<]+)</string>', slurp(STRINGS)).group(1)
        self.assertEqual(label, "Experience UI Desktop Kit")
        self.assertIn('open "%s"' % label, self.text)
        self.assertNotIn('"Experience Desktop Kit"', self.text)

    def test_no_root_mounts_or_identity_changes(self):
        code = "\n".join(code_lines(self.text))
        for cmd in ("sudo", "mount", "losetup", "kpartx", "resetprop", "setprop", "dd"):
            self.assertNotRegex(code, r"(^|[;&|(]\s*|\n\s*)%s\s" % cmd, cmd)
        self.assertIsNone(re.search(r"\bro\.[a-z_.]+=", code), "apply.sh never writes ro.* properties")
        self.assertNotIn("offset 1048576", code)   # no fixed offsets
        self.assertIn("sfdisk --dump", code)


class Template(unittest.TestCase):
    def setUp(self):
        self.text = slurp(TEMPLATE)
        self.code = "\n".join(code_lines(self.text))

    def test_not_an_active_workflow_here(self):
        self.assertFalse(os.path.exists(os.path.join(REPO, ".github", "workflows", "gbos86-experience.yml")))
        self.assertIn(".github/workflows/gbos86-experience.yml", self.text)
        self.assertRegex(self.code, r"\non:\n  workflow_dispatch:\n")
        self.assertNotRegex(self.code, r"\n  (push|pull_request|schedule|pull_request_target):")

    def test_parses_as_yaml(self):
        try:
            import yaml  # optional; the text checks below do not need it
        except ImportError:
            self.skipTest("PyYAML not installed")
        doc = yaml.safe_load(self.text)
        job = doc["jobs"]["build"]
        self.assertEqual(job["timeout-minutes"], 360)
        self.assertEqual(job["permissions"], {"contents": "write"})
        self.assertEqual(doc["permissions"], {})
        self.assertEqual(doc[True]["workflow_dispatch"]["inputs"]["gbos_commit"]["default"], PIN)
        first = job["steps"][0]
        self.assertEqual(first["env"]["REPO_PRIVATE"], "${{ github.event.repository.private }}")
        self.assertIn('!= "true"', first["run"])
        self.assertIn("exit 1", first["run"])

    def test_header_warnings(self):
        head = self.text[:self.text.index("\nname:")]
        for needle in ("Google's terms", "private", "Nothing here is tested", "Actions minutes",
                       "PRIVATE repository"):
            self.assertIn(needle, head, needle)

    def test_first_step_refuses_public_repos(self):
        steps = self.text[self.text.index("    steps:\n"):]
        first = re.search(r"      - name: (.*)\n((?:        .*\n|\n)*?)      - name:", steps)
        self.assertEqual(first.group(1), "Refuse to run in a public repository")
        self.assertIn("${{ github.event.repository.private }}", first.group(2))
        self.assertIn('if [ "$REPO_PRIVATE" != "true" ]; then', first.group(2))
        self.assertIn("exit 1", first.group(2))
        self.assertNotIn("if: ", first.group(2))   # the step always runs
        # the upload step checks again, through the API
        self.assertIn('gh api "repos/$GITHUB_REPOSITORY" --jq .private', self.text)

    def test_least_privilege_and_no_secrets(self):
        self.assertIn("\npermissions: {}\n", self.text)
        self.assertEqual(self.text.count("contents: write"), 1)
        self.assertIn("    permissions:\n      contents: write\n", self.text)
        self.assertEqual(set(re.findall(r"secrets\.([A-Za-z0-9_]+)", self.text)) - {"GITHUB_TOKEN"}, set())
        for use in re.findall(r"uses:\s*(\S+)", self.code):
            self.assertRegex(use, r"@[0-9a-f]{40}$", "actions must be pinned by full SHA")
        self.assertIn("timeout-minutes: 360", self.text)

    def test_pinned_gbos86_and_build(self):
        self.assertEqual(self.text.count(PIN), 2)   # the input default and GBOS_PIN
        self.assertIn("GBOS_REPO: https://github.com/linuxkid473/gbos-x86\n", self.text)
        self.assertIn('fetch -q --depth 1 origin "$GBOS_COMMIT"', self.text)
        self.assertIn('[ "$head" = "$GBOS_COMMIT" ]', self.text)
        self.assertIn("./build.sh --standard -y\n", self.text)
        for bad in ("--auto", "DEVICE_MODEL", "DEVICE_SERIAL", "dl.google.com", "resetprop", "KEEP_ZIP=1",
                    "actions/cache"):
            self.assertNotIn(bad, self.code, bad)

    def test_kit_download_and_apply(self):
        rel = "https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/experience-desktop-kit-1.0"
        self.assertIn("KIT_RELEASE: " + rel + "\n", self.text)
        self.assertIn("KIT_APK: ExperienceDesktopKit-1.0.apk\n", self.text)
        self.assertIn("sha256sum -c -", self.text)
        self.assertIn('"$KIT_RAW/$KIT_REF/tools/desktop-kit/apply.sh"', self.text)
        # with the default kit_ref, apply.sh is the release asset, checked against the release's SHA256SUMS
        self.assertIn("KIT_APPLY: experience-desktop-kit-apply.sh\n", self.text)
        self.assertIn("KIT_TAG: experience-desktop-kit-1.0\n", self.text)
        self.assertIn('if [ "$KIT_REF" = "$KIT_TAG" ]; then', self.text)
        self.assertIn('fetch_checked "$KIT_APPLY"', self.text)
        self.assertIn('fetch_checked "$KIT_APK"', self.text)
        self.assertRegex(self.text, r'bash tool/apply\.sh --image "\$img" --apk "kit/\$KIT_APK" --checkout gbos-x86')
        self.assertLess(self.text.index("./build.sh --standard -y"), self.text.index("bash tool/apply.sh"))

    def run_check_inputs(self, kit_ref):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML not installed")
        doc = yaml.safe_load(self.text)
        step = [s for s in doc["jobs"]["build"]["steps"] if s["name"] == "Check the inputs"][0]
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, GBOS_COMMIT=PIN, GBOS_PIN=PIN, ALLOW_OTHER_COMMIT="false", KIT_REF=kit_ref,
                       APPLY_SH_SHA256="", RELEASE_TAG="", GITHUB_RUN_NUMBER="7",
                       GITHUB_ENV=os.path.join(d, "env"))
            return subprocess.run(["bash", "-c", step["run"]], env=env, capture_output=True, text=True)

    def test_kit_ref_cannot_leave_the_repository(self):
        for ok in ("experience-desktop-kit-1.0", "main", "feature/x", "0123456789abcdef0123456789abcdef01234567"):
            r = self.run_check_inputs(ok)
            self.assertEqual(r.returncode, 0, ok + r.stdout + r.stderr)
        for bad in ("../../someone/repo/main", "a/../b", "..", "/main", "main/", "a//b", "a b", "$(id)"):
            r = self.run_check_inputs(bad)
            self.assertNotEqual(r.returncode, 0, bad)
            self.assertIn("::error::kit_ref", r.stdout, bad)

    def test_compress_split_release(self):
        self.assertIn("zstd -T0 -19 --long", self.text)
        self.assertIn('-gt 2147483648', self.text)
        self.assertIn("split -b 1900M", self.text)
        self.assertIn("sha256sum -- * > SHA256SUMS", self.text)
        self.assertIn('gh release create "$TAG" -R "$GITHUB_REPOSITORY"', self.text)
        self.assertIn("GH_TOKEN: ${{ github.token }}", self.text)
        self.assertEqual(self.text.count("GH_TOKEN"), 1)
        self.assertGreater(self.text.index("Free disk space"), 0)
        self.assertIn("if [ \"$avail\" -lt 40 ]", self.text)
        for d in ("/usr/share/dotnet", "/usr/local/lib/android", "/opt/ghc", "/opt/hostedtoolcache/CodeQL"):
            self.assertIn(d, self.text)


class Readme(unittest.TestCase):
    def test_covers_the_essentials(self):
        text = slurp(README)
        for needle in ("not tested on a device", "adb install", "apply.sh", "private-build.yml", "Secure Boot",
                       "KernelSU", "DEVICE_MODEL", "DEVICE_SERIAL", "--auto", "Google's terms", "licence", PIN,
                       "uninstall", "Reset"):
            self.assertIn(needle.lower(), text.lower(), needle)
        self.assertNotIn("license", text.lower())   # British spelling

    def test_install_and_uninstall_details(self):
        text = slurp(README)
        # SHA256SUMS lists the APK, experience-desktop-kit-apply.sh and the template: check only what was downloaded
        self.assertIn("sha256sum -c --ignore-missing SHA256SUMS", text)
        self.assertNotRegex(text, r"sha256sum -c SHA256SUMS")
        self.assertIn("experience-desktop-kit-apply.sh", text)
        # device_name is the name under About, not the Bluetooth or hotspot name
        self.assertIn("does not rename\n  the Bluetooth adapter or the hotspot", text)
        self.assertNotIn("Bluetooth, hotspot and so on", text)
        # uninstall covers the looper volume and an internal-disk install
        self.assertIn("`GBOSSYS` on the internal disk", text)
        self.assertIn("::/gbos/apps_install.sh", text)


if __name__ == "__main__":
    unittest.main()
