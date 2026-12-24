"""Altura OS repository rules: forbidden words, third-party artwork, identity contract, ISO
naming, release workflow permissions. Standard library only.

    python3 -m unittest discover -s tests/altura -p 'test_rules.py'
"""
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
WORKFLOW = os.path.join(REPO, ".github", "workflows", "altura-os.yml")
with open(os.path.join(REPO, "altura", "VERSION")) as _f:
    VERSION = _f.read().strip()
NOTES = os.path.join(REPO, "docs", "releases", f"altura-os-{VERSION}.md")
SCAN_DIRS = ["altura", "scripts/altura", "docs/altura", "tests/altura"]
TEXT_EXT = {".py", ".sh", ".md", ".txt", ".yml", ".yaml", ".conf", ".cfg", ".desc", ".qss", ".toml",
            ".json", ".service", ".rules", ".desktop", ".c", ".h", ".script", ".plymouth", ".xml",
            ".ini", ".list", ".override", ".css", ".svg", ".lock", ".fragment", ""}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".ico", ".svg", ".tga", ".xpm"}
# image files may only live where Altura OS keeps its own generated artwork
IMAGE_DIRS = ("altura/branding/", "altura/shell/data/wallpapers/")
# PC and software makers whose names must not be in file names of images
VENDORS = ["hp", "hewlett", "acer", "dell", "lenovo", "asus", "msi", "samsung", "huawei", "apple",
           "microsoft", "google", "toshiba", "sony", "fujitsu", "gigabyte", "razer", "xiaomi",
           "honor", "alienware", "thinkpad", "surface", "intel", "amd", "nvidia"]


def repo_files(dirs):
    out = []
    for top in dirs:
        base = os.path.join(REPO, top)
        for d, subdirs, names in os.walk(base):
            subdirs[:] = [s for s in subdirs if s not in ("__pycache__", "build", ".git")]
            for n in names:
                out.append(os.path.relpath(os.path.join(d, n), REPO))
    return sorted(out)


def read_text(rel):
    try:
        with open(os.path.join(REPO, rel), "rb") as f:
            data = f.read()
    except OSError:
        return None
    if b"\0" in data[:8192]:
        return None
    return data.decode("utf-8", "replace")


def rule_files():
    files = [f for f in repo_files(SCAN_DIRS)
             if os.path.splitext(f)[1].lower() in TEXT_EXT]
    for extra in (WORKFLOW, NOTES):
        if os.path.exists(extra):
            files.append(os.path.relpath(extra, REPO))
    return files


class ForbiddenWords(unittest.TestCase):
    def test_no_forbidden_os_name(self):
        # the pattern is assembled so that this file does not contain the word itself
        pat = re.compile("m" + "ac" + r"[\s_-]*" + "o" + "s", re.IGNORECASE)
        bad = []
        for rel in rule_files():
            text = read_text(rel)
            if text is None:
                continue
            for i, line in enumerate(text.splitlines(), 1):
                for m in pat.finditer(line):
                    # allow it only inside longer identifiers (letters or digits on either side)
                    s, e = m.span()
                    before = line[s - 1] if s > 0 else " "
                    after = line[e] if e < len(line) else " "
                    if not (before.isalnum() or after.isalnum()):
                        bad.append(f"{rel}:{i}")
        self.assertEqual(bad, [], "forbidden OS name found")

    def test_no_ai_model_or_vendor_names(self):
        # assembled from pieces so that this file does not match itself
        words = ["cla" + "ude", "anthr" + "opic", "chat" + "gpt", "open" + "ai", "gp" + "t-[0-9]"]
        pat = re.compile(r"\b(" + "|".join(words) + r")\b", re.IGNORECASE)
        bad = []
        for rel in rule_files():
            text = read_text(rel)
            if text and pat.search(text):
                bad.append(rel)
        self.assertEqual(bad, [])

    def test_no_personal_email_addresses(self):
        pat = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]+")
        allowed = re.compile(r"(@example\.(com|org)|\.invalid|@localhost)$")
        bad = []
        for rel in rule_files():
            text = read_text(rel)
            if not text:
                continue
            for m in pat.finditer(text):
                addr = m.group(0).rstrip(".")
                if "@" in addr and not allowed.search(addr) and not addr.split("@")[0].isdigit():
                    bad.append(f"{rel}: {addr}")
        self.assertEqual(bad, [])


class Artwork(unittest.TestCase):
    def test_images_only_in_branding_dirs(self):
        imgs = [f for f in repo_files(["altura", "scripts/altura"])
                if os.path.splitext(f)[1].lower() in IMAGE_EXT]
        self.assertTrue(imgs, "expected the Altura OS branding images")
        bad = [f for f in imgs if not f.startswith(IMAGE_DIRS)]
        self.assertEqual(bad, [], "image files outside altura/branding and the wallpapers")

    def test_no_vendor_names_in_image_file_names(self):
        bad = []
        for f in repo_files(["altura", "scripts/altura", "tests/altura", "docs/altura"]):
            if os.path.splitext(f)[1].lower() not in IMAGE_EXT:
                continue
            words = re.split(r"[^a-z0-9]+", os.path.basename(f).lower())
            if any(v in words for v in VENDORS):
                bad.append(f)
        self.assertEqual(bad, [])

    def test_no_firmware_logo_dumps_in_repo(self):
        # BGRT logos are read from the running PC's firmware only; never stored in the repo
        bad = [f for f in repo_files(["altura", "scripts/altura", "tests/altura"])
               if re.search(r"bgrt.*\.(bmp|png)$|\.bmp$", f, re.IGNORECASE)]
        self.assertEqual(bad, [])


