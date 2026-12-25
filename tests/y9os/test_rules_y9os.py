"""Repository rules for Altura OS Mobile for Huawei Y9 2019 (mobile/y9-os and friends).

Forbidden OS word, AI model/vendor names, personal e-mail addresses, no image files in the Y9 OS
trees, no device or maker names added to the generic Altura code in altura/, never-touch
partition names in the docs only as "never" text, and the version files.

    python3 -m unittest discover -s tests/y9os -p 'test_rules_y9os.py' -v
"""
import os
import re
import sys
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.dont_write_bytecode = True

# the Y9 OS trees; the disable-encryption tool (y9-dfe) has its own tests and is not scanned here
SCAN_DIRS = ["mobile/y9-os", "scripts/y9-os", "docs/y9-os", "tests/y9os"]
SCAN_FILES = [".github/workflows/altura-os-y9.yml", "docs/releases/altura-os-y9-1.0.md"]
EXCLUDED_TREES = ("mobile/y9-dfe", "scripts/y9-dfe", "tests/y9dfe", "docs/y9-dfe")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".ico", ".svg", ".tga", ".xpm",
             ".tif", ".tiff", ".heic", ".avif"}
SKIP_DIRS = {"__pycache__", ".git", "build", "node_modules"}
# device-specific words that must not appear in the generic Altura code (altura/)
DEVICE_WORDS = ["huawei", "honor", "jkm", "kirin", "hisilicon", "emui", "y9", "droidian", "halium"]
# design D10 rule 3; "modem" also covers modemnvm*
NEVER_TOUCH = ["xloader", "fastboot", "dts", "dto", "oeminfo", "nvme", "modemnvm", "modem",
               "secure_storage", "vbmeta", "system", "vendor", "odm", "product", "cust", "cache",
               "recovery_ramdisk", "recovery_vendor", "erecovery", "userdata"]


def walk(dirs):
    out = []
    for top in dirs:
        base = os.path.join(REPO, top)
        for d, subdirs, names in os.walk(base):
            subdirs[:] = sorted(s for s in subdirs if s not in SKIP_DIRS)
            for n in sorted(names):
                out.append(os.path.relpath(os.path.join(d, n), REPO))
    return out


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
    files = walk(SCAN_DIRS)
    files += [f for f in SCAN_FILES if os.path.exists(os.path.join(REPO, f))]
    return [f for f in files if not f.startswith(EXCLUDED_TREES)]


class ScanScope(unittest.TestCase):
    def test_scope_has_files(self):
        files = rule_files()
        for must in ("mobile/y9-os/VERSION", "docs/y9-os/INSTALL.md",
                     ".github/workflows/altura-os-y9.yml", "docs/releases/altura-os-y9-1.0.md"):
            self.assertIn(must, files)

    def test_dfe_trees_not_in_scope(self):
        self.assertFalse([f for f in rule_files() if f.startswith(EXCLUDED_TREES)])


class ForbiddenWords(unittest.TestCase):
    def test_no_forbidden_os_name(self):
        # assembled so that this file does not contain the word itself
        pat = re.compile("m" + "ac" + r"[\s_-]*" + "o" + "s", re.IGNORECASE)
        bad = []
        for rel in rule_files():
            text = read_text(rel)
            if text is None:
                continue
            for i, line in enumerate(text.splitlines(), 1):
                for m in pat.finditer(line):
                    s, e = m.span()
                    before = line[s - 1] if s > 0 else " "
                    after = line[e] if e < len(line) else " "
                    if not (before.isalnum() or after.isalnum()):
                        bad.append(f"{rel}:{i}")
        self.assertEqual(bad, [], "forbidden OS name found")

    def test_no_ai_model_or_vendor_names(self):
        words = ["cla" + "ude", "anthr" + "opic", "chat" + "gpt", "open" + "ai", "gp" + "t-[0-9]",
                 "gem" + "ini", "co" + "pilot"]
        pat = re.compile(r"\b(" + "|".join(words) + r")\b", re.IGNORECASE)
        bad = []
        for rel in rule_files():
            text = read_text(rel)
            if text and pat.search(text):
                bad.append(rel)
        self.assertEqual(bad, [])

    def test_no_scratch_paths(self):
        pat = re.compile(r"/tmp/cl" + r"aude|scratch" + r"pad")
        bad = [rel for rel in rule_files() if (read_text(rel) or "") and pat.search(read_text(rel))]
        self.assertEqual(bad, [])

    def test_no_personal_email_addresses(self):
        pat = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]+")
        allowed = re.compile(r"(@example\.(com|org|net)|\.invalid|@localhost)$")
        bad = []
        for rel in rule_files():
            text = read_text(rel)
            # vendored upstream patches keep their authors' attribution lines (GPL)
            if not text or rel.endswith(".patch"):
                continue
            for m in pat.finditer(text):
                addr = m.group(0).rstrip(".")
                local, _, host = addr.partition("@")
                # package versions like foo@1.2.3 and git refs are not addresses
                if not host or host[0].isdigit() or local.isdigit():
                    continue
                # mail Message-IDs (lore links) start with a timestamp
                if re.match(r"\d{8,}", local):
                    continue
                # systemd template units (lxc@android.service, its .d/.requires/.wants dirs) are not addresses
                if re.search(r"\.(service|target|timer|socket|mount|path|slice)(\.(d|requires|wants))?$", host):
                    continue
                if not allowed.search(addr):
                    bad.append(f"{rel}: {addr}")
        self.assertEqual(bad, [])


