"""Altura OS image pipeline: package list, pins, overlay, hooks, installer configuration, GRUB
menu and theme, scripts, release assembly. Offline; standard library (Pillow and PyYAML are
used when installed, the tests that need them are skipped otherwise; ALTURA_STRICT=1 turns
those skips and a missing shellcheck into failures).

    python3 -m unittest discover -s tests/altura -p 'test_pipeline*.py'
"""
import configparser
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import sys
import unittest

try:
    import tomllib
except ImportError:  # Python < 3.11
    tomllib = None

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
RFS = os.path.join(REPO, "altura", "rootfs")
OVERLAY = os.path.join(RFS, "overlay")
SCRIPTS = os.path.join(REPO, "scripts", "altura")
STRICT = os.environ.get("ALTURA_STRICT") == "1"


def rd(path, mode="r"):
    with open(path, mode) as f:
        return f.read()


def wr(path, data):
    with open(path, "wb" if isinstance(data, bytes) else "w") as f:
        f.write(data)


def skip_or_fail(msg):
    if STRICT:
        raise AssertionError(msg + " (ALTURA_STRICT=1)")
    raise unittest.SkipTest(msg)


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def words(path):
    with open(path) as f:
        return [w for line in f for w in line.split("#", 1)[0].split()]


def conf(key):
    with open(os.path.join(RFS, "snapshot.txt")) as f:
        for line in f:
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip()
    return None


class Packages(unittest.TestCase):
    def setUp(self):
        self.pk = words(os.path.join(RFS, "packages.txt"))

    def test_no_duplicates_and_valid_names(self):
        self.assertEqual(len(self.pk), len(set(self.pk)))
        for p in self.pk:
            self.assertRegex(p, r"^[a-z0-9][a-z0-9+.-]+(:i386)?$")

    def test_no_debian_kernel(self):
        for p in self.pk:
            self.assertFalse(p.startswith(("linux-image", "linux-headers")), p)

    def test_required_packages(self):
        need = ["systemd", "live-boot", "live-boot-initramfs-tools", "initramfs-tools", "network-manager",
                "pipewire-alsa", "bluez", "firefox-esr", "wine", "wine64", "wine32:i386", "flatpak"
                if "flatpak" in self.pk else "gnome-software-plugin-flatpak", "greetd",
                "gtkgreet", "cage", "grub-efi-amd64-bin", "grub-pc-bin", "efibootmgr", "waydroid",
                "firmware-linux-free", "firmware-misc-nonfree", "firmware-iwlwifi", "intel-microcode",
                "amd64-microcode"]
        for p in need:
            self.assertIn(p, self.pk)

    def test_installer_grub_dependencies(self):
        # grub-pc / grub-efi-amd64 (installed offline by the installer) depend on ucf
        for p in ("ucf", "grub2-common", "grub-efi-amd64-bin", "grub-pc-bin"):
            self.assertIn(p, self.pk)
        text = rd(os.path.join(SCRIPTS, "customize_rootfs.sh"))
        self.assertIn("apt-get -s", text)
        self.assertIn("/usr/share/altura/installer/debs/$d", text)

    def test_waydroid_pinned(self):
        pins = conf("waydroid_packages").split()
        names = [p.split("=")[0] for p in pins]
        self.assertEqual(names[0], "waydroid")
        for p in pins:
            name, ver = p.split("=")
            self.assertRegex(ver, r"^[0-9][0-9.]*$", p)
            self.assertRegex(conf(f"waydroid_sha256_{name}") or "", r"^[0-9a-f]{64}$", name)
            url = conf(f"waydroid_source_{name}") or ""
            self.assertTrue(url.startswith("https://github.com/"), name)
            self.assertIn(f"/{ver}.tar.gz", url)
        text = rd(os.path.join(SCRIPTS, "build_rootfs.sh"))
        self.assertIn("conf waydroid_packages", text)
        self.assertIn("waydroid-packages.txt", text)
        self.assertIn("waydroid_sha256_", rd(os.path.join(SCRIPTS, "customize_rootfs.sh")))

    def test_component_deps_exist(self):
        comps = ["shell", "brandboot"]
        if os.path.exists(os.path.join(REPO, "altura", "installer", "deps.txt")):
            comps.append("installer")
        for comp in comps:
            deps = words(os.path.join(REPO, "altura", comp, "deps.txt"))
            self.assertTrue(deps, comp)
            for d in deps:
                self.assertRegex(d, r"^[a-z0-9][a-z0-9+.-]+$")

    def test_build_script_merges_component_deps(self):
        text = rd(os.path.join(SCRIPTS, "build_rootfs.sh"))
        self.assertIn("altura/shell/deps.txt", text)
        self.assertIn("altura/brandboot/deps.txt", text)
        self.assertIn("for c in shell brandboot installer", text)
        self.assertIn('APT::Install-Recommends "false"', text)

    def test_keyrings_readable_by_apt_sandbox_user(self):
        # apt checks signatures as _apt; a 0700 mktemp directory made every key "not available"
        # on GitHub's runners (CI run 51304250125)
        text = rd(os.path.join(SCRIPTS, "build_rootfs.sh"))
        self.assertIn('chmod 0755 "$work"', text)
        self.assertIn('chmod 0755 "$work/trusted"', text)
        self.assertIn('chmod 0644 "$work"/trusted/*.gpg', text)
        self.assertLess(text.index('chmod 0755 "$work"'), text.index("mmdebstrap\n"))
        src = rd(os.path.join(SCRIPTS, "debian_sources.sh"))
        self.assertIn('chmod 0755 "$A"', src)
        self.assertIn('chmod 0644 "$A"/etc/apt/trusted.gpg.d/*.gpg', src)