class Identity(unittest.TestCase):
    def version(self):
        with open(os.path.join(REPO, "altura", "VERSION")) as f:
            return f.read().strip()

    def test_version(self):
        self.assertEqual(self.version(), "1.1")

    def os_release(self):
        text = read_text("altura/rootfs/hooks/10-identity.sh")
        body = re.search(r"cat > /usr/lib/os-release <<OSR\n(.*?)\nOSR\n", text, re.S).group(1)
        body = body.replace("${V}", self.version())
        out = {}
        for line in body.splitlines():
            k, v = line.split("=", 1)
            out[k] = v.strip('"')
        return out, body

    def test_os_release_contract(self):
        osr, body = self.os_release()
        self.assertEqual(osr["NAME"], "Altura OS")
        self.assertEqual(osr["ID"], "altura")
        self.assertEqual(osr["ID_LIKE"], "debian")
        self.assertEqual(osr["VERSION_ID"], "1.1")
        self.assertEqual(osr["PRETTY_NAME"], "Altura OS 1.1")
        self.assertIn('NAME="Altura OS"', body)
        self.assertIn('VERSION_ID="1.1"', body)
        self.assertIn('PRETTY_NAME="Altura OS 1.1"', body)

    def test_hostname_and_live_user(self):
        text = read_text("altura/rootfs/hooks/10-identity.sh")
        self.assertIn("echo altura > /etc/hostname", text)
        users = read_text("altura/rootfs/hooks/20-live-user.sh")
        self.assertIn("--uid 1000", users)
        self.assertRegex(users, r"useradd .*\n?.*altura")


class IsoNaming(unittest.TestCase):
    def test_iso_name_and_volume_id(self):
        text = read_text("scripts/altura/build_iso.sh")
        self.assertIn('NAME="AlturaOS-${VERSION}-x86_64"', text)
        self.assertIn('VOLID="ALTURA_OS_${VERSION//./_}"', text)
        out = subprocess.run(["bash", "-c", 'VERSION=1.0; echo "AlturaOS-${VERSION}-x86_64.iso ALTURA_OS_${VERSION//./_}"'],
                             capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(out, ["AlturaOS-1.0-x86_64.iso", "ALTURA_OS_1_0"])

    def test_default_grub_entry(self):
        sys.path.insert(0, os.path.join(REPO, "scripts", "altura"))
        try:
            import make_grub_cfg
        finally:
            sys.path.pop(0)
        cfg = make_grub_cfg.make("1.0")
        first = re.search(r'menuentry "([^"]+)" --id (\S+)', cfg)
        self.assertEqual(first.group(1), "Altura OS 1.0 (Live)")
        self.assertIn("set default=live\n", cfg)
        self.assertIn("set timeout=5\n", cfg)


class Workflow(unittest.TestCase):
    def setUp(self):
        self.text = read_text(".github/workflows/altura-os.yml")
        self.assertIsNotNone(self.text, "workflow missing")

    def job(self, name):
        m = re.search(rf"^  {name}:\n(.*?)(?=^  [a-z-]+:\n|\Z)", self.text, re.S | re.M)
        self.assertIsNotNone(m, f"job {name} missing")
        return m.group(1)

    def test_top_level_permissions_read_only(self):
        m = re.search(r"^permissions:\n((?:  .*\n)+)", self.text, re.M)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1).strip(), "contents: read")

    def test_only_publish_can_write(self):
        writes = re.findall(r"contents: write", self.text)
        self.assertEqual(len(writes), 1)
        self.assertIn("contents: write", self.job("publish"))

    def test_dispatch_inputs(self):
        self.assertRegex(self.text, r"workflow_dispatch:\n\s+inputs:\n\s+publish:\n(?:\s+.*\n)*?\s+type: boolean\n\s+default: false")
        self.assertRegex(self.text, r"\s+tag:\n(?:\s+.*\n)*?\s+default: altura-os-" + re.escape(VERSION))

    def test_job_chain(self):
        self.assertIn("needs: kernel", self.job("image"))
        self.assertIn("needs: image", self.job("boot-test"))
        it = self.job("install-test")
        self.assertIn("needs: [image, boot-test]", it)
        self.assertIn("scripts/altura/installtest.py", it)
        self.assertIn("--runs uefi,bios", it)
        self.assertIn("name: altura-install-test", it)
        pub = self.job("publish")
        self.assertIn("needs: [kernel, image, boot-test, install-test]", pub)
        self.assertIn("needs.boot-test.result == 'success'", pub)
        self.assertIn("needs.install-test.result == 'success'", pub)
        self.assertIn('--install-test-dir "$WORK/install-test"', pub)
        self.assertIn("inputs.publish", pub)
        self.assertIn("already exists", pub)

    def test_existing_git_tag_refused(self):
        # "gh release create" would reuse an existing tag and ignore --target
        q = "git/matching-refs/tags/$TAG"
        self.assertIn(q, self.job("checks"))
        self.assertEqual(self.job("publish").count(q), 2)  # before the build of assets and before publishing

    def test_actions_pinned_by_version(self):
        for use in re.findall(r"uses: (\S+)", self.text):
            self.assertRegex(use, r"^[\w.-]+/[\w./-]+@v\d+(\.\d+)*$", use)

    def test_release_notes_placeholder_handling(self):
        script = read_text("scripts/altura/release_assets.py")
        self.assertIn("> BOOT_TEST_RESULT", script)
        if os.path.exists(NOTES):
            lines = [l.strip() for l in read_text(os.path.relpath(NOTES, REPO)).splitlines()]
            self.assertEqual(lines.count("> BOOT_TEST_RESULT"), 1)
            self.assertEqual(lines.count("> INSTALL_TEST_RESULT"), 1)


if __name__ == "__main__":
    unittest.main()