class Images(unittest.TestCase):
    def test_no_image_files(self):
        bad = [f for f in rule_files() if os.path.splitext(f)[1].lower() in IMAGE_EXT]
        self.assertEqual(bad, [], "no image files (logos, screenshots) in the Y9 OS trees")

    def test_no_binary_blobs_committed(self):
        # firmware or partition dumps must never be committed; small binary keyrings are fine
        bad = []
        for rel in rule_files():
            path = os.path.join(REPO, rel)
            if os.path.getsize(path) > 2 * 1024 * 1024:
                bad.append(f"{rel} ({os.path.getsize(path)} bytes)")
            elif rel.endswith((".img", ".bin", ".win", ".emmc")):
                bad.append(rel)
        self.assertEqual(bad, [])


class GenericAlturaCode(unittest.TestCase):
    """altura/ is generic: no maker or device names may be added there (the Y9 parts live in
    mobile/y9-os). altura/kernel/base holds an unmodified upstream config and is skipped."""

    def test_no_device_names_in_altura(self):
        pat = re.compile(r"\b(" + "|".join(DEVICE_WORDS) + r")\b", re.IGNORECASE)
        bad = []
        for rel in walk(["altura"]):
            if rel.startswith("altura/kernel/base/"):
                continue
            text = read_text(rel)
            if not text:
                continue
            for i, line in enumerate(text.splitlines(), 1):
                if pat.search(line):
                    bad.append(f"{rel}:{i}: {line.strip()[:100]}")
        self.assertEqual(bad, [])

    def test_altura_version_unchanged(self):
        self.assertEqual(read_text("altura/VERSION").strip(), "1.1")


class Version(unittest.TestCase):
    def test_y9os_version(self):
        self.assertEqual(read_text("mobile/y9-os/VERSION"), "1.0\n")

    def test_notes_match_version(self):
        v = read_text("mobile/y9-os/VERSION").strip()
        self.assertTrue(os.path.exists(os.path.join(REPO, "docs", "releases", f"altura-os-y9-{v}.md")))


def never_touch_re():
    names = "|".join(re.escape(n) for n in NEVER_TOUCH)
    return re.compile(r"\b(" + names + r")[\w*]*", re.IGNORECASE)


# the one command line the docs may give for a never-touch partition: installing Internet
# Recovery (that project's own documented step), which Altura requires before installing
IR_FLASH = "fastboot flash erecovery_ramdisk InternetRecovery-jkm-lx2.img"


def bullets(text):
    """Group a markdown/text file into (first line number, text) items: a line plus its indented
    or wrapped continuation lines, so that "never" at the start of a wrapped item counts."""
    items, cur, start = [], [], 1
    for i, line in enumerate(text.splitlines(), 1):
        new_item = (not line.strip() or not line.startswith((" ", "\t"))
                    or re.match(r"\s*([-*|]|\d+\.)\s", line))
        if new_item and cur:
            items.append((start, "\n".join(cur)))
            cur = []
        if not cur:
            start = i
        if line.strip():
            cur.append(line)
    if cur:
        items.append((start, "\n".join(cur)))
    return items


NEGATION = re.compile(r"\b(never|nothing|no|not|refus\w*)\b", re.IGNORECASE)


def doc_command_problems(text):
    """Items of a doc that would tell the reader to write a never-touch partition."""
    bad = []
    flash = re.compile(r"fastboot\s+flash\s+(\S+)")
    danger = re.compile(r"fastboot\s+(erase|format|oem|flashing)\b")
    dd_dev = re.compile(r"\bdd\b[^\n]*\bof=(/dev/|\S*by-name)")
    for i, item in bullets(text):
        for m in flash.finditer(item):
            part = re.sub(r"[`'\")\],.;:]+$", "", m.group(1).strip("`'\""))
            if part == "kernel" or part.startswith("<"):
                continue
            if IR_FLASH in item:
                continue
            bad.append(f"{i}: fastboot flash {part}")
        if danger.search(item) and not NEGATION.search(item):
            bad.append(f"{i}: {item.strip()[:120]}")
        if dd_dev.search(item):
            bad.append(f"{i}: dd to a block device: {item.strip()[:120]}")
    return bad


class DocsNeverTouch(unittest.TestCase):
    def doc_files(self):
        return [f for f in rule_files() if f.startswith("docs/") or f == "mobile/y9-os/README.md"]

    def test_docs_only_flash_kernel(self):
        bad = []
        for rel in self.doc_files():
            text = read_text(rel) or ""
            bad += [f"{rel}:{p}" for p in doc_command_problems(text)]
        self.assertEqual(bad, [])

    def test_checker_catches_bad_lines(self):
        for line in ("fastboot flash vbmeta vbmeta.img", "fastboot flash recovery_ramdisk x.img",
                     "fastboot erase userdata", "dd if=x.img of=/dev/block/by-name/system",
                     "fastboot flash erecovery_ramdisk my-own.img", "fastboot oem unlock"):
            self.assertTrue(doc_command_problems(line), line)
        for line in ("fastboot flash kernel AlturaOS-Mobile-Y9-1.0-kernel.img",
                     "Never use `fastboot erase`.", IR_FLASH,
                     "dd if=/dev/block/bootdevice/by-name/kernel of=/external_sd/kernel-backup.img"):
            self.assertFalse(doc_command_problems(line), line)

    def test_never_touch_names_only_as_never_text_in_install(self):
        # every line of INSTALL.md that names a distinctive never-touch partition is either
        # "never" text, the Internet Recovery step, or a read-only description
        distinctive = re.compile(r"\b(xloader|oeminfo|nvme|modemnvm\w*|secure_storage|vbmeta\w*|"
                                 r"recovery_vendor|dts|dto)\b")
        text = read_text("docs/y9-os/INSTALL.md") or ""
        bad = []
        for i, item in bullets(text):
            if distinctive.search(item) and not re.search(r"never|refus|read only|read-only|redact",
                                                           item, re.IGNORECASE):
                bad.append(f"{i}: {item.strip()[:120]}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