class Pins(unittest.TestCase):
    def test_snapshot_keys(self):
        ts = conf("timestamp")
        self.assertRegex(ts, r"^\d{8}T\d{6}Z$")
        self.assertEqual(conf("suite"), "trixie")
        self.assertIn(ts, conf("snapshot_debian"))
        self.assertIn(ts, conf("snapshot_security"))
        self.assertRegex(conf("keyring_sha256"), r"^[0-9a-f]{64}$")
        self.assertEqual(conf("components"), "main contrib non-free-firmware")

    def sha(self, rel):
        with open(os.path.join(RFS, rel), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    def test_waydroid_key_pinned(self):
        self.assertEqual(self.sha(conf("waydroid_key")), conf("waydroid_key_sha256"))
        self.assertRegex(conf("waydroid_key_fingerprint"), r"^[0-9A-F]{40}$")

    def gpg_fprs(self, data):
        if not shutil.which("gpg"):
            skip_or_fail("gpg not installed")
        with tempfile.TemporaryDirectory() as home:
            r = subprocess.run(["gpg", "--homedir", home, "--show-keys", "--with-colons"], input=data,
                               capture_output=True, check=True)
        return re.findall(rb"^fpr:+([0-9A-F]{40}):", r.stdout, re.M)

    def test_waydroid_key_fingerprint(self):
        with open(os.path.join(RFS, conf("waydroid_key")), "rb") as f:
            fprs = self.gpg_fprs(f.read())
        self.assertIn(conf("waydroid_key_fingerprint").encode(), fprs)

    def test_flathub_repo_file(self):
        import base64
        with open(os.path.join(RFS, conf("flathub_repo_file"))) as f:
            text = f.read()
        self.assertIn("Url=https://dl.flathub.org/repo/", text)
        key = re.search(r"^GPGKey=(\S+)$", text, re.M).group(1)
        fprs = self.gpg_fprs(base64.b64decode(key))
        self.assertIn(conf("flathub_key_fingerprint").encode(), fprs)


class Overlay(unittest.TestCase):
    def read(self, rel, base=OVERLAY):
        with open(os.path.join(base, rel)) as f:
            return f.read()

    def unit(self, rel):
        cp = configparser.ConfigParser(strict=False, interpolation=None)
        cp.optionxform = str
        cp.read_string(self.read(rel))
        return cp

    def test_boottest_unit(self):
        u = self.unit("usr/lib/systemd/system/altura-boottest.service")
        self.assertEqual(u["Unit"]["ConditionKernelCommandLine"], "altura.boottest=1")
        self.assertEqual(u["Service"]["Type"], "simple")
        self.assertEqual(u["Install"]["WantedBy"], "multi-user.target")
        # the early plymouth check runs before plymouth is told to quit
        self.assertIn("--early", u["Service"]["ExecStartPre"])
        self.assertIn("plymouth-quit.service", u["Unit"]["Before"])

    def test_boottest_reports_every_contract_key(self):
        text = self.read("usr/libexec/altura/altura-boottest")
        for key in ("kernel", "systemd_ready", "brand_vendor", "brand_product", "brand_logo",
                    "plymouth_theme", "shell_ready", "wine", "binderfs", "flatpak",
                    "waydroid_installed", "done"):
            self.assertRegex(text, rf'\bbt "?{key}"? ', key)
        for key in ("plymouth_running", "plymouth_unit", "cmdline", "shell_alive", "shell_alive_end"):
            self.assertRegex(text, rf'\bbt "?{key}"? ', key)
        # 1.1: which logo source the splash used, and the firmware type (boottest.py checks both)
        for key, field in (("brand_logo_source", "logo_source"), ("brand_firmware", "firmware"),
                           ("brand_reason", "reason"), ("brand_bgrt", "bgrt")):
            self.assertIn(f'bt {key} "$(json_get /run/altura/brand.json {field})"', text)
        # on an installed system (automated install test) the desktop user is uid 1000
        self.assertIn("id -nu 1000", text)
        self.assertIn("plymouth --ping", text)
        self.assertIn("pgrep -u \"$LIVE_USER\" -f 'altura_shell'", text)
        self.assertIn("ALTURA-BT %s %s", text)
        self.assertIn("/dev/ttyS0", text)
        # the shell's ready file is read from the live user's runtime dir, not root's
        self.assertIn('/run/user/$uid/altura-shell.ready', text)

    def test_shell_scripts_syntax(self):
        for rel in ("usr/libexec/altura/altura-boottest", "usr/libexec/altura/greetd-launch",
                    "usr/libexec/altura/altura-live-installer", "usr/libexec/altura/altura-broadcom-wl",
                    "usr/libexec/altura/altura-rfkill-check"):
            path = os.path.join(OVERLAY, rel)
            self.assertTrue(os.access(path, os.X_OK), rel)
            subprocess.run(["sh", "-n", path], check=True)

    def test_greetd_configs(self):
        if tomllib is None:
            skip_or_fail("tomllib needs Python 3.11")
        live = tomllib.loads(self.read("etc/greetd/altura-live.toml"))
        inst = tomllib.loads(self.read("etc/greetd/config.toml"))
        self.assertEqual(live["initial_session"]["user"], "altura")
        self.assertTrue(live["initial_session"]["command"].endswith("altura-session"))
        self.assertNotIn("initial_session", inst)
        for c in (live, inst):
            self.assertEqual(c["default_session"]["user"], "_greetd")
            self.assertIn("gtkgreet", c["default_session"]["command"])
            self.assertIn("altura-session", c["default_session"]["command"])
        launch = self.read("usr/libexec/altura/greetd-launch")
        self.assertIn("boot=live", launch)
        drop = self.unit("etc/systemd/system/greetd.service.d/altura.conf")
        self.assertIn("/usr/libexec/altura/greetd-launch", drop["Service"]["ExecStart"])

    def test_live_only_admin_rights(self):
        self.assertIn("altura ALL=(ALL:ALL) NOPASSWD: ALL", self.read("etc/sudoers.d/altura-live"))
        rule = self.read("etc/polkit-1/rules.d/49-altura-live.rules")
        self.assertIn('subject.user == "altura"', rule)
        if shutil.which("visudo"):
            subprocess.run(["visudo", "-cf", os.path.join(OVERLAY, "etc/sudoers.d/altura-live")],
                           check=True, capture_output=True)

    def test_installer_removes_live_only_files(self):
        config = rd(os.path.join(REPO, "altura", "installer", "src", "altura_installer", "backend", "config.py"))
        for rel in ("etc/sudoers.d/altura-live", "etc/polkit-1/rules.d/49-altura-live.rules",
                    "etc/greetd/altura-live.toml", "usr/libexec/altura/altura-live-installer",
                    "usr/lib/systemd/system/altura-live-installer.service"):
            self.assertTrue(os.path.exists(os.path.join(OVERLAY, rel)), rel)
            self.assertIn('"/' + rel + '"', config)
        # the launcher and its desktop entry come from altura/installer (make install), not the overlay
        self.assertIn('"/usr/share/applications/altura-installer.desktop"', config)
        self.assertFalse(os.path.exists(os.path.join(OVERLAY, "usr/bin/altura-installer")))
        self.assertFalse(os.path.exists(os.path.join(OVERLAY, "usr/share/applications/altura-installer.desktop")))

    def test_grub_defaults_keep_installer_cmdline(self):
        text = self.read("etc/default/grub.d/altura.cfg")
        self.assertIn('GRUB_DISTRIBUTOR="Altura OS"', text)
        # the installer's own drop-in (zz-altura-installer.cfg) writes the kernel command line;
        # the image's defaults must not set it
        self.assertNotRegex(text, r"(?m)^GRUB_CMDLINE_LINUX")

    def test_desktop_entry(self):
        path = os.path.join(REPO, "altura", "installer", "data", "applications", "altura-installer.desktop")
        cp = configparser.ConfigParser(interpolation=None)
        cp.optionxform = str
        cp.read_string(rd(path))
        e = cp["Desktop Entry"]
        self.assertEqual(e["Exec"], "altura-installer")
        self.assertEqual(e["Name"], "Install Altura OS")
        if shutil.which("desktop-file-validate"):
            subprocess.run(["desktop-file-validate", path], check=True)


class Hooks(unittest.TestCase):
    def test_hooks_order_and_syntax(self):
        hooks = sorted(os.listdir(os.path.join(RFS, "hooks")))
        self.assertEqual(hooks, ["10-identity.sh", "20-live-user.sh", "30-apps.sh", "40-services.sh",
                                 "90-cleanup.sh"])
        for h in hooks:
            subprocess.run(["sh", "-n", os.path.join(RFS, "hooks", h)], check=True)

    def test_services_hook(self):
        text = rd(os.path.join(RFS, "hooks", "40-services.sh"))
        self.assertIn("install-hook.sh --no-initramfs", text)
        self.assertIn("altura-boottest.service", text)
        self.assertIn("plymouth-set-default-theme)\" = altura-glass", text)

    def test_cleanup_hook_removes_build_apt_settings(self):
        text = rd(os.path.join(RFS, "hooks", "90-cleanup.sh"))
        self.assertIn("/etc/apt/apt.conf.d/99mmdebstrap", text)
        self.assertIn("/etc/dpkg/dpkg.cfg.d/99mmdebstrap", text)
        self.assertIn("Check-Valid-Until", text)

    def test_hooks_do_not_hide_enable_errors(self):
        for h in os.listdir(os.path.join(RFS, "hooks")):
            for line in rd(os.path.join(RFS, "hooks", h)).splitlines():
                if line.strip().startswith("systemctl enable"):
                    self.assertNotIn("|| true", line, h)

    def test_apps_hook(self):
        text = rd(os.path.join(RFS, "hooks", "30-apps.sh"))
        self.assertIn("flatpak remote-add --system", text)
        self.assertIn("https://deb.debian.org/debian", text)
        self.assertIn("Signed-By: /usr/share/keyrings/altura-waydroid.gpg", text)

    def test_no_android_images_preloaded(self):
        for rel in ("hooks", "overlay"):
            for d, _, names in os.walk(os.path.join(RFS, rel)):
                for n in names:
                    p = os.path.join(d, n)
                    try:
                        text = rd(p)
                    except UnicodeDecodeError:
                        continue
                    # no command (comments may mention it) may set Waydroid up at build time
                    self.assertNotRegex(text, r"(?m)^\s*[^#\s][^#\n]*waydroid init", p)


class InstallerRequirements(unittest.TestCase):
    """1.1 uses Altura OS's own installer (altura/installer, tested by test_installer_*.py); its
    minimum disk size must match what the docs promise (a 32 GB disk, 4 GB of RAM)."""
    def test_requirements_match_docs(self):
        plan = rd(os.path.join(REPO, "altura", "installer", "src", "altura_installer", "plan.py"))
        m = re.search(r"(?m)^MIN_DISK_BYTES = (\d+)", plan)
        self.assertIsNotNone(m)
        self.assertLessEqual(int(m.group(1)), 32 * 10**9)
        version = rd(os.path.join(REPO, "altura", "VERSION")).strip()
        for doc in ("docs/altura/install.md", f"docs/releases/altura-os-{version}.md"):
            text = rd(os.path.join(REPO, doc))
            self.assertIn("32 GB", text, doc)
            self.assertIn("4 GB", text, doc)
        self.assertFalse(os.path.isdir(os.path.join(REPO, "altura", "installer", "root")),
                         "the 1.0 Calamares tree is gone")


class GrubMenu(unittest.TestCase):
    def setUp(self):
        self.cfg = load("make_grub_cfg").make("1.0")

    def entries(self, text):
        return re.findall(r'menuentry "([^"]+)" --id (\S+) \{\n\s+linux /live/vmlinuz ([^\n]*)', text)

    def test_menu(self):
        main, _, test_block = self.cfg.partition("# Boot test hook")
        e = self.entries(main)
        self.assertEqual([x[0] for x in e], ["Altura OS 1.0 (Live)", "Altura OS 1.0 (Live, safe graphics)",
                                             "Install Altura OS 1.0"])
        for title, _, args in e:
            self.assertIn("boot=live", args)
            self.assertIn("quiet splash", args)
            self.assertNotIn("altura.boottest", args)
            self.assertNotIn("console=ttyS0", args)
        self.assertIn("nomodeset", e[1][2])
        self.assertIn("altura.install=1", e[2][2])
        self.assertIn('menuentry "UEFI firmware settings"', main)

    def test_boottest_entry_hidden_behind_smbios(self):
        _, _, block = self.cfg.partition("# Boot test hook")
        self.assertIn("if smbios --type 11 --get-string 4 --set altura_oem; then true; fi", block)
        self.assertIn('if [ "$altura_oem" = "altura.boottest=1" ]; then', block)
        e = self.entries(block)
        self.assertEqual(len(e), 1)
        self.assertIn("altura.boottest=1", e[0][2])
        self.assertIn("plymouth.ignore-serial-consoles", e[0][2])
        self.assertIn("set default=boottest", block)
        # the boot test boots what users boot: the Live entry's arguments plus the test ones
        live = self.entries(self.cfg.partition("# Boot test hook")[0])[0][2]
        self.assertTrue(e[0][2].startswith(live + " "), (live, e[0][2]))
        self.assertTrue(block.rstrip().endswith("fi"))

    def test_theme_and_fonts(self):
        self.assertIn("set theme=$prefix/themes/altura/theme.txt", self.cfg)
        self.assertLess(self.cfg.index('set gfxterm_font="Altura Regular 16"'), self.cfg.index("terminal_output gfxterm"))
        self.assertNotIn("all_video", self.cfg)  # GRUB's planar vga driver would block VBE
        self.assertIn("loadfont", self.cfg)


class GrubTheme(unittest.TestCase):
    def test_theme_generation(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            skip_or_fail("Pillow not installed")
        mod = load("make_grub_theme")
        with tempfile.TemporaryDirectory() as d:
            mod.main(["--repo", REPO, "--out", d, "--version", "1.0"])
            names = set(os.listdir(d))
            for f in ["background.png", "logo.png", "theme.txt"] + \
                    [f"{p}_{s}.png" for p in ("menu", "select") for s in ("nw", "n", "ne", "w", "c", "e", "sw", "s", "se")]:
                self.assertIn(f, names)
            theme = rd(os.path.join(d, "theme.txt"))
            self.assertIn('desktop-image: "background.png"', theme)
            self.assertIn("Altura OS 1.0", theme)
            fonts = set(re.findall(r'"(Altura Regular \d+)"', theme))
            self.assertEqual(fonts, {"Altura Regular 16", "Altura Regular 20", "Altura Regular 28"})
            from PIL import Image
            with Image.open(os.path.join(d, "background.png")) as im:
                self.assertEqual(im.size, (1920, 1080))
        fonts_sh = rd(os.path.join(SCRIPTS, "make_grub_fonts.sh"))
        self.assertIn("-n Altura", fonts_sh)
        # the font's licence travels with the converted fonts (ISO and installed systems)
        self.assertIn("FONT-LICENSE.txt", fonts_sh)
        self.assertIn("/usr/share/doc/$PKG/copyright", fonts_sh)
        for s in ("16", "20", "28"):
            self.assertIn(s, fonts_sh)


class Scripts(unittest.TestCase):
    SH = ["build_rootfs.sh", "customize_rootfs.sh", "build_iso.sh", "make_grub_fonts.sh", "debian_sources.sh"]
    PY = ["boottest.py", "installtest.py", "make_grub_cfg.py", "make_grub_theme.py", "release_assets.py"]

    def test_executable_and_syntax(self):
        for s in self.SH:
            p = os.path.join(SCRIPTS, s)
            self.assertTrue(os.access(p, os.X_OK), s)
            subprocess.run(["bash", "-n", p], check=True)
        for s in self.PY:
            p = os.path.join(SCRIPTS, s)
            self.assertTrue(os.access(p, os.X_OK), s)
            compile(rd(p), p, "exec")

    def test_shellcheck(self):
        if not shutil.which("shellcheck"):
            skip_or_fail("shellcheck not installed")
        files = [os.path.join(SCRIPTS, s) for s in self.SH] + \
            [os.path.join(RFS, "hooks", h) for h in sorted(os.listdir(os.path.join(RFS, "hooks")))]
        subprocess.run(["shellcheck"] + files, check=True)
        sh = [os.path.join(OVERLAY, "usr/libexec/altura", f) for f in sorted(os.listdir(os.path.join(OVERLAY, "usr/libexec/altura")))]
        subprocess.run(["shellcheck", "-s", "sh"] + sh, check=True)

    def test_iso_script_contract(self):
        text = rd(os.path.join(SCRIPTS, "build_iso.sh"))
        self.assertIn("--grub2-mbr", text)
        self.assertIn("-append_partition 2 28732ac11ff8d211ba4b00a0c93ec93b", text)
        self.assertIn("-O x86_64-efi", text)
        self.assertIn("-O i386-pc-eltorito", text)
        self.assertIn("EFI/BOOT/BOOTX64.EFI", text)
        self.assertIn("smbios", text)
        self.assertNotIn("shim", text.replace("No shim", "").replace("no shim", ""))
        self.assertIn("2147483648", text)

    def test_debian_sources_script(self):
        text = rd(os.path.join(SCRIPTS, "debian_sources.sh"))
        self.assertIn("deb-src", text)
        self.assertIn("keyring_sha256", text)
        self.assertIn("apt-get -q -q source --download-only", text)
        self.assertIn("1992294400", text)  # parts below GitHub's 2 GiB asset limit
        # the kernel and the Waydroid packages are left out (their source is attached separately)
        self.assertIn("waydroid_packages", text)
        self.assertIn("-altura$/", text)
        wf = rd(os.path.join(REPO, ".github", "workflows", "altura-os.yml"))
        self.assertIn("scripts/altura/debian_sources.sh", wf)
        self.assertIn("--debian-src-dir", wf)
        self.assertIn("--waydroid-src-dir", wf)

    def test_rootfs_script_contract(self):
        text = rd(os.path.join(SCRIPTS, "customize_rootfs.sh"))
        self.assertIn("linux-image-*-altura_*_amd64.deb", text)
        self.assertIn('make -s -C "$REPO/altura/shell" install DESTDIR="$ROOT"', text)
        # dynamic: the image's own Debian C library, not a static copy of the build host's
        self.assertIn('make -s -C "$REPO/altura/brandboot" install DESTDIR="$ROOT" STATIC=0', text)
        self.assertIn("in_root /usr/libexec/altura/altura-brandglass", text)
        self.assertIn(".packages.txt", text)


class ReleaseAssets(unittest.TestCase):
    def setUp(self):
        self.mod = load("release_assets")
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def make_inputs(self, result="pass", notes="# Altura OS 1.0\n\n> BOOT_TEST_RESULT\n"):
        t = self.tmp
        repo = os.path.join(t, "repo")
        for d in ("altura/iso", "altura/shell/x", "scripts/altura", "tests/altura", "docs/releases"):
            os.makedirs(os.path.join(repo, d))
        wr(os.path.join(repo, "altura/VERSION"), "1.0\n")
        wr(os.path.join(repo, "altura/iso/NOTICE.txt"), "notice\n")
        wr(os.path.join(repo, "altura/shell/x/a.py"), "print(1)\n")
        os.makedirs(os.path.join(repo, "altura/shell/x/__pycache__"))
        wr(os.path.join(repo, "altura/shell/x/__pycache__/a.pyc"), "junk")
        wr(os.path.join(repo, "docs/releases/altura-os-1.0.md"), notes)
        iso = os.path.join(t, "iso")
        os.makedirs(iso)
        with open(os.path.join(iso, "AlturaOS-1.0-x86_64.iso"), "wb") as f:
            f.write(os.urandom(3000))
        for n in ("packages.txt", "sources.txt", "iso.json"):
            wr(os.path.join(iso, f"AlturaOS-1.0-x86_64.{n}"), "x\n")
        k = os.path.join(t, "kernel")
        os.makedirs(k)
        for n in ("config-6.18.70-altura", "kernel-build.json", "kernel-source.txt"):
            wr(os.path.join(k, n), "k\n")
        tarball = os.path.join(t, "linux-6.18.70.tar.xz")
        wr(tarball, "src")
        bt = os.path.join(t, "bt")
        os.makedirs(bt)
        wr(os.path.join(bt, "uefi-desktop.png"), "png")
        wr(os.path.join(bt, "boot-test.json"), json.dumps(
            {"result": result, "sentence": "Boot test passed in QEMU (KVM).",
             "runs": [{"screenshots": [{"file": "uefi-desktop.png"}], "serial_log": "uefi-serial.log"}]}))
        wr(os.path.join(bt, "uefi-serial.log"), "ALTURA-BT done 1\n")
        wr(os.path.join(bt, "boot-test.md"), "# details\n")
        return ["--repo", repo, "--iso-dir", iso, "--kernel-dir", k, "--boot-test-dir", bt,
                "--kernel-tarball", tarball, "--out", os.path.join(t, "out"),
                "--notes-out", os.path.join(t, "notes.md")]

    def test_assemble(self):
        args = self.make_inputs()
        self.assertEqual(self.mod.main(args), 0)
        out = os.path.join(self.tmp, "out")
        names = set(os.listdir(out))
        for n in ("AlturaOS-1.0-x86_64.iso", "SHA256SUMS", "NOTICE.txt", "AlturaOS-1.0-sources.tar.xz",
                  "linux-6.18.70.tar.xz", "config-6.18.70-altura", "kernel-build.json", "kernel-source.txt",
                  "boot-test.json", "boot-test.md", "boot-test-uefi-desktop.png", "boot-test-uefi-serial.log",
                  "AlturaOS-1.0-x86_64.packages.txt"):
            self.assertIn(n, names)
        notes = rd(os.path.join(self.tmp, "notes.md"))
        self.assertIn("> Boot test passed in QEMU (KVM).", notes)
        self.assertNotIn("BOOT_TEST_RESULT", notes)
        sums = rd(os.path.join(out, "SHA256SUMS")).splitlines()
        self.assertEqual(len(sums), len(names) - 1)
        import tarfile
        with tarfile.open(os.path.join(out, "AlturaOS-1.0-sources.tar.xz")) as tar:
            members = tar.getnames()
        self.assertIn("AlturaOS-1.0-sources/altura/shell/x/a.py", members)
        self.assertFalse([m for m in members if "__pycache__" in m])

    def install_test_dir(self, passed=True):
        it = os.path.join(self.tmp, "it")
        os.makedirs(it)
        wr(os.path.join(it, "install-test.json"), json.dumps(
            {"accel": "kvm", "passed": passed,
             "runs": [{"name": "uefi", "firmware": "uefi", "passed": passed},
                      {"name": "bios", "firmware": "bios", "passed": True}]}))
        wr(os.path.join(it, "install-test.md"), "# install details\n")
        wr(os.path.join(it, "uefi-grub-menu.png"), "png")
        wr(os.path.join(it, "uefi-boot-serial.log"), "log")
        return it

    def test_install_test_attached_and_in_notes(self):
        args = self.make_inputs(notes="# Altura OS 1.0\n\n> BOOT_TEST_RESULT\n> INSTALL_TEST_RESULT\n")
        it = self.install_test_dir()
        self.assertEqual(self.mod.main(args + ["--install-test-dir", it]), 0)
        names = set(os.listdir(os.path.join(self.tmp, "out")))
        for n in ("install-test.json", "install-test.md", "install-test-uefi-grub-menu.png",
                  "install-test-uefi-boot-serial.log"):
            self.assertIn(n, names)
        notes = rd(os.path.join(self.tmp, "notes.md"))
        self.assertNotIn("INSTALL_TEST_RESULT", notes)
        self.assertIn("> Install test passed in QEMU (KVM, BIOS and UEFI)", notes)
        self.assertIn("## Install test of this build (QEMU)", notes)
        self.assertIn("# install details", notes)

    def test_install_test_must_pass_and_notes_need_placeholder(self):
        args = self.make_inputs(notes="# Altura OS 1.0\n\n> BOOT_TEST_RESULT\n> INSTALL_TEST_RESULT\n")
        with self.assertRaises(SystemExit):
            self.mod.main(args + ["--install-test-dir", self.install_test_dir(passed=False)])
        shutil.rmtree(os.path.join(self.tmp, "it"))
        wr(os.path.join(self.tmp, "repo", "docs/releases/altura-os-1.0.md"), "# x\n\n> BOOT_TEST_RESULT\n")
        with self.assertRaises(SystemExit):
            self.mod.main(args + ["--install-test-dir", self.install_test_dir()])

    def test_sources_headers_and_waydroid(self):
        args = self.make_inputs()
        t = self.tmp
        wr(os.path.join(t, "kernel", "linux-headers-6.18.70-altura_6.18.70-altura1_amd64.deb"), "h")
        ds = os.path.join(t, "dsrc")
        os.makedirs(ds)
        wr(os.path.join(ds, "AlturaOS-1.0-x86_64.debian-sources.txt"), "sed\t4.9\tsed_4.9.dsc\t00\n")
        wr(os.path.join(ds, "AlturaOS-1.0-x86_64.debian-sources.part00.tar"), "tar")
        ws = os.path.join(t, "wsrc")
        os.makedirs(ws)
        wr(os.path.join(ws, "waydroid-1.6.3-source.tar.gz"), "w")
        wr(os.path.join(t, "repo", "LICENSE"), "licence text\n")
        self.assertEqual(self.mod.main(args + ["--debian-src-dir", ds, "--waydroid-src-dir", ws]), 0)
        names = set(os.listdir(os.path.join(t, "out")))
        for n in ("AlturaOS-1.0-x86_64.debian-sources.txt", "AlturaOS-1.0-x86_64.debian-sources.part00.tar",
                  "waydroid-1.6.3-source.tar.gz", "linux-headers-6.18.70-altura_6.18.70-altura1_amd64.deb"):
            self.assertIn(n, names)
        self.assertFalse(os.listdir(ds))  # moved, not copied (several GB)
        import tarfile
        with tarfile.open(os.path.join(t, "out", "AlturaOS-1.0-sources.tar.xz")) as tar:
            self.assertIn("AlturaOS-1.0-sources/LICENSE", tar.getnames())
        sums = rd(os.path.join(t, "out", "SHA256SUMS"))
        self.assertIn("AlturaOS-1.0-x86_64.debian-sources.part00.tar", sums)

    def test_debian_sources_must_be_complete(self):
        args = self.make_inputs()
        ds = os.path.join(self.tmp, "dsrc")
        os.makedirs(ds)
        with self.assertRaises(SystemExit):
            self.mod.main(args + ["--debian-src-dir", ds])

    def test_split_large_iso(self):
        args = self.make_inputs()
        self.mod.LIMIT, self.mod.PART = 1000, 1024
        try:
            self.mod.main(args)
        finally:
            self.mod.LIMIT, self.mod.PART = 2 * 1024 ** 3 - 1, 1900 * 1024 ** 2
        out = os.path.join(self.tmp, "out")
        parts = sorted(n for n in os.listdir(out) if ".iso.part" in n)
        self.assertEqual(parts, [f"AlturaOS-1.0-x86_64.iso.part{i:02d}" for i in range(3)])
        self.assertNotIn("AlturaOS-1.0-x86_64.iso", os.listdir(out))
        joined = b"".join(rd(os.path.join(out, p), "rb") for p in parts)
        orig = rd(os.path.join(self.tmp, "iso", "AlturaOS-1.0-x86_64.iso"), "rb")
        self.assertEqual(joined, orig)
        self.assertIn(hashlib.sha256(orig).hexdigest(), rd(os.path.join(out, "JOIN-ISO.txt")))

    def test_refuses_failed_boot_test(self):
        with self.assertRaises(SystemExit):
            self.mod.main(self.make_inputs(result="fail"))

    def test_notes_need_placeholder(self):
        with self.assertRaises(SystemExit):
            self.mod.main(self.make_inputs(notes="# no placeholder\n"))


if __name__ == "__main__":
    unittest.main()


# ---- Altura OS 1.1: Wi-Fi hardware, rfkill, own installer, boot menu -----------------------------

def dconf(key):
    with open(os.path.join(RFS, "drivers.txt")) as f:
        for line in f:
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip()
    return None


class FakeSys:
    """A tiny fake /sys tree for the overlay's hardware scripts."""

    def __init__(self, root):
        self.root = root
        self.sys = os.path.join(root, "sys")
        os.makedirs(os.path.join(self.sys, "bus/pci/devices"))
        os.makedirs(os.path.join(self.sys, "class/rfkill"))

    def pci(self, addr, vendor, device, cls="0x028000", driver=None, phy=False, phy_below=""):
        d = os.path.join(self.sys, "devices/pci0000:00", addr)
        os.makedirs(d)
        wr(os.path.join(d, "vendor"), vendor + "\n")
        wr(os.path.join(d, "device"), device + "\n")
        wr(os.path.join(d, "class"), cls + "\n")
        os.symlink(d, os.path.join(self.sys, "bus/pci/devices", addr))
        if driver:
            dd = os.path.join(self.sys, "bus/pci/drivers", driver)
            os.makedirs(dd, exist_ok=True)
            wr(os.path.join(dd, "unbind"), "")
            os.symlink(dd, os.path.join(d, "driver"))
        if phy:
            os.makedirs(os.path.join(d, phy_below, "ieee80211", "phy0"))
        return d

    def rfkill(self, idx, name, rtype, hard, soft, subsystem, driver=None, module=None):
        dev = os.path.join(self.sys, "devices/fake", name)
        os.makedirs(dev)
        sub = os.path.join(self.sys, "fakebus", subsystem)
        os.makedirs(sub, exist_ok=True)
        os.symlink(sub, os.path.join(dev, "subsystem"))
        if driver:
            dd = os.path.join(self.sys, "fakedrivers", driver)
            os.makedirs(dd)
            os.symlink(dd, os.path.join(dev, "driver"))
            if module:
                md = os.path.join(self.sys, "module", module)
                os.makedirs(md)
                os.symlink(md, os.path.join(dd, "module"))
        r = os.path.join(self.sys, "class/rfkill", f"rfkill{idx}")
        os.makedirs(r)
        for k, v in (("name", name), ("type", rtype), ("hard", hard), ("soft", soft)):
            wr(os.path.join(r, k), f"{v}\n")
        os.symlink(dev, os.path.join(r, "device"))


class WifiDrivers(unittest.TestCase):
    def test_firmware_packages(self):
        pk = words(os.path.join(RFS, "packages.txt"))
        for p in ("firmware-atheros", "firmware-iwlwifi", "firmware-realtek", "firmware-brcm80211",
                  "firmware-misc-nonfree", "firmware-mediatek", "firmware-libertas",
                  "firmware-ath9k-htc", "wireless-regdb", "network-manager", "wpasupplicant",
                  "iw", "rfkill", "bluez"):
            self.assertIn(p, pk)
        # b43 firmware cannot be redistributed; its installer downloads at install time
        self.assertNotIn("firmware-b43-installer", pk)
        # the wl driver package is never installed into the image (its global blacklist of
        # b43/bcma/ssb/brcmsmac/brcmfmac would break other Broadcom cards); only its source is used
        self.assertNotIn("broadcom-sta-dkms", pk)
        self.assertNotIn("dkms", pk)

    def test_trixie_index_names(self):
        """Every package name is in Debian 13 (checked when the index is cached locally)."""
        idx = os.environ.get("ALTURA_TRIXIE_INDEX")
        if not idx:
            self.skipTest("set ALTURA_TRIXIE_INDEX=<dir with Packages files> to check names")
        names = set()
        for f in os.listdir(idx):
            with open(os.path.join(idx, f), errors="replace") as fh:
                names.update(line[9:].strip() for line in fh if line.startswith("Package: "))
        # (the index is amd64; ":i386" packages and Waydroid's repository are not checked)
        missing = [p for p in words(os.path.join(RFS, "packages.txt"))
                   if p != "waydroid" and not p.endswith(":i386") and p not in names]
        self.assertEqual(missing, [])

    def test_drivers_pin(self):
        self.assertEqual(dconf("broadcom_sta_package"), "broadcom-sta-dkms")
        self.assertEqual(dconf("broadcom_sta_suite"), "trixie-backports")
        self.assertEqual(dconf("broadcom_sta_component"), "non-free")
        self.assertRegex(dconf("broadcom_sta_version"), r"^6\.30\.223\.271-\d+~bpo13\+\d+$")
        self.assertRegex(dconf("broadcom_sta_sha256"), r"^[0-9a-f]{64}$")
        self.assertIn(dconf("broadcom_sta_version"), dconf("broadcom_sta_source"))
        self.assertEqual(dconf("build_only_packages").split()[:2], ["gcc", "make"])
        b = rd(os.path.join(SCRIPTS, "build_rootfs.sh"))
        self.assertIn('"deb [arch=amd64] $deb $(dconf broadcom_sta_suite) $(dconf broadcom_sta_component)"', b)
        self.assertIn("hook-build-tools.sh", b)
        self.assertIn("build-only.list", b)
        self.assertIn("sha256sum -c", b[b.index("hook-build-tools.sh"):])
        self.assertLess(b.index("hook-build-tools.sh' "), b.index('"${cache_args[@]}"\n\t\t# grub'))

    def test_wl_built_and_toolchain_removed(self):
        c = rd(os.path.join(SCRIPTS, "customize_rootfs.sh"))
        self.assertIn('linux-headers-${KVER}_*_amd64.deb', c)
        self.assertIn('make -s -C "/lib/modules/$KVER/build" M=/tmp/altura-wl/src', c)
        self.assertIn('"$ROOT/lib/modules/$KVER/updates/dkms/wl.ko"', c)
        self.assertIn('in_root depmod "$KVER"', c)
        # the package is unpacked, never installed: its modprobe.d blacklist must not land
        self.assertIn('dpkg-deb -x "${WLDEBS[0]}"', c)
        self.assertNotIn("broadcom-sta-dkms.conf", c.replace("rm -f \"$ROOT/etc/modprobe.d/broadcom-sta-dkms.conf\"", ""))
        self.assertIn('in_root dpkg --purge "linux-headers-$KVER"', c)
        self.assertIn('purge "${BUILDONLY[@]}"', c)
        self.assertIn("a compiler or make is still installed", c)
        # licence accompanies the binary; record for the sources file
        self.assertIn("/usr/share/doc/altura-broadcom-wl/copyright", c)
        self.assertIn("broadcom-wl.ids", c)
        self.assertIn("14e4:4365", c)
        # the build happens before the brand splash / overlay / hooks, the cleanup checks gcc
        self.assertLess(c.index("1c. Broadcom"), c.index("---- 2. our components"))

    def test_no_global_broadcom_blacklist(self):
        md = os.path.join(OVERLAY, "etc/modprobe.d")
        blacklisted = []
        for f in os.listdir(md):
            for line in rd(os.path.join(md, f)).splitlines():
                parts = line.split("#", 1)[0].split()
                if parts[:1] == ["blacklist"]:
                    blacklisted.append(parts[1])
                self.assertNotEqual(parts[:1], ["install"], f)
        self.assertEqual(blacklisted, ["wl"])
        for m in ("b43", "bcma", "ssb", "brcmsmac", "brcmfmac", "b43legacy"):
            self.assertNotIn(m, blacklisted)

    def test_wl_loader_rule_and_unit(self):
        rule = rd(os.path.join(OVERLAY, "usr/lib/udev/rules.d/70-altura-broadcom-wl.rules"))
        line = [x for x in rule.splitlines() if x and not x.startswith("#")]
        self.assertEqual(len(line), 1)
        for frag in ('ACTION=="add"', 'SUBSYSTEM=="pci"', 'ATTR{vendor}=="0x14e4"', 'ATTR{class}=="0x0280??"',
                     'TAG+="systemd"', 'ENV{SYSTEMD_WANTS}+="altura-broadcom-wl.service"'):
            self.assertIn(frag, line[0])
        cp = configparser.ConfigParser(strict=False, interpolation=None)
        cp.optionxform = str
        cp.read_string(rd(os.path.join(OVERLAY, "usr/lib/systemd/system/altura-broadcom-wl.service")))
        self.assertEqual(cp["Service"]["ExecStart"], "/usr/libexec/altura/altura-broadcom-wl")
        self.assertEqual(cp["Service"]["Type"], "oneshot")
        self.assertEqual(cp["Unit"]["ConditionPathExists"], "/usr/share/altura/drivers/broadcom-wl.ids")
        self.assertNotIn("Install", cp)  # started by udev only

    def run_wl(self, fs, cmdline="quiet splash", ids="14e4:4365\n14e4:4727\n"):
        wr(os.path.join(fs.root, "ids"), "# test list\n" + ids)
        wr(os.path.join(fs.root, "cmdline"), cmdline + "\n")
        log = os.path.join(fs.root, "modprobe.log")
        fake = os.path.join(fs.root, "modprobe")
        wr(fake, f'#!/bin/sh\necho "$@" >> {log}\n')
        os.chmod(fake, 0o755)
        env = dict(os.environ, ALTURA_SYSFS=fs.sys, ALTURA_CMDLINE=os.path.join(fs.root, "cmdline"),
                   ALTURA_RUN_DIR=os.path.join(fs.root, "run"), ALTURA_WL_IDS=os.path.join(fs.root, "ids"),
                   ALTURA_MODPROBE=fake, ALTURA_WL_WAIT="0")
        r = subprocess.run(["sh", os.path.join(OVERLAY, "usr/libexec/altura/altura-broadcom-wl")],
                           env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        state = os.path.join(fs.root, "run", "broadcom-wl")
        return (rd(log) if os.path.exists(log) else ""), (rd(state) if os.path.exists(state) else ""), r.stdout

    def test_wl_loader_bcm43142_held_by_bcma(self):
        with tempfile.TemporaryDirectory() as t:
            fs = FakeSys(t)
            fs.pci("0000:02:00.0", "0x14e4", "0x4365", driver="bcma-pci-bridge")
            fs.pci("0000:00:02.0", "0x8086", "0x0416", cls="0x030000")
            mp, state, _ = self.run_wl(fs)
            self.assertEqual(mp.split(), ["wl"])
            self.assertEqual(rd(os.path.join(fs.sys, "bus/pci/drivers/bcma-pci-bridge/unbind")).strip(), "0000:02:00.0")
            self.assertIn("device=0000:02:00.0 id=14e4:4365 previous_driver=bcma-pci-bridge action=wl-loaded", state)

    def test_wl_loader_leaves_working_in_kernel_driver(self):
        with tempfile.TemporaryDirectory() as t:
            fs = FakeSys(t)
            # b43 on the bcma bus below the PCI device made a Wi-Fi interface
            fs.pci("0000:03:00.0", "0x14e4", "0x4727", driver="bcma-pci-bridge", phy=True, phy_below="bcma0:1")
            mp, state, _ = self.run_wl(fs)
            self.assertEqual(mp, "")
            self.assertEqual(rd(os.path.join(fs.sys, "bus/pci/drivers/bcma-pci-bridge/unbind")), "")
            self.assertIn("action=none reason=in-kernel-driver-works", state)
            # altura.wl=force uses wl anyway; altura.wl=off never
            mp, state, _ = self.run_wl(fs, cmdline="quiet altura.wl=force")
            self.assertEqual(mp.split(), ["wl"])
        with tempfile.TemporaryDirectory() as t:
            fs = FakeSys(t)
            fs.pci("0000:02:00.0", "0x14e4", "0x4365")
            mp, state, out = self.run_wl(fs, cmdline="altura.wl=off quiet")
            self.assertEqual(mp, "")
            self.assertIn("altura.wl=off", out)

    def test_wl_loader_ignores_other_cards(self):
        with tempfile.TemporaryDirectory() as t:
            fs = FakeSys(t)
            fs.pci("0000:02:00.0", "0x168c", "0x0036")             # Atheros AR9565, no driver yet
            fs.pci("0000:03:00.0", "0x14e4", "0x43b1", driver="bcma-pci-bridge")  # not in the list
            fs.pci("0000:04:00.0", "0x8086", "0x08b1")             # Intel 7260
            mp, state, _ = self.run_wl(fs)
            self.assertEqual(mp, "")
            self.assertEqual(state, "")

    def run_rfkill(self, fs, cmdline="quiet splash"):
        wr(os.path.join(fs.root, "cmdline"), cmdline + "\n")
        log = os.path.join(fs.root, "calls.log")
        for name in ("modprobe", "rfkill"):
            p = os.path.join(fs.root, name)
            wr(p, f'#!/bin/sh\necho "{name} $*" >> {log}\n')
            os.chmod(p, 0o755)
        env = dict(os.environ, ALTURA_SYSFS=fs.sys, ALTURA_CMDLINE=os.path.join(fs.root, "cmdline"),
                   ALTURA_RUN_DIR=os.path.join(fs.root, "run"), ALTURA_RFKILL_WAIT="0",
                   ALTURA_MODPROBE=os.path.join(fs.root, "modprobe"), ALTURA_RFKILL=os.path.join(fs.root, "rfkill"))
        r = subprocess.run(["sh", os.path.join(OVERLAY, "usr/libexec/altura/altura-rfkill-check")],
                           env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        note = os.path.join(fs.root, "run", "rfkill-note")
        return (rd(note) if os.path.exists(note) else None), (rd(log) if os.path.exists(log) else "")

    def test_rfkill_platform_quirk_note(self):
        with tempfile.TemporaryDirectory() as t:
            fs = FakeSys(t)
            fs.rfkill(0, "example-wireless", "wlan", 1, 0, "platform", driver="example-wmi", module="example_wmi")
            fs.rfkill(1, "phy0", "wlan", 0, 0, "ieee80211")
            fs.rfkill(2, "hci0", "bluetooth", 0, 0, "bluetooth")
            note, calls = self.run_rfkill(fs)
            self.assertIsNotNone(note)
            kv = dict(line.split("=", 1) for line in note.splitlines())
            self.assertEqual(kv["state"], "platform-hard-block")
            self.assertEqual(kv["platform_rfkill"], "example-wireless")
            self.assertEqual(kv["platform_driver"], "example-wmi")
            self.assertEqual(kv["platform_module"], "example_wmi")
            self.assertEqual(kv["phy"], "phy0")
            self.assertEqual(kv["action"], "none")
            self.assertIn("blacklist example_wmi", kv["fix"])
            self.assertEqual(calls, "")  # nothing changed automatically
            note, calls = self.run_rfkill(fs, cmdline="quiet altura.rfkill_quirk=unload")
            self.assertIn("action=unloaded", note)
            self.assertEqual(calls.strip(), "modprobe -r example_wmi")

    def test_rfkill_real_hard_block_and_live_soft_block(self):
        with tempfile.TemporaryDirectory() as t:
            fs = FakeSys(t)
            # a real hardware switch: the card is hard-blocked too -> no quirk note
            fs.rfkill(0, "example-wireless", "wlan", 1, 0, "platform", driver="example-wmi")
            fs.rfkill(1, "phy0", "wlan", 1, 0, "ieee80211")
            note, _ = self.run_rfkill(fs)
            self.assertIsNone(note)
        with tempfile.TemporaryDirectory() as t:
            fs = FakeSys(t)
            fs.rfkill(3, "phy0", "wlan", 0, 1, "ieee80211")
            note, calls = self.run_rfkill(fs)  # installed system: the user's choice is kept
            self.assertEqual(calls, "")
            note, calls = self.run_rfkill(fs, cmdline="boot=live quiet splash")
            self.assertEqual(calls.strip(), "rfkill unblock 3")
            self.assertIsNone(note)

    def test_wifi_enabled_and_no_saved_rfkill_state(self):
        svc = rd(os.path.join(RFS, "hooks", "40-services.sh"))
        self.assertIn("WirelessEnabled=true", svc)
        self.assertIn("/var/lib/NetworkManager/NetworkManager.state", svc)
        self.assertIn("altura-rfkill-check.service", svc)
        self.assertIn("rm -rf /var/lib/systemd/rfkill", rd(os.path.join(RFS, "hooks", "90-cleanup.sh")))
        cp = configparser.ConfigParser(strict=False, interpolation=None)
        cp.read_string(rd(os.path.join(OVERLAY, "usr/lib/systemd/system/altura-rfkill-check.service")))
        self.assertEqual(cp["Service"]["ExecStart"], "/usr/libexec/altura/altura-rfkill-check")
        self.assertIn("systemd-rfkill.service", cp["Unit"]["After"])

    def test_hardware_notes_documented(self):
        readme = rd(os.path.join(RFS, "README.md"))
        for frag in ("168c:0036", "14e4:4365", "8086:08b1", "10ec:b723", "ath9k", "iwlwifi", "rtl8723be",
                     "/run/altura/rfkill-note", "altura.rfkill_quirk=unload", "altura.wl=off"):
            self.assertIn(frag, readme)


class OwnInstaller(unittest.TestCase):
    def test_calamares_gone(self):
        pk = words(os.path.join(RFS, "packages.txt"))
        for p in ("calamares", "qt6-wayland", "qt6-svg-plugins"):
            self.assertNotIn(p, pk)
        files = [os.path.join(SCRIPTS, "customize_rootfs.sh"), os.path.join(SCRIPTS, "build_rootfs.sh"),
                 os.path.join(RFS, "packages.txt")]
        for base in (os.path.join(RFS, "hooks"), OVERLAY):
            for dp, _, fn in os.walk(base):
                files += [os.path.join(dp, f) for f in fn]
        for f in files:
            with open(f, errors="replace") as fh:
                self.assertNotIn("calamares", fh.read().lower(), f)

    def test_installer_installed_by_make(self):
        c = rd(os.path.join(SCRIPTS, "customize_rootfs.sh"))
        self.assertIn('if [ -f "$REPO/altura/installer/Makefile" ]; then', c)
        self.assertIn('make -s -C "$REPO/altura/installer" install DESTDIR="$ROOT"', c)
        # after the overlay, so the installer's own files win
        self.assertLess(c.index('cp -RT --no-preserve=ownership "$RFS/overlay" "$ROOT"'),
                        c.index('make -s -C "$REPO/altura/installer" install'))

    def package_list(self, with_installer):
        text = rd(os.path.join(SCRIPTS, "build_rootfs.sh"))
        m = re.search(r"(?ms)^conf\(\) .*?^package_list\(\) \{.*?^\}\n", text)
        self.assertIsNotNone(m)
        with tempfile.TemporaryDirectory() as t:
            os.makedirs(os.path.join(t, "altura/rootfs"))
            wr(os.path.join(t, "altura/rootfs/packages.txt"), "# c\nsystemd\nos-prober  # x\n")
            wr(os.path.join(t, "altura/rootfs/snapshot.txt"), "waydroid_packages=waydroid=1.6.3 libgbinder=1.1.45\n")
            for comp, deps in (("shell", "labwc\nsystemd\n"), ("brandboot", "plymouth\n"),
                               ("installer", "python3-parted\nos-prober\n")):
                os.makedirs(os.path.join(t, "altura", comp))
                if comp != "installer" or with_installer:
                    wr(os.path.join(t, "altura", comp, "deps.txt"), deps)
            script = f"set -euo pipefail\nREPO='{t}'\nRFS='{t}/altura/rootfs'\n{m.group(0)}\npackage_list\n"
            r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True)
            return r.stdout.split()

    def test_installer_deps_merged(self):
        self.assertEqual(self.package_list(True), ["systemd", "os-prober", "labwc", "plymouth", "python3-parted",
                                                   "waydroid=1.6.3", "libgbinder=1.1.45"])
        self.assertEqual(self.package_list(False), ["systemd", "os-prober", "labwc", "plymouth",
                                                    "waydroid=1.6.3", "libgbinder=1.1.45"])


class BootMenu(unittest.TestCase):
    def test_installed_grub_defaults(self):
        text = rd(os.path.join(OVERLAY, "etc/default/grub.d/altura.cfg"))
        vals = dict(re.findall(r"(?m)^(GRUB_[A-Z_]+)=(.*)$", text))
        self.assertEqual(vals["GRUB_TIMEOUT"], "5")
        self.assertEqual(vals["GRUB_TIMEOUT_STYLE"], "menu")
        self.assertEqual(vals["GRUB_RECORDFAIL_TIMEOUT"], "5")
        self.assertEqual(vals["GRUB_DISABLE_OS_PROBER"], "false")
        self.assertTrue(vals["GRUB_GFXMODE"].startswith("auto"))
        for k in ("GRUB_HIDDEN_TIMEOUT", "GRUB_HIDDEN_TIMEOUT_QUIET", "GRUB_TERMINAL", "GRUB_TERMINAL_OUTPUT"):
            self.assertNotIn(k, vals)
        self.assertNotIn("hidden", text.replace("some distributions hide it", ""))

    def test_installer_dropin_matches_image_defaults(self):
        # the installer's zz-altura-installer.cfg (sourced last) repeats the image's values exactly
        text = rd(os.path.join(OVERLAY, "etc/default/grub.d/altura.cfg"))
        vals = {k: v.strip('"') for k, v in re.findall(r"(?m)^(GRUB_[A-Z_]+)=(.*)$", text)}
        sys_path = list(sys.path)
        sys.path.insert(0, os.path.join(REPO, "altura", "installer", "src"))
        try:
            import altura_installer.backend.config as icfg
        finally:
            sys.path[:] = sys_path
        for k in ("GRUB_TIMEOUT", "GRUB_TIMEOUT_STYLE", "GRUB_RECORDFAIL_TIMEOUT", "GRUB_DISABLE_OS_PROBER",
                  "GRUB_GFXMODE", "GRUB_DISTRIBUTOR"):
            self.assertEqual(icfg.GRUB_SETTINGS[k], vals[k], k)
        self.assertEqual(icfg.GRUB_THEME, vals["GRUB_THEME"])

    def test_live_menu_visible_on_both_platforms(self):
        cfg = load("make_grub_cfg").make("1.1")
        head = cfg[:cfg.index('if [ "$grub_platform" = "pc" ]')]
        self.assertIn("set timeout=5\n", head)
        self.assertIn("set timeout_style=menu\n", head)
        self.assertNotIn("timeout_style=hidden", cfg)
        self.assertNotIn("timeout_style=countdown", cfg)
        self.assertNotIn("set timeout=0", cfg)
        # BIOS: VESA modes every VBE BIOS has; UEFI: the firmware's GOP mode
        self.assertIn("set gfxmode=1024x768,800x600,auto", cfg)
        self.assertIn("    set gfxmode=auto\n", cfg)

    def test_theme_fits_small_screens(self):
        mod = load("make_grub_theme")
        self.assertGreaterEqual(mod.menu_capacity(), mod.MAX_ITEMS)
        for w, h in ((1024, 768), (1280, 720), (1280, 800), (1366, 768), (1600, 900), (1920, 1080),
                     (800, 600)):
            lay = mod.layout(w, h)
            for name, (x0, y0, x1, y1) in lay.items():
                self.assertGreaterEqual(x0, 0, (w, h, name))
                self.assertGreaterEqual(y0, 0, (w, h, name))
                self.assertLessEqual(x1, w, (w, h, name))
                self.assertLessEqual(y1, h, (w, h, name))
            order = ["logo", "title", "menu", "timeout", "hint"]
            for a, b in zip(order, order[1:]):
                self.assertLessEqual(lay[a][3], lay[b][1], (w, h, a, b))
        theme = mod.theme_txt("1.1")
        self.assertIn("top = 8%+180", theme)
        self.assertIn("height = 320", theme)
        self.assertIn("top = 100%-50", theme)


# ---- install test (installtest.py): what the checks accept -----------------------------------------
class InstallTestChecks(unittest.TestCase):
    """The install test's boot-menu checks must only pass on the Altura GRUB menu: a lit,
    changing screen that is not the menu (the boot splash with its progress bar) must fail."""
    W, H = 1280, 800

    @classmethod
    def setUpClass(cls):
        cls.it = load("installtest")

    def inst(self):
        return self.it.parse_install_lines(
            "ALTURA-INSTALL done ok\nALTURA-INSTALL grub timeout=5 style=menu theme=yes entries=2 ok=yes\n")

    def bt(self, shell="1.1"):
        return self.it.parse_bt_lines(
            "ALTURA-BT cmdline BOOT_IMAGE=/boot/vmlinuz root=UUID=x ro quiet splash\n"
            f"ALTURA-BT systemd_ready running\nALTURA-BT failed_units -\nALTURA-BT shell_ready {shell}\n")

    def pictures(self, d):
        """(theme reference, menu frames, splash frames) drawn with Pillow: the menu is the theme
        background with a card and a countdown line that changes every second; the splash is a
        dark screen with a light card and a progress bar that grows every shot (like the real
        glass splash: the same thumbnail, a different picture every time)."""
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            skip_or_fail("Pillow not installed")
        boottest = sys.modules.get("boottest") or load("boottest")
        theme = load("make_grub_theme")
        bg_path = os.path.join(d, "bg.png")
        bg = theme.background(REPO)
        bg.save(bg_path)
        ref = boottest.png_small(bg_path)
        menu, splash = [], []
        for i in range(10):
            im = bg.convert("RGB").resize((self.W, self.H))
            dr = ImageDraw.Draw(im)
            dr.rounded_rectangle((240, 245, 1040, 565), 24, fill=(40, 46, 90), outline=(150, 160, 210))
            dr.rectangle((290, 292, 990, 350), fill=(50, 90, 170))
            dr.text((560, 760), f"Starting the highlighted entry in {5 - i // 2} s", fill=(230, 230, 240))
            p = os.path.join(d, f"menu{i}.png")
            im.save(p)
            menu.append(p)
            im = Image.new("RGB", (self.W, self.H), (28, 22, 40))
            dr = ImageDraw.Draw(im)
            dr.rounded_rectangle((440, 276, 840, 524), 24, fill=(232, 232, 240))
            dr.rectangle((553, 585, 726, 589), fill=(70, 70, 80))
            dr.rectangle((553, 585, 553 + 5 * (i + 1), 589), fill=(60, 130, 240))
            p = os.path.join(d, f"splash{i}.png")
            im.save(p)
            splash.append(p)
        return ref, menu, splash

    def frames(self, paths, t0=0.0):
        boottest = sys.modules["boottest"]
        out = []
        for i, p in enumerate(paths):
            st = boottest.png_stats(p)
            out.append({"t": t0 + i * 0.5, "mean": st[0], "small": boottest.png_small(p),
                        "digest": hashlib.sha1(rd(p, "rb")).hexdigest()})
        return out

    def failed(self, checks):
        return {c["name"] for c in checks if c["required"] and not c["ok"]}

    def test_splash_alone_is_not_a_boot_menu(self):
        with tempfile.TemporaryDirectory() as d:
            ref, _menu, splash = self.pictures(d)
            black = [{"t": i * 0.5, "mean": 0, "small": bytes(64 * 36 * 3), "digest": "b"} for i in range(8)]
            frames = black + self.frames(splash, 4.0)
            # without the theme reference the splash looked like a menu with a countdown
            old = self.it.menu_window(frames)
            self.assertGreaterEqual(old["seconds"], self.it.MENU_MIN_SECONDS)
            self.assertGreaterEqual(old["distinct"], self.it.MENU_MIN_DISTINCT)
            w = self.it.menu_window(frames, ref)
            self.assertTrue(w["theme_checked"])
            self.assertIsNone(w["best"])
            self.assertGreater(w["runs"][0][4], self.it.THEME_BORDER_DIFF)
            failed = self.failed(self.it.verdict(self.inst(), w, self.bt(), "uefi", "1.1"))
            self.assertIn("boot menu screen shows the Altura theme (screenshots)", failed)
            self.assertIn("boot menu visible >= 2 s (screenshots)", failed)
            self.assertIn("boot menu countdown runs (screenshots)", failed)

    def test_menu_then_splash_picks_the_menu(self):
        with tempfile.TemporaryDirectory() as d:
            ref, menu, splash = self.pictures(d)
            # a longer splash with more different pictures than the menu must still lose
            frames = self.frames(menu) + self.frames(splash + splash[::-1], 5.0)
            w = self.it.menu_window(frames, ref)
            self.assertEqual((w["start"], w["end"]), (0, 9))
            self.assertLessEqual(w["theme_diff"], self.it.THEME_BORDER_DIFF)
            self.assertEqual(w["distinct"], 5)  # the countdown text changes once a second
            checks = self.it.verdict(self.inst(), w, self.bt(), "uefi", "1.1")
            self.assertEqual(self.failed(checks), set(), checks)

    def test_missing_reference_fails(self):
        menu = {"seconds": 5.0, "distinct": 5, "theme_checked": False}
        failed = self.failed(self.it.verdict(self.inst(), menu, self.bt(), "bios"))
        self.assertEqual(failed, {"boot menu screen shows the Altura theme (screenshots)"})

    def test_desktop_is_required_and_matches_the_version(self):
        menu = {"seconds": 5.0, "distinct": 5}
        name = "desktop shell started (automatic login)"
        self.assertNotIn(name, self.failed(self.it.verdict(self.inst(), menu, self.bt("1.1"), "uefi", "1.1")))
        for shell in ("timeout", "1.0", ""):
            bt = self.bt(shell) if shell else {k: v for k, v in self.bt().items() if k != "shell_ready"}
            self.assertIn(name, self.failed(self.it.verdict(self.inst(), menu, bt, "uefi", "1.1")), shell)
        # failed units only warn
        bt = dict(self.bt(), failed_units="3")
        checks = self.it.verdict(self.inst(), menu, bt, "uefi", "1.1")
        self.assertEqual(self.failed(checks), set())
        self.assertFalse([c for c in checks if c["name"] == "no failed units"][0]["ok"])

    def test_fallback_boot_check(self):
        menu = {"seconds": 5.0, "distinct": 5}
        name = "UEFI fallback path EFI/BOOT/BOOTX64.EFI boots (fresh firmware variables)"
        ok = self.it.verdict(self.inst(), menu, self.bt(), "uefi", "1.1", fallback=self.bt())
        self.assertIn(name, {c["name"] for c in ok})
        self.assertNotIn(name, self.failed(ok))
        bad = self.it.verdict(self.inst(), menu, self.bt(), "uefi", "1.1", fallback={"boot_seconds": "600"})
        self.assertIn(name, self.failed(bad))
        none = self.it.verdict(self.inst(), menu, self.bt(), "bios", "1.1")
        self.assertNotIn(name, {c["name"] for c in none})

    def test_version_from_iso_and_reference(self):
        self.assertEqual(self.it.version_from_iso("/x/AlturaOS-1.1-x86_64.iso"), "1.1")
        self.assertIsNone(self.it.version_from_iso("other.iso"))
        self.assertIsNone(self.it.version_from_iso(None))
        try:
            import PIL  # noqa: F401
        except ImportError:
            skip_or_fail("Pillow not installed")
        with tempfile.TemporaryDirectory() as d:
            ref = self.it.theme_reference(None, d)  # no ISO: generated from this repository
            self.assertEqual(len(ref), 64 * 36 * 3)

    def test_workflow_runs_the_fallback_boot(self):
        wf = rd(os.path.join(REPO, ".github", "workflows", "altura-os.yml"))
        cmd = wf[wf.index("scripts/altura/installtest.py --iso"):]
        cmd = cmd[:cmd.index("\n\n")] if "\n\n" in cmd else cmd
        self.assertNotIn("--no-fallback-boot", cmd)
        # -dual runs keep the other system's BOOTX64.EFI (a marker file): no fallback boot there
        src = rd(os.path.join(SCRIPTS, "installtest.py"))
        self.assertIn('not a.no_fallback_boot and not name.endswith("-dual")', src)

    def test_release_sentence_follows_the_checks(self):
        ra = load("release_assets")

        def run(name, fw, **failed):
            names = ["boot menu screen shows the Altura theme (screenshots)",
                     "boot menu countdown runs (screenshots)", "desktop shell started (automatic login)"]
            if fw == "uefi":
                names.append("UEFI fallback path EFI/BOOT/BOOTX64.EFI boots (fresh firmware variables)")
            checks = [{"name": n, "ok": n not in failed.get("bad", ()), "required": True} for n in names]
            checks.append({"name": "no failed units", "ok": not failed.get("units"), "required": False})
            return {"name": name, "firmware": fw, "passed": True, "checks": checks}

        full = ra.install_sentence({"accel": "kvm", "passed": True,
                                    "runs": [run("uefi", "uefi"), run("bios", "bios")]})
        self.assertIn("showed the Altura boot menu with its countdown and started the desktop", full)
        self.assertIn("without a firmware boot entry", full)
        self.assertNotIn("warnings", full)
        part = ra.install_sentence({"accel": "kvm", "passed": True, "runs": [
            run("uefi", "uefi", bad=("desktop shell started (automatic login)",), units=True)]})
        self.assertNotIn("started the desktop", part)
        self.assertIn("(warnings: no failed units)", part)
        old = ra.install_sentence({"accel": "tcg", "passed": True, "runs": [{"name": "bios", "firmware": "bios"}]})
        self.assertNotIn("boot menu", old)
        self.assertNotIn("desktop", old)
        self.assertTrue(old.endswith("it has not been tested on real hardware."))
