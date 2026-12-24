"""Static and install checks for altura/brandboot (Plymouth theme, initramfs scripts, systemd units).

  python3 -m unittest discover -s tests/altura -p 'test_brandboot*.py' -v

Offline, standard library only (make and gcc for the install test; shellcheck if installed).
Plymouth itself is not run here; see altura/brandboot/README.md for the QEMU check.
"""
import configparser
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
BB = os.path.join(REPO, "altura", "brandboot")
THEME = os.path.join(BB, "plymouth")
SCRIPT = os.path.join(THEME, "altura-glass.script")
STRICT = os.environ.get("ALTURA_BRANDBOOT_STRICT") == "1"

sys.path.insert(0, os.path.join(BB, "tools"))
import bgrtfixtures as fx  # noqa: E402

SHELL_SCRIPTS = [
    "initramfs/hooks/altura-brandglass",
    "initramfs/scripts/init-top/altura-brandglass",
    "initramfs/scripts/init-premount/altura-brandglass-label",
    "libexec/altura-splash-label",
    "install-hook.sh",
]


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def strip_comments(src):
    out = []
    for line in src.splitlines():
        in_str = False
        for i, ch in enumerate(line):
            if ch == '"':
                in_str = not in_str
            if ch == "#" and not in_str:
                line = line[:i]
                break
        out.append(line)
    return "\n".join(out)


class ThemeTests(unittest.TestCase):
    def test_plymouth_file(self):
        cp = configparser.ConfigParser()
        cp.optionxform = str
        cp.read(os.path.join(THEME, "altura-glass.plymouth"))
        self.assertEqual(cp["Plymouth Theme"]["ModuleName"], "script")
        # Debian's plymouth initramfs hook copies ImageDir with "cp -r" when it differs from the theme
        # directory; it must be the theme directory (a /run path would break update-initramfs).
        self.assertEqual(cp["script"]["ImageDir"], "/usr/share/plymouth/themes/altura-glass")
        self.assertEqual(cp["script"]["ScriptFile"], "/usr/share/plymouth/themes/altura-glass/altura-glass.script")

    def test_dynamic_dir_resolves_to_run(self):
        src = read(SCRIPT)
        m = re.search(r'global\.dyn_dir = "([^"]+)";', src)
        self.assertIsNotNone(m)
        resolved = os.path.normpath(os.path.join("/usr/share/plymouth/themes/altura-glass", m.group(1)))
        self.assertEqual(resolved, "/run/altura/plymouth")
        self.assertIn('global.static_dir = "static/";', src)

    def test_script_structure(self):
        src = strip_comments(read(SCRIPT))
        self.assertEqual(src.count("{"), src.count("}"))
        self.assertEqual(src.count("("), src.count(")"))
        self.assertEqual(src.count("["), src.count("]"))
        self.assertEqual(src.count('"') % 2, 0)
        defined = set(re.findall(r"^fun (\w+)\s*\(", src, re.M))
        for setter, fn in re.findall(r"Plymouth\.(Set\w+)\((\w+)\);", src):
            self.assertIn(fn, defined, setter)
        needed = {"SetRefreshFunction", "SetBootProgressFunction", "SetDisplayPasswordFunction",
                  "SetDisplayNormalFunction", "SetDisplayMessageFunction", "SetDisplayQuestionFunction",
                  "SetHideMessageFunction", "SetDisplayHotplugFunction", "SetUpdateStatusFunction",
                  "SetSystemUpdateFunction", "SetQuitFunction"}
        self.assertTrue(needed <= set(s for s, _ in re.findall(r"Plymouth\.(Set\w+)\((\w+)\);", src)))
        # every called user function exists
        builtins = {"Image", "Sprite", "if", "for", "while", "fun", "return"}
        for name in set(re.findall(r"(?<![\.\w])([a-z_][a-z0-9_]*)\s*\(", src)):
            if name in builtins:
                continue
            self.assertIn(name, defined, "call to undefined function %s()" % name)
        # every statement line ends properly (cheap check for missing semicolons)
        for n, line in enumerate(src.splitlines(), 1):
            s = line.strip()
            if not s or s.endswith((";", "{", "}", ")")) or s.startswith(("fun ", "if", "else", "for", "while")):
                continue
            self.fail("line %d looks unterminated: %r" % (n, line))

    def test_script_loads_every_generated_picture(self):
        src = read(SCRIPT)
        for name in ("background.png", "card.png", "logo.png", "mark.png", "entry.png", "bullet.png",
                     "progress-track.png", "progress-fill.png", "source-bgrt.png", "layout.png", '"sheen-0"', '"sheen-"'):
            self.assertIn(name, src)
        for mode in ("shutdown", "reboot", "updates", "system-upgrade", "firmware-upgrade"):
            self.assertIn('"%s"' % mode, src)

    def test_no_company_artwork(self):
        """Altura OS ships no other company's logo: brandboot holds no image files at all."""
        for root, dirs, files in os.walk(BB):
            dirs[:] = [d for d in dirs if d not in ("build", "__pycache__")]
            for f in files:
                self.assertFalse(f.lower().endswith((".png", ".bmp", ".jpg", ".jpeg", ".svg", ".gif", ".ico", ".webp")),
                                 os.path.join(root, f))

    def test_policy_words(self):
        # built from pieces so this file does not contain the words it looks for
        models = "|".join(["cl" + "aude", "g" + "pt-?[0-9]", "chat" + "gpt", "an" + "thropic", "open" + "ai"])
        bad = [re.compile("mac" + r"\s*os", re.I), re.compile(r"\b(" + models + r")\b", re.I)]
        files = [os.path.join(r, f) for r, d, fs in os.walk(BB) for f in fs if "build" not in r and "__pycache__" not in r]
        files += [os.path.join(HERE, f) for f in os.listdir(HERE) if f.startswith("test_brandboot")]
        for path in files:
            with open(path, "rb") as f:
                text = f.read().decode("utf-8", "replace")
            for rx in bad:
                self.assertIsNone(rx.search(text), "%s: %s" % (path, rx.pattern))


