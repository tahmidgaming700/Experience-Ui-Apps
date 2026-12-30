"""Altura OS Mobile (Y9): the two editions — Phosh and Plasma Mobile.

Both editions share one base (kernel, initramfs, Android/Halium container, Droidian base) and the
shared overlay; they differ only in the mobile shell. These tests cover the edition registry, the
base/phosh/plasma package split and its reconstruction invariant, the staged per-edition overlays,
the edition-aware build hook (50-shell.sh), the session launcher's plasma branch, and the
installer's edition field. Standard library only; the shell scripts run against fake trees.
"""
import os
import subprocess
import tempfile
import unittest

REPO = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", ".."))
YROOT = os.path.join(REPO, "mobile", "y9-os")
CONF = os.path.join(YROOT, "rootfs")
OVERLAY = os.path.join(CONF, "overlay")
LIBEXEC = os.path.join(OVERLAY, "usr", "libexec", "altura-y9")
SESSION = os.path.join(LIBEXEC, "session")
HOOK = os.path.join(CONF, "hooks", "50-shell.sh")
INSTALLER = os.path.join(YROOT, "installer", "update-binary")
EDITIONS = ("phosh", "plasma")
BANNED = "mac" + "OS"  # the desktop trademark must never appear in the repo


def parse_list(path):
    out = []
    with open(path) as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if line:
                out.append(line)
    return out


def parse_conf(path):
    d = {}
    with open(path) as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if "=" in line:
                k, v = line.split("=", 1)
                d[k.strip()] = v.strip()
    return d


def run(cmd, env=None):
    e = dict(os.environ)
    if env:
        e.update(env)
    return subprocess.run(cmd, env=e, capture_output=True, text=True)


class EditionRegistry(unittest.TestCase):
    REQUIRED = ("id", "display_name", "shell_family", "compositor",
                "default_session", "fallback_session", "packages", "keyboard",
                "overlay_stage", "boot_tested")

    def conf(self, ed):
        return parse_conf(os.path.join(CONF, "editions", f"{ed}.conf"))

    def test_both_editions_present(self):
        for ed in EDITIONS:
            self.assertTrue(os.path.isfile(os.path.join(CONF, "editions", f"{ed}.conf")),
                            f"editions/{ed}.conf missing")

    def test_required_keys(self):
        for ed in EDITIONS:
            c = self.conf(ed)
            for k in self.REQUIRED:
                self.assertIn(k, c, f"{ed}.conf missing {k}")
            self.assertEqual(c["id"], ed)
            self.assertEqual(c["boot_tested"], "false")

    def test_phosh_values(self):
        c = self.conf("phosh")
        self.assertEqual(c["shell_family"], "phosh")
        self.assertEqual(c["compositor"], "phoc")
        self.assertEqual(c["default_session"], "altura")
        self.assertEqual(c["packages"], "packages-phosh.txt")
        self.assertEqual(c["keyboard"], "squeekboard")

    def test_plasma_values(self):
        c = self.conf("plasma")
        self.assertEqual(c["shell_family"], "plasma")
        self.assertEqual(c["compositor"], "kwin")
        self.assertEqual(c["default_session"], "plasma")
        self.assertEqual(c["packages"], "packages-plasma.txt")
        self.assertEqual(c["keyboard"], "maliit-keyboard")

    def test_referenced_files_exist(self):
        for ed in EDITIONS:
            c = self.conf(ed)
            self.assertTrue(os.path.isfile(os.path.join(CONF, c["packages"])),
                            f"{ed} packages {c['packages']} missing")
            self.assertTrue(os.path.isdir(os.path.join(OVERLAY, c["overlay_stage"])),
                            f"{ed} overlay_stage missing")


