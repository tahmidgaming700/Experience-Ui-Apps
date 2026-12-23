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
import unittest

try:
    import tomllib
except ImportError:  # Python < 3.11
    tomllib = None

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
RFS = os.path.join(REPO, "altura", "rootfs")
OVERLAY = os.path.join(RFS, "overlay")
INSTALLER = os.path.join(REPO, "altura", "installer", "root")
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
                if "flatpak" in self.pk else "gnome-software-plugin-flatpak", "calamares", "greetd",
                "gtkgreet", "cage", "grub-efi-amd64-bin", "grub-pc-bin", "efibootmgr", "waydroid",
                "firmware-linux-free", "firmware-misc-nonfree", "firmware-iwlwifi", "intel-microcode",
                "amd64-microcode", "qt6-wayland"]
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
        for comp in ("shell", "brandboot"):
            deps = words(os.path.join(REPO, "altura", comp, "deps.txt"))
            self.assertTrue(deps, comp)
            for d in deps:
                self.assertRegex(d, r"^[a-z0-9][a-z0-9+.-]+$")

    def test_build_script_merges_component_deps(self):
        text = rd(os.path.join(SCRIPTS, "build_rootfs.sh"))
        self.assertIn("altura/shell/deps.txt", text)
        self.assertIn("altura/brandboot/deps.txt", text)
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
        self.assertIn("plymouth --ping", text)
        self.assertIn("pgrep -u \"$LIVE_USER\" -f 'altura_shell'", text)
        self.assertIn("ALTURA-BT %s %s", text)
        self.assertIn("/dev/ttyS0", text)
        # the shell's ready file is read from the live user's runtime dir, not root's
        self.assertIn('/run/user/$uid/altura-shell.ready', text)

    def test_shell_scripts_syntax(self):
        for rel in ("usr/libexec/altura/altura-boottest", "usr/libexec/altura/greetd-launch",
                    "usr/libexec/altura/altura-live-installer", "usr/bin/altura-installer"):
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
        setup = self.read("usr/libexec/altura/installer-target-setup", INSTALLER)
        for rel in ("etc/sudoers.d/altura-live", "etc/polkit-1/rules.d/49-altura-live.rules",
                    "etc/greetd/altura-live.toml", "usr/share/applications/altura-installer.desktop",
                    "usr/bin/altura-installer", "usr/libexec/altura/altura-live-installer",
                    "usr/lib/systemd/system/altura-live-installer.service"):
            self.assertTrue(os.path.exists(os.path.join(OVERLAY, rel)), rel)
            self.assertIn("/" + rel, setup)

    def test_grub_defaults_keep_installer_cmdline(self):
        text = self.read("etc/default/grub.d/altura.cfg")
        self.assertIn('GRUB_DISTRIBUTOR="Altura OS"', text)
        # the installer (grubcfg) writes the kernel command line; a grub.d file sorted after its
        # own would override resume/encryption arguments
        self.assertNotRegex(text, r"(?m)^GRUB_CMDLINE_LINUX")

    def test_desktop_entry(self):
        cp = configparser.ConfigParser(interpolation=None)
        cp.optionxform = str
        cp.read_string(self.read("usr/share/applications/altura-installer.desktop"))
        e = cp["Desktop Entry"]
        self.assertEqual(e["Exec"], "altura-installer")
        self.assertEqual(e["Name"], "Install Altura OS")
        if shutil.which("desktop-file-validate"):
            subprocess.run(["desktop-file-validate",
                            os.path.join(OVERLAY, "usr/share/applications/altura-installer.desktop")], check=True)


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


class Installer(unittest.TestCase):
    def yaml(self, rel):
        try:
            import yaml
        except ImportError:
            skip_or_fail("PyYAML not installed")
        with open(os.path.join(INSTALLER, "etc/calamares", rel)) as f:
            return yaml.safe_load(f)

    def test_settings_sequence(self):
        s = self.yaml("settings.conf")
        self.assertEqual(s["branding"], "altura")
        show = s["sequence"][0]["show"]
        execs = s["sequence"][1]["exec"]
        self.assertEqual(show[0], "welcome")
        for m in ("partition", "users", "summary"):
            self.assertIn(m, show)
        order = ["partition", "mount", "unpackfs", "shellprocess@altura-target", "removeuser", "users",
                 "packages", "initramfs", "grubcfg", "bootloader", "umount"]
        self.assertEqual([m for m in execs if m in order], order)
        self.assertEqual(s["instances"][0]["id"], "altura-target")
        for m in execs + show:
            name = m.split("@")[0]
            if name == "shellprocess":
                continue
            if m in ("partition", "mount", "unpackfs", "machineid", "fstab", "users", "removeuser",
                     "initramfs", "services-systemd", "packages", "grubcfg", "bootloader",
                     "welcome", "locale", "keyboard", "finished"):
                self.assertTrue(os.path.exists(os.path.join(INSTALLER, "etc/calamares/modules", name + ".conf")), name)

    def test_modules(self):
        self.assertEqual(self.yaml("modules/removeuser.conf")["username"], "altura")
        self.assertEqual(self.yaml("modules/unpackfs.conf")["unpack"][0]["source"],
                         "/run/live/medium/live/filesystem.squashfs")
        b = self.yaml("modules/bootloader.conf")
        self.assertEqual(b["efiBootLoader"], "grub")
        self.assertTrue(b["installEFIFallback"])
        p = self.yaml("modules/packages.conf")
        self.assertIn("live-boot", p["operations"][0]["try_remove"])
        sp = self.yaml("modules/shellprocess_altura-target.conf")
        self.assertFalse(sp["dontChroot"])
        self.assertEqual(sp["script"][0]["command"], "/usr/libexec/altura/installer-target-setup")
        loc = self.yaml("modules/locale.conf")
        self.assertNotIn("geoip", loc)

    def test_branding(self):
        b = self.yaml("branding/altura/branding.desc")
        self.assertEqual(b["componentName"], "altura")
        self.assertEqual(b["strings"]["productName"], "Altura OS")
        self.assertEqual(b["strings"]["version"], "1.0")
        # artwork is copied in by customize_rootfs.sh from altura/branding and the wallpapers
        text = rd(os.path.join(SCRIPTS, "customize_rootfs.sh"))
        for img in b["images"].values():
            self.assertIn("branding/altura/" + img, text)

    def test_requirements_match_docs(self):
        req = self.yaml("modules/welcome.conf")["requirements"]
        # docs: a 32 GB disk (29.8 GiB) and 4 GB of RAM
        self.assertEqual(req["requiredStorage"], 29)
        self.assertEqual(req["requiredRam"], 3.5)
        for doc in ("docs/releases/altura-os-1.0.md", "docs/altura/install.md"):
            text = rd(os.path.join(REPO, doc))
            self.assertIn("32 GB", text, doc)
            self.assertIn("4 GB", text, doc)

    def test_target_setup_script(self):
        path = os.path.join(INSTALLER, "usr/libexec/altura/installer-target-setup")
        self.assertTrue(os.access(path, os.X_OK))
        subprocess.run(["sh", "-n", path], check=True)
        text = rd(path)
        self.assertIn("grub-efi-amd64_", text)
        self.assertIn("grub-pc_", text)
        self.assertIn("/sys/firmware/efi", text)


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
    PY = ["boottest.py", "make_grub_cfg.py", "make_grub_theme.py", "release_assets.py"]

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
        sh += [os.path.join(OVERLAY, "usr/bin/altura-installer"),
               os.path.join(INSTALLER, "usr/libexec/altura/installer-target-setup")]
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