class ShellTests(unittest.TestCase):
    def test_syntax_and_modes(self):
        for rel in SHELL_SCRIPTS:
            path = os.path.join(BB, rel)
            r = subprocess.run(["sh", "-n", path], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, rel + r.stderr)
            self.assertTrue(os.access(path, os.X_OK), rel + " must be executable")
            self.assertTrue(read(path).startswith("#!/bin/sh\n"), rel)

    def test_shellcheck(self):
        if not shutil.which("shellcheck"):
            if STRICT:
                self.fail("shellcheck missing")
            self.skipTest("shellcheck not installed")
        r = subprocess.run(["shellcheck", "-s", "sh"] + [os.path.join(BB, p) for p in SHELL_SCRIPTS],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)

    def prereqs(self, rel):
        r = subprocess.run(["sh", os.path.join(BB, rel), "prereqs"], capture_output=True, text=True, check=True)
        return r.stdout.split()

    def test_initramfs_ordering(self):
        # init-top runs before init-premount, where Debian's plymouth script starts plymouthd
        self.assertEqual(self.prereqs("initramfs/scripts/init-top/altura-brandglass"), [])
        self.assertEqual(self.prereqs("initramfs/scripts/init-premount/altura-brandglass-label"), ["plymouth"])
        self.assertEqual(self.prereqs("initramfs/hooks/altura-brandglass"), [])
        top = read(os.path.join(BB, "initramfs/scripts/init-top/altura-brandglass"))
        self.assertNotIn("mount ", strip_comments(top))
        self.assertIn("--out-dir /run/altura", top)
        self.assertIn("|| true", top)

    def test_label_script_with_fake_plymouth(self):
        tmp = tempfile.mkdtemp(prefix="abg-label-")
        try:
            log = os.path.join(tmp, "calls")
            fake = os.path.join(tmp, "plymouth")
            with open(fake, "w") as f:
                f.write('#!/bin/sh\necho "$@" >> "%s"\nexit 0\n' % log)
            os.chmod(fake, 0o755)
            label = os.path.join(tmp, "label.txt")
            with open(label, "w") as f:
                f.write("Example Maker Example Laptop 14\n")
            env = dict(os.environ, PATH=tmp + ":" + os.environ["PATH"], ALTURA_LABEL_FILE=label)
            subprocess.run(["sh", os.path.join(BB, "libexec/altura-splash-label")], env=env, check=True)
            with open(log) as f:
                calls = f.read().splitlines()
            self.assertEqual(calls, ["--ping", "update --status=altura-vendor:Example Maker Example Laptop 14"])
            os.unlink(label)
            r = subprocess.run(["sh", os.path.join(BB, "libexec/altura-splash-label")], env=env)
            self.assertEqual(r.returncode, 0)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_systemd_units(self):
        for unit in ("altura-brandglass.service", "altura-splash-label.service"):
            cp = configparser.ConfigParser(strict=False)
            cp.optionxform = str
            cp.read(os.path.join(BB, "systemd", unit))
            self.assertEqual(cp["Unit"]["DefaultDependencies"], "no")
            self.assertTrue(cp["Service"]["ExecStart"].startswith("/usr/libexec/altura/"))
            self.assertEqual(cp["Install"]["WantedBy"], "sysinit.target")
        cp = configparser.ConfigParser(strict=False)
        cp.optionxform = str
        cp.read(os.path.join(BB, "systemd", "altura-brandglass.service"))
        self.assertEqual(cp["Unit"]["ConditionPathExists"], "!/run/altura/brand.json")
        self.assertIn("plymouth-start.service", cp["Unit"]["Before"])