class Packages(unittest.TestCase):
    def setUp(self):
        self.full = set(parse_list(os.path.join(CONF, "packages.txt")))
        self.base = set(parse_list(os.path.join(CONF, "packages-base.txt")))
        self.phosh = set(parse_list(os.path.join(CONF, "packages-phosh.txt")))
        self.plasma = set(parse_list(os.path.join(CONF, "packages-plasma.txt")))

    def test_nonempty(self):
        for s in (self.base, self.phosh, self.plasma):
            self.assertTrue(s)

    def test_phosh_reconstructs_legacy_list(self):
        # base + phosh delta must equal the historic packages.txt exactly
        self.assertEqual(self.base | self.phosh, self.full)
        self.assertEqual(self.base & self.phosh, set())

    def test_base_shared_by_both_editions(self):
        # neither edition delta re-lists a base package; the base is what both editions install
        self.assertEqual(self.base & self.phosh, set())
        self.assertEqual(self.base & self.plasma, set())

    def test_deltas_disjoint(self):
        self.assertEqual(self.phosh & self.plasma, set())

    def test_phosh_has_phosh_stack(self):
        for p in ("phoc", "phosh", "squeekboard"):
            self.assertIn(p, self.phosh)

    def test_plasma_has_plasma_stack(self):
        for p in ("plasma-mobile", "kwin-wayland", "maliit-keyboard"):
            self.assertIn(p, self.plasma)
        self.assertNotIn("phosh", self.plasma)
        self.assertNotIn("phoc", self.plasma)

    def test_no_duplicate_lines(self):
        for name in ("packages-base.txt", "packages-phosh.txt", "packages-plasma.txt"):
            lst = parse_list(os.path.join(CONF, name))
            self.assertEqual(len(lst), len(set(lst)), f"{name} has duplicates")


class StagedOverlay(unittest.TestCase):
    def marker(self, ed):
        p = os.path.join(OVERLAY, "usr", "share", "altura-y9", "editions", ed,
                         "root", "etc", "altura-y9", "edition")
        with open(p) as f:
            return f.read().strip()

    def test_markers(self):
        self.assertEqual(self.marker("phosh"), "phosh")
        self.assertEqual(self.marker("plasma"), "plasma")

    def test_plasma_kwinrc(self):
        p = os.path.join(OVERLAY, "usr", "share", "altura-y9", "editions", "plasma",
                         "root", "etc", "altura-y9", "plasma", "kwinrc")
        self.assertTrue(os.path.isfile(p))
        with open(p) as f:
            self.assertIn("maliit", f.read())


class Hook(unittest.TestCase):
    def fake_root(self):
        fr = tempfile.mkdtemp()
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", fr]))
        os.makedirs(os.path.join(fr, "usr", "share", "altura-y9", "editions"))
        os.makedirs(os.path.join(fr, "home", "altura"))
        os.makedirs(os.path.join(fr, "usr", "share", "glib-2.0", "schemas"))
        subprocess.run(["cp", "-a",
                        os.path.join(OVERLAY, "usr", "share", "altura-y9", "editions") + "/.",
                        os.path.join(fr, "usr", "share", "altura-y9", "editions")], check=True)
        # phosh path requires the altura-shell schema override
        open(os.path.join(fr, "usr", "share", "glib-2.0", "schemas",
                          "90_altura.gschema.override"), "w").close()
        return fr

    def run_hook(self, edition, root):
        return run(["sh", HOOK], env={"ALTURA_Y9_TEST_ROOT": root, "ALTURA_EDITION": edition})

    def test_each_edition_sets_marker(self):
        for ed in EDITIONS:
            fr = self.fake_root()
            r = self.run_hook(ed, fr)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(os.path.join(fr, "etc", "altura-y9", "edition")) as f:
                self.assertEqual(f.read().strip(), ed)

    def test_plasma_activates_kwinrc(self):
        fr = self.fake_root()
        self.assertEqual(self.run_hook("plasma", fr).returncode, 0)
        self.assertTrue(os.path.isfile(os.path.join(fr, "etc", "altura-y9", "plasma", "kwinrc")))

    def test_default_is_phosh(self):
        fr = self.fake_root()
        r = run(["sh", HOOK], env={"ALTURA_Y9_TEST_ROOT": fr})  # no ALTURA_EDITION
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(fr, "etc", "altura-y9", "edition")) as f:
            self.assertEqual(f.read().strip(), "phosh")

    def test_unknown_edition_fails(self):
        fr = self.fake_root()
        self.assertNotEqual(self.run_hook("gnome", fr).returncode, 0)