class InstallTests(unittest.TestCase):
    def test_component_contract_files(self):
        for name in ("Makefile", "deps.txt", "README.md", "install-hook.sh"):
            self.assertTrue(os.path.isfile(os.path.join(BB, name)), name)
        pkgs = [line.strip() for line in read(os.path.join(BB, "deps.txt")).splitlines()
                if line.strip() and not line.startswith("#")]
        for p in pkgs:
            self.assertRegex(p, r"^[a-z0-9][a-z0-9+.-]+$")
        self.assertIn("plymouth", pkgs)
        self.assertIn("plymouth-label", pkgs)
        self.assertIn("initramfs-tools", pkgs)

    def test_make_install(self):
        if not shutil.which("make") or not shutil.which(os.environ.get("CC", "gcc")):
            if STRICT:
                self.fail("make/gcc missing")
            self.skipTest("make or gcc missing")
        tmp = tempfile.mkdtemp(prefix="abg-install-")
        try:
            build = os.path.join(tmp, "build")
            dest = os.path.join(tmp, "root")
            r = subprocess.run(["make", "-C", BB, "install", "DESTDIR=" + dest, "BUILD=" + build],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            expect = [
                "usr/libexec/altura/altura-brandglass",
                "usr/libexec/altura/altura-splash-label",
                "usr/libexec/altura/altura-set-boot-logo",
                "usr/share/polkit-1/actions/org.altura.bootlogo.policy",
                "usr/share/altura/brandboot/altura-mark.png",
                "usr/share/altura/brandboot/install-hook.sh",
                "usr/share/plymouth/themes/altura-glass/altura-glass.plymouth",
                "usr/share/plymouth/themes/altura-glass/altura-glass.script",
                "usr/lib/systemd/system/altura-brandglass.service",
                "usr/lib/systemd/system/altura-splash-label.service",
                "usr/share/initramfs-tools/hooks/altura-brandglass",
                "usr/share/initramfs-tools/scripts/init-top/altura-brandglass",
                "usr/share/initramfs-tools/scripts/init-premount/altura-brandglass-label",
                "usr/share/doc/altura-brandboot/README.md",
            ]
            for rel in expect:
                self.assertTrue(os.path.isfile(os.path.join(dest, rel)), rel)
            static = os.path.join(dest, "usr/share/plymouth/themes/altura-glass/static")
            names = sorted(os.listdir(static))
            for n in ("background.png", "card.png", "logo.png", "mark.png", "entry.png", "bullet.png",
                      "progress-track.png", "progress-fill.png", "sheen-00.png", "sheen-11.png"):
                self.assertIn(n, names)
                fx.read_png(os.path.join(static, n))
            self.assertNotIn("source-bgrt.png", names)
            self.assertNotIn("label.txt", names)
            self.assertEqual(fx.png_size(os.path.join(static, "background.png")), (1280, 720))
            mode = os.stat(os.path.join(dest, "usr/libexec/altura/altura-brandglass")).st_mode
            self.assertTrue(mode & 0o111)
            size = sum(os.path.getsize(os.path.join(static, n)) for n in names)
            self.assertLess(size, 1 << 20, "static pictures go into the initramfs; keep them small")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