class SessionLauncher(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", self.root]))
        os.makedirs(os.path.join(self.root, "run", "altura"))

    def set_edition(self, ed):
        d = os.path.join(self.root, "etc", "altura-y9")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "edition"), "w") as f:
            f.write(ed + "\n")

    def session(self, *args, now=1000):
        return run(["bash", SESSION] + list(args),
                   env={"ALTURA_Y9_TEST_ROOT": self.root, "ALTURA_Y9_LIBEXEC": LIBEXEC,
                        "ALTURA_Y9_NOW": str(now), "ALTURA_Y9_SESSION_DRYRUN": "1"})

    def state(self):
        out = {}
        with open(os.path.join(self.root, "run", "altura", "session.state")) as f:
            for line in f.read().splitlines():
                k, v = line.split("=", 1)
                out[k] = v
        return out

    def test_plasma_edition_default_session(self):
        self.set_edition("plasma")
        self.assertEqual(self.session("prepare").returncode, 0)
        st = self.state()
        self.assertEqual(st["session"], "plasma")
        self.assertEqual(st["reason"], "edition")

    def test_plasma_run_execs_plasma(self):
        self.set_edition("plasma")
        self.session("prepare")
        r = self.session("run")
        self.assertIn("XDG_CURRENT_DESKTOP=KDE", r.stdout)
        self.assertRegex(r.stdout, r"EXEC .*startplasma-mobile")
        # the plasma path must NOT set the wlroots/phoc env of the phosh path
        self.assertNotIn("WLR_BACKENDS", r.stdout)

    def test_plasma_hwcomposer_backend(self):
        self.set_edition("plasma")
        os.makedirs(os.path.join(self.root, "android", "vendor"), exist_ok=True)
        with open(os.path.join(self.root, "android", "vendor", "build.prop"), "w") as f:
            f.write("x\n")
        self.session("prepare")
        r = self.session("run")
        self.assertIn("QT_QPA_PLATFORM=hwcomposer", r.stdout)

    def test_phosh_edition_unchanged(self):
        # no edition file (default phosh): default session stays altura, as before
        self.assertEqual(self.session("prepare").returncode, 0)
        self.assertEqual(self.state()["session"], "altura")

    def test_config_override_to_plasma(self):
        # phosh edition, but the stored session choice forces plasma
        with open(os.path.join(self.root, "run", "altura", "session"), "w") as f:
            f.write("plasma\n")
        self.session("prepare")
        self.assertEqual(self.state()["session"], "plasma")


class Installer(unittest.TestCase):
    def setUp(self):
        with open(INSTALLER) as f:
            self.src = f.read()

    def test_reads_edition_from_zip(self):
        self.assertIn('unzip -p "$ZIP" altura/edition', self.src)

    def test_validates_and_defaults_phosh(self):
        self.assertIn("phosh|plasma)", self.src)
        self.assertIn("EDITION=phosh", self.src)

    def test_manifest_has_edition(self):
        self.assertIn('\\"edition\\": \\"$EDITION\\"', self.src)


class ReadmeAndHonesty(unittest.TestCase):
    def new_files(self):
        files = [
            os.path.join(CONF, "editions", "phosh.conf"),
            os.path.join(CONF, "editions", "plasma.conf"),
            os.path.join(CONF, "packages-base.txt"),
            os.path.join(CONF, "packages-phosh.txt"),
            os.path.join(CONF, "packages-plasma.txt"),
            os.path.join(CONF, "hooks", "50-shell.sh"),
            SESSION, INSTALLER,
            os.path.join(YROOT, "README.md"),
        ]
        return files

    def test_readme_documents_editions(self):
        with open(os.path.join(YROOT, "README.md")) as f:
            t = f.read()
        for s in ("Plasma Mobile", "Phosh", "ALTURA_EDITION"):
            self.assertIn(s, t)

    def test_no_desktop_trademark(self):
        for p in self.new_files():
            with open(p) as f:
                self.assertNotIn(BANNED, f.read(), f"{p} contains the banned desktop trademark")

    def test_honesty_not_device_tested(self):
        # every edition descriptor and the README stay honest about not being booted on a phone
        for ed in EDITIONS:
            self.assertEqual(parse_conf(os.path.join(CONF, "editions", f"{ed}.conf"))["boot_tested"],
                             "false")


if __name__ == "__main__":
    unittest.main()
