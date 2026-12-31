"""Altura OS Mobile (Y9) rootfs: lock, package lists, overlay scripts and units (design D7, D8,
D10, 5.3). Standard library only; the shell scripts run under bash against fake trees
(ALTURA_Y9_TEST_ROOT) and never touch the host.

    python3 -m unittest discover -s tests/y9os -p 'test_rootfs.py' -v
"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CONF = os.path.join(REPO, "mobile", "y9-os", "rootfs")
OVERLAY = os.path.join(CONF, "overlay")
LIBEXEC = os.path.join(OVERLAY, "usr", "libexec", "altura-y9")
GENERATOR = os.path.join(OVERLAY, "usr", "lib", "systemd", "system-generators", "altura-y9-mode-generator")
UNITS = os.path.join(OVERLAY, "usr", "lib", "systemd", "system")
FIX = os.path.join(REPO, "tests", "y9os", "fixtures", "rootfs")
FSTAB = os.path.join(FIX, "fstab.synthetic")
SCRIPTS = os.path.join(REPO, "scripts", "y9-os")


def load_check_rootfs():
    spec = importlib.util.spec_from_file_location("check_rootfs", os.path.join(SCRIPTS, "check-rootfs.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CR = load_check_rootfs()


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    if mode is not None:
        os.chmod(path, mode)


def run(cmd, env=None, stdin=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(cmd, env=e, input=stdin, capture_output=True, text=True)


def build_sys(root, layout_file=os.path.join(FIX, "sysblock-jkm.json"), ro=1, overrides=None):
    """Fake /sys/block + /sys/class/block tree from the JSON layout."""
    overrides = overrides or {}
    with open(layout_file) as f:
        layout = json.load(f)
    sysb = os.path.join(root, "sys", "block")
    cls = os.path.join(root, "sys", "class", "block")
    os.makedirs(cls, exist_ok=True)
    for d in layout["disks"]:
        dd = os.path.join(sysb, d["name"])
        write(os.path.join(dd, "dev"), d["dev"] + "\n")
        write(os.path.join(dd, "ro"), f"{overrides.get(d['name'], ro)}\n")
        write(os.path.join(dd, "removable"), f"{d.get('removable', 0)}\n")
        if "type" in d:
            write(os.path.join(dd, "device", "type"), d["type"] + "\n")
        write(os.path.join(dd, "uevent"), f"DEVNAME={d['name']}\nDEVTYPE=disk\n")
        os.symlink(os.path.relpath(dd, cls), os.path.join(cls, d["name"]))
        for p in d["partitions"]:
            pd = os.path.join(dd, p["name"])
            write(os.path.join(pd, "dev"), p["dev"] + "\n")
            write(os.path.join(pd, "partition"), "1\n")
            write(os.path.join(pd, "ro"), f"{overrides.get(p['name'], ro)}\n")
            write(os.path.join(pd, "uevent"),
                  f"DEVNAME={p['name']}\nDEVTYPE=partition\nPARTNAME={p['partname']}\n")
            os.symlink(os.path.relpath(pd, cls), os.path.join(cls, p["name"]))
    return layout


def partdev(layout, partname):
    for d in layout["disks"]:
        for p in d["partitions"]:
            if p["partname"] == partname:
                return p["name"]
    raise KeyError(partname)


# ------------------------------------------------------------------------------------ lock

class Lock(unittest.TestCase):
    def setUp(self):
        self.settings, self.pins = CR.parse_lock()

    def test_settings(self):
        s = self.settings
        self.assertEqual(s["SNAPSHOT_URL"], "http://releases.droidian.org/snapshots/101.20261023")
        self.assertEqual(s["SUITE"], "rolling")
        self.assertEqual(s["COMPONENTS"], "main contrib non-free")
        self.assertEqual(s["ARCH"], "arm64")
        self.assertEqual(s["KEY_FINGERPRINT"], "F5E431F127AFEA50AB6C37037AC7CFDDA43098E0")
        self.assertRegex(s["INRELEASE_SHA256"], r"^[0-9a-f]{64}$")
        self.assertEqual(s["PLACEHOLDER"], "flash-bootimage=99:0+altura1")

    def test_keyring_hash_and_single_key(self):
        key = os.path.join(CONF, self.settings["KEYRING"])
        self.assertEqual(sha(key), self.settings["KEYRING_SHA256"])
        if shutil.which("gpg") is None:
            self.skipTest("gpg not installed")
        with tempfile.TemporaryDirectory() as home:
            r = run(["gpg", "--batch", "--with-colons", "--show-keys", key], env={"GNUPGHOME": home})
        fprs = [l.split(":")[9] for l in r.stdout.splitlines() if l.startswith("fpr:")]
        pubs = [l for l in r.stdout.splitlines() if l.startswith("pub:")]
        self.assertEqual(len(pubs), 1)
        self.assertEqual(fprs[0], self.settings["KEY_FINGERPRINT"])

    def test_design_pins(self):
        p = self.pins
        self.assertEqual(p["android-system-gsi-28"],
                         ("9.0.0+r47.20240114.droidian.8+git20240115014119.f22370a.trixie.production",
                          "94b24129076b4e133104517b9d9abb2b2fb28d0307bdcef81590d9c8b9fe00a0"))
        self.assertEqual(p["phoc"][0], "0.47.0-1~git20250520212245.98211ea.next.phosh.0.47")
        self.assertTrue(p["phoc"][1].startswith("26355d59"))
        self.assertEqual(p["phosh"][0], "0.49.0+git20250824213429.cf38ab5.next.phosh.0.49")
        self.assertTrue(p["phosh"][1].startswith("f4855055"))
        self.assertTrue(p["libhybris"][1].startswith("c4663afe"))
        self.assertEqual(p["systemd"][0], "257.7-1~git20250817224341.71c3e2c.next.upgrade.257")
        self.assertTrue(p["systemd"][1].startswith("2a9fd1c4"))
        self.assertEqual(p["adaptation-hybris-api28"][0], "30+git20231209180948.637bdeb.next.production")
        self.assertTrue(p["adaptation-hybris-api28"][1].startswith("d2f27119"))

    def test_every_listed_package_is_pinned(self):
        listed = CR.parse_list(os.path.join(CONF, "packages.txt"))
        self.assertEqual([n for n in listed if n not in self.pins], [])

    def test_lock_has_no_bad_lines(self):
        # parse_lock raises on any malformed line; also no placeholder pin from the snapshot
        self.assertNotIn("flash-bootimage", self.pins)

    def test_phosh_session_packages_pinned(self):
        # phosh-session runs gnome-session, which needs the gnome-settings-daemon components;
        # phosh only Recommends them and the build installs no Recommends
        listed = CR.parse_list(os.path.join(CONF, "packages.txt"))
        for need in ("gnome-session-bin", "gnome-session-common", "gnome-settings-daemon"):
            self.assertIn(need, listed)
            self.assertIn(need, self.pins)
        self.assertEqual(self.pins["gnome-session-bin"][0], "48.0-1")
        self.assertTrue(self.pins["gnome-settings-daemon"][1].startswith("6b64668c"))


class PhoshSessionCheck(unittest.TestCase):
    COMPONENTS = ["org.gnome.SettingsDaemon.Power", "mobi.phosh.Shell", "sm.puri.OSK0"]

    def tree(self):
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t)
        for d in ("usr/share/gnome-session/sessions", "usr/share/applications", "etc/xdg/autostart",
                  "etc/alternatives", "usr/bin", "usr/libexec", "usr/share/glib-2.0/schemas"):
            os.makedirs(os.path.join(t, d))
        with open(os.path.join(t, CR.PHOSH_SESSION), "w") as f:
            f.write("[GNOME Session]\nName=Phosh\nRequiredComponents=%s;\n" % ";".join(self.COMPONENTS))
        open(os.path.join(t, "usr/share/applications/mobi.phosh.Shell.desktop"), "w").close()
        return t

    def complete(self, t):
        for f in CR.PHOSH_SESSION_FILES:
            open(os.path.join(t, f), "w").close()
        open(os.path.join(t, "etc/xdg/autostart/org.gnome.SettingsDaemon.Power.desktop"), "w").close()
        open(os.path.join(t, "usr/share/applications/sm.puri.Squeekboard.desktop"), "w").close()
        os.symlink("/usr/share/applications/sm.puri.Squeekboard.desktop",
                   os.path.join(t, "etc/alternatives/Phosh-OSK"))
        os.symlink("/etc/alternatives/Phosh-OSK", os.path.join(t, "usr/share/applications/sm.puri.OSK0.desktop"))

    def test_missing_gnome_session(self):
        # what the 1.0 tree had: phosh and phoc, no gnome-session, no settings daemon
        t = self.tree()
        os.symlink("/etc/alternatives/Phosh-OSK", os.path.join(t, "usr/share/applications/sm.puri.OSK0.desktop"))
        missing = CR.phosh_session_missing(t)
        self.assertIn("usr/bin/gnome-session", missing)
        self.assertIn("usr/libexec/gnome-session-binary", missing)
        self.assertIn("org.gnome.SettingsDaemon.Power.desktop", missing)
        self.assertIn("sm.puri.OSK0.desktop", missing)  # dangling alternatives link
        self.assertNotIn("mobi.phosh.Shell.desktop", missing)

    def test_complete_tree(self):
        t = self.tree()
        self.complete(t)
        self.assertEqual(CR.phosh_session_missing(t), [])
        c = CR.Checker(t)
        c.c_phosh_session()
        self.assertEqual(c.checks["phosh_session_deps"]["status"], "pass")

    def test_no_session_file(self):
        t = self.tree()
        self.complete(t)
        os.remove(os.path.join(t, CR.PHOSH_SESSION))
        self.assertEqual(CR.phosh_session_missing(t), [CR.PHOSH_SESSION])


# ------------------------------------------------------------------------------------ lists

class Lists(unittest.TestCase):
    def test_packages(self):
        pk = CR.parse_list(os.path.join(CONF, "packages.txt"))
        for need in ["gnome-console", "polkitd", "pkexec", "kmod", "python3", "epiphany-browser",
                     "phoc", "phosh", "android-system-gsi-28", "lxc-android", "libhybris",
                     "openssh-server", "dnsmasq-base", "gir1.2-gtk4layershell-1.0"]:
            self.assertIn(need, pk)
        for never in ["nautilus", "policykit-1", "kgx", "f2fs-tools", "parted", "udisks2",
                      "labwc", "plymouth", "flash-bootimage"]:
            self.assertNotIn(never, pk)
        self.assertEqual(len(pk), len(set(pk)), "duplicate package names")

    def test_exclude(self):
        ex = CR.parse_list(os.path.join(CONF, "exclude.txt"))
        for need in ["droidian-base", "droidian-branding", "plymouth-theme-droidian", "droidian-release",
                     "droidian-encryption-service", "linux-bootimage-*", "f2fs-tools", "hybris-usb",
                     "gparted", "gnome-disk-utility", "plymouth", "labwc", "nautilus"]:
            self.assertIn(need, ex)
        pk = set(CR.parse_list(os.path.join(CONF, "packages.txt")))
        self.assertEqual(pk & set(ex), set())

    def test_audit_allow_parses(self):
        rules = CR.parse_audit_allow(os.path.join(CONF, "audit-allow.txt"))
        self.assertTrue(all(r[2] for r in rules))

    def test_placeholder_control(self):
        text = open(os.path.join(CONF, "stub", "flash-bootimage", "DEBIAN", "control")).read()
        self.assertIn("Package: flash-bootimage\n", text)
        self.assertIn("Version: 99:0+altura1\n", text)
        self.assertIn("Architecture: all\n", text)
        self.assertIn("placeholder", text)
        files = []
        for d, _, names in os.walk(os.path.join(CONF, "stub", "flash-bootimage")):
            files += [os.path.relpath(os.path.join(d, n), os.path.join(CONF, "stub", "flash-bootimage"))
                      for n in names]
        self.assertEqual(sorted(files), ["DEBIAN/control", "usr/share/doc/flash-bootimage/README.altura"])

    @unittest.skipIf(shutil.which("dpkg-deb") is None, "dpkg-deb not installed")
    def test_placeholder_deterministic(self):
        with tempfile.TemporaryDirectory() as t:
            outs = []
            for n in ("a", "b"):
                r = run([os.path.join(SCRIPTS, "make-stub-debs.sh"), os.path.join(t, n)])
                self.assertEqual(r.returncode, 0, r.stderr)
                outs.append(sha(os.path.join(t, n, "flash-bootimage_99.0+altura1_all.deb")))
            self.assertEqual(outs[0], outs[1])
            r = run(["dpkg-deb", "-f", os.path.join(t, "a", "flash-bootimage_99.0+altura1_all.deb"), "Version"])
            self.assertEqual(r.stdout.strip(), "99:0+altura1")


# ------------------------------------------------------------- editions: udisks2 + parted tolerance

class EditionAwareChecks(unittest.TestCase):
    """The Plasma edition tolerates the unavoidable KDE hard deps udisks2 + parted
    (plasma-nano -> plasma-workspace -> udisks2 -> parted) in the excluded-packages,
    partition-tools and package-audit checks; the Phosh edition (default) still fails on them."""

    def tree_with_packages(self, *pkgs):
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t)
        blocks = "".join(f"Package: {p}\nStatus: install ok installed\nVersion: 1\n\n" for p in pkgs)
        write(os.path.join(t, "var/lib/dpkg/status"), blocks)
        return t

    def test_constants(self):
        self.assertEqual(CR.EDITIONS, ("phosh", "plasma"))
        self.assertEqual(CR.PLASMA_HARD_DEP_PACKAGES, {"udisks2", "parted"})
        self.assertIn("parted", CR.PLASMA_HARD_DEP_TOOLS)

    def test_default_edition_is_phosh(self):
        c = CR.Checker(self.tree_with_packages("bash"))
        self.assertEqual(c.edition, "phosh")
        self.assertFalse(c.plasma)
        self.assertTrue(CR.Checker("/x", edition="plasma").plasma)
        # an unknown edition falls back to the strict phosh default
        self.assertEqual(CR.Checker("/x", edition="gnome").edition, "phosh")

    def test_excluded_packages_edition_aware(self):
        t = self.tree_with_packages("udisks2", "parted", "bash")
        cp = CR.Checker(t, edition="phosh")
        cp.c_excluded()
        self.assertEqual(cp.checks["excluded_packages"]["status"], "fail")
        self.assertIn("parted", cp.checks["excluded_packages"]["detail"])
        cq = CR.Checker(t, edition="plasma")
        cq.c_excluded()
        self.assertEqual(cq.checks["excluded_packages"]["status"], "pass")
        self.assertIn("tolerated", cq.checks["excluded_packages"]["detail"])

    def test_excluded_still_fails_plasma_on_other_package(self):
        # plasma relaxes ONLY udisks2/parted, not the rest of exclude.txt
        t = self.tree_with_packages("nautilus")
        c = CR.Checker(t, edition="plasma")
        c.c_excluded()
        self.assertEqual(c.checks["excluded_packages"]["status"], "fail")
        self.assertIn("nautilus", c.checks["excluded_packages"]["detail"])

    def test_no_partition_tools_edition_aware(self):
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t)
        for rel in ("usr/sbin/parted", "sbin/parted"):
            write(os.path.join(t, rel), "")
        cp = CR.Checker(t, edition="phosh")
        cp.c_tools()
        self.assertEqual(cp.checks["no_partition_tools"]["status"], "fail")
        cq = CR.Checker(t, edition="plasma")
        cq.c_tools()
        self.assertEqual(cq.checks["no_partition_tools"]["status"], "pass")

    def test_no_partition_tools_plasma_still_fails_on_other_tool(self):
        # a genuine partition tool (not parted) must still fail, even on plasma
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t)
        write(os.path.join(t, "usr/sbin/sgdisk"), "")
        c = CR.Checker(t, edition="plasma")
        c.c_tools()
        self.assertEqual(c.checks["no_partition_tools"]["status"], "fail")
        self.assertIn("sgdisk", c.checks["no_partition_tools"]["detail"])

    def test_package_audit_edition_aware(self):
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t)
        write(os.path.join(t, "var/lib/dpkg/info/parted.postinst"), "#!/bin/sh\n# runs parted stuff\n")
        write(os.path.join(t, "usr/lib/udev/rules.d/80-udisks2.rules"), 'KERNEL=="mmcblk*"\n')
        cp = CR.Checker(t, edition="phosh")
        cp.c_audit()
        self.assertEqual(cp.checks["package_audit"]["status"], "fail")
        cq = CR.Checker(t, edition="plasma")
        cq.c_audit()
        self.assertEqual(cq.checks["package_audit"]["status"], "pass")

    def test_plasma_audit_allow_parses(self):
        rules = CR.parse_audit_allow(os.path.join(CONF, "audit-allow-plasma.txt"))
        self.assertTrue(rules)
        self.assertTrue(all(r[2] for r in rules))
        pats = {r[1] for r in rules}
        self.assertIn("parted", pats)
        self.assertIn("mmcblk", pats)

    def test_cli_edition_flag_and_env(self):
        # --edition and the ALTURA_EDITION env default both reach the Checker
        root = self.tree_with_packages("bash")
        r = run(["python3", os.path.join(SCRIPTS, "check-rootfs.py"), "--root", root,
                 "--edition", "plasma", "--allow-missing"])
        self.assertIn("result", r.stdout)
        r = run(["python3", os.path.join(SCRIPTS, "check-rootfs.py"), "--root", root, "--allow-missing"],
                env={"ALTURA_EDITION": "plasma"})
        self.assertIn("result", r.stdout)


# ------------------------------------------------------------------------------------ fstab

def lxc_android_reference_mounts(fstab_text, existing_labels):
    """Reference re-implementation of lxc-android's mount loop (mount-android.sh, snapshot 101,
    design F22): returns [(label, mountpoint)] it WOULD mount from the first vendor fstab."""
    out = []
    for line in fstab_text.splitlines():
        f = line.split()
        if f and f[0].startswith("#endhalium"):
            break
        if not f or f[0].startswith("#"):
            continue
        if len(f) < 4:
            continue
        if f[1] in ("/system", "/data", "/", "auto", "/vendor", "none", "/misc", "/system_ext", "/product"):
            continue
        if f[2] in ("emmc", "swap", "mtd"):
            continue
        label = f[0].split("/")[-1]
        if not label or label not in existing_labels:
            continue
        out.append((label, f[1]))
    return out


class FstabFilter(unittest.TestCase):
    def filtered(self, src=FSTAB):
        with tempfile.TemporaryDirectory() as t:
            out = os.path.join(t, "out")
            r = run(["bash", os.path.join(LIBEXEC, "fstab-filter"), src, out])
            self.assertEqual(r.returncode, 0, r.stderr)
            return open(out).read()

    def test_fixture_is_labelled(self):
        self.assertTrue(open(FSTAB).readline().startswith("# SYNTHETIC"))

    def test_output_mounts_nothing(self):
        text = self.filtered()
        lines = text.splitlines()
        self.assertEqual(lines[-1], "#endhalium")
        self.assertEqual([l for l in lines if not l.startswith("#")], [])
        entries = [l for l in open(FSTAB).read().splitlines() if l.strip() and not l.startswith("#")]
        dropped = [l for l in lines if l.startswith("# altura: dropped ")]
        self.assertEqual(len(dropped), len(entries))
        self.assertIn("# altura: dropped /mnvm2:0 ext4", lines)
        self.assertIn("# altura: dropped /sec_storage ext4", lines)
        # the glob in the voldmanaged line must not be expanded
        self.assertIn("# altura: dropped auto auto", lines)

    def test_reference_mounter_would_mount_dangerous_entries(self):
        labels = {"system", "vendor", "odm", "splash2", "userdata", "cache", "misc", "oeminfo",
                  "secure_storage", "modem_om", "modemnvm_img", "cust", "zram0"}
        got = {l for l, _ in lxc_android_reference_mounts(open(FSTAB).read(), labels)}
        for need in ["modemnvm_img", "modem_om", "cache", "cust", "splash2", "secure_storage"]:
            self.assertIn(need, got)
        self.assertEqual(lxc_android_reference_mounts(self.filtered(), labels), [])

    def test_crlf_and_short_lines(self):
        with tempfile.TemporaryDirectory() as t:
            src = os.path.join(t, "fstab.x")
            write(src, "/dev/block/by-name/cache /cache ext4 rw wait\r\nbad line\n\n# c\n")
            out = self.filtered(src)
            self.assertIn("# altura: dropped /cache ext4", out)
            self.assertIn("# altura: dropped malformed line", out)
            self.assertEqual([l for l in out.splitlines() if not l.startswith("#")], [])


# ------------------------------------------------------------------------------------ mount-android

FAKE_MOUNT_LOG = r"""#!/bin/bash
printf '%s\n' "$*" >> "$MOUNT_LOG"
"""
FAKE_MOUNT_BIND = r"""#!/bin/bash
# simulates bind mounts by copying (test only)
printf '%s\n' "$*" >> "$MOUNT_LOG"
if [ "$1" = -o ]; then
	src=$3; dst=$4
	if [ -f "$src" ]; then cp "$src" "$dst"; elif [ -d "$src" ]; then cp -a "$src/." "$dst/"; fi
fi
"""


class MountAndroid(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.root = os.path.join(self.t, "root")
        self.bind = os.path.join(self.root, "var/lib/lxc/android/rootfs")
        for d in ("vendor/etc", "odm", "system"):
            os.makedirs(os.path.join(self.bind, d), exist_ok=True)
        write(os.path.join(self.root, "android/vendor/build.prop"), "ro.fake=1\n")
        os.makedirs(os.path.join(self.root, "android/vendor/etc"))
        shutil.copy(FSTAB, os.path.join(self.root, "android/vendor/etc/fstab.kirin710"))
        # the container sees the vendor tree through the bind; pre-create the target file
        shutil.copy(FSTAB, os.path.join(self.bind, "vendor/etc/fstab.kirin710"))
        self.mounts = os.path.join(self.t, "mounts")
        write(self.mounts, f"/dev/loop0 {self.bind} ext4 ro 0 0\n/dev/mmcblk0p17 {self.root}/android/vendor erofs ro 0 0\n")
        self.log = os.path.join(self.t, "mount.log")
        write(self.log, "")

    def tearDown(self):
        shutil.rmtree(self.t)

    def run_ma(self, fake=FAKE_MOUNT_LOG, bind=True, extra=None):
        m = os.path.join(self.t, "fake-mount")
        write(m, fake, 0o755)
        env = {"ALTURA_Y9_TEST_ROOT": self.root, "ALTURA_Y9_LIBEXEC": LIBEXEC, "ALTURA_Y9_MOUNT": m,
               "ALTURA_Y9_PROC_MOUNTS": self.mounts, "MOUNT_LOG": self.log,
               "ALTURA_Y9_KERNEL_MAJOR": "4"}
        if bind:
            env["BIND_MOUNT_PATH"] = self.bind
        env.update(extra or {})
        r = run(["bash", os.path.join(LIBEXEC, "mount-android")], env=env)
        calls = [l for l in open(self.log).read().splitlines() if l]
        return r, calls

    def assertNoDevMount(self, calls):
        for c in calls:
            self.assertNotRegex(c, r"(^|\s)/dev/", c)

    def test_without_bind_mount_path_does_nothing(self):
        r, calls = self.run_ma(bind=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(calls, [])

    def test_requires_mountpoint(self):
        write(self.mounts, "")
        r, calls = self.run_ma()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(calls, [])

    def test_requires_vendor(self):
        os.remove(os.path.join(self.root, "android/vendor/build.prop"))
        r, calls = self.run_ma()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(calls, [])

    def test_exits_1_when_filtered_copy_not_in_place(self):
        r, calls = self.run_ma(FAKE_MOUNT_LOG)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("verify FAILED", r.stdout + r.stderr)
        self.assertNoDevMount(calls)
        self.assertTrue(any("bind,ro" in c and "fstab.kirin710" in c for c in calls))

    def test_success_with_binds(self):
        os.makedirs(os.path.join(self.root, "usr/lib/droid-vendor-overlay"))
        r, calls = self.run_ma(FAKE_MOUNT_BIND)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNoDevMount(calls)
        seen = open(os.path.join(self.bind, "vendor/etc/fstab.kirin710")).read()
        self.assertEqual([l for l in seen.splitlines() if not l.startswith("#")], [])
        # order: vendor bind, overlay, then the fstab bind (so nothing hides the filtered copy)
        kinds = ["overlay" if "-t overlay" in c else ("fstab" if "fstab" in c else "bind") for c in calls]
        self.assertEqual(kinds, ["bind", "overlay", "fstab"])
        self.assertTrue(os.path.exists(os.path.join(self.root, "run/altura/mount-android.ok")))

    def test_refuses_device_paths(self):
        # a vendor tree path that looks like a device must never reach mount
        r, calls = self.run_ma(extra={"ALTURA_Y9_TEST_ROOT": "/dev/block"})
        self.assertNotEqual(r.returncode, 0)
        self.assertNoDevMount(calls)


# ------------------------------------------------------------------------------------ lxc rules

class LxcBlockdevRules(unittest.TestCase):
    def test_whole_disk_rules(self):
        with tempfile.TemporaryDirectory() as t:
            build_sys(t)
            r = run(["bash", os.path.join(LIBEXEC, "lxc-blockdev-rules")],
                    env={"ALTURA_Y9_TEST_ROOT": t, "ALTURA_Y9_LIBEXEC": LIBEXEC})
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            lines = open(os.path.join(t, "run/altura/lxc-blockdev-wholedisk.conf")).read().splitlines()
            rules = sorted(l for l in lines if not l.startswith("#"))
            self.assertEqual(rules, sorted(f"lxc.cgroup.devices.deny = b {d} rwm"
                                           for d in ["179:0", "179:8", "179:16", "179:24", "8:0"]))

    def test_store_disk_counts_as_internal(self):
        with tempfile.TemporaryDirectory() as t:
            lay = os.path.join(t, "lay.json")
            write(lay, json.dumps({"disks": [{"name": "vda", "dev": "252:0", "partitions": [
                {"name": "vda1", "partname": "userdata", "dev": "252:1"}]}]}))
            build_sys(t, lay)
            write(os.path.join(t, "run/altura/boot.env"),
                  "ALTURA_STORE_KIND=userdata\nALTURA_STORE_DEV=/dev/vda1\n")
            r = run(["bash", os.path.join(LIBEXEC, "lxc-blockdev-rules")],
                    env={"ALTURA_Y9_TEST_ROOT": t, "ALTURA_Y9_LIBEXEC": LIBEXEC})
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("b 252:0 rwm", open(os.path.join(t, "run/altura/lxc-blockdev-wholedisk.conf")).read())

    def test_no_internal_disk_fails_closed(self):
        with tempfile.TemporaryDirectory() as t:
            os.makedirs(os.path.join(t, "sys/block"))
            r = run(["bash", os.path.join(LIBEXEC, "lxc-blockdev-rules")],
                    env={"ALTURA_Y9_TEST_ROOT": t, "ALTURA_Y9_LIBEXEC": LIBEXEC})
            self.assertEqual(r.returncode, 1)
            self.assertFalse(os.path.exists(os.path.join(t, "run/altura/lxc-blockdev-wholedisk.conf")))

    def test_static_rules_file(self):
        lines = open(os.path.join(OVERLAY, "etc/altura-y9/lxc-android-blockdev.conf")).read().splitlines()
        rules = [l for l in lines if l and not l.startswith("#")]
        self.assertEqual(rules, ["lxc.cgroup.devices.deny = b *:* w",
                                 "lxc.include = /run/altura/lxc-blockdev-wholedisk.conf"])


# ------------------------------------------------------------------------------------ guard

class ContainerGuard(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        r = self.root = os.path.join(self.t, "root")
        self.layout = build_sys(r, overrides={partdev_safe(n): 0 for n in
                                              ("bootfail_info", "rrecord", "dfx", "userdata")})
        self.store = partdev(self.layout, "userdata")
        self.vendor = partdev(self.layout, "vendor")
        write(os.path.join(r, "run/altura/boot.env"), "\n".join([
            "ALTURA_BOOT_MODE=normal", "ALTURA_SELINUX=disabled", "ALTURA_RO_PARTS=ok",
            "ALTURA_STORE=/altura/store", "ALTURA_STORE_KIND=userdata",
            f"ALTURA_STORE_DEV=/dev/{self.store}", f"ALTURA_VENDOR_DEV=/dev/{self.vendor}", ""]))
        os.makedirs(os.path.join(r, "etc/systemd/system"))
        os.symlink("/dev/null", os.path.join(r, "etc/systemd/system/android-mount.service"))
        stub = os.path.join(OVERLAY, "usr/share/altura-y9/mount-android.sh.stub")
        os.makedirs(os.path.join(r, "usr/share/altura-y9"))
        os.makedirs(os.path.join(r, "usr/sbin"))
        shutil.copy(stub, os.path.join(r, "usr/share/altura-y9/"))
        shutil.copy(stub, os.path.join(r, "usr/sbin/mount-android.sh"))
        write(os.path.join(r, "var/lib/lxc/android/config"),
              "lxc.rootfs.path = /var/lib/lxc/android/rootfs\n"
              "lxc.include = /etc/altura-y9/lxc-android-blockdev.conf\n")
        os.makedirs(os.path.join(r, "etc/altura-y9"))
        shutil.copy(os.path.join(OVERLAY, "etc/altura-y9/lxc-android-blockdev.conf"),
                    os.path.join(r, "etc/altura-y9/"))
        write(os.path.join(r, "run/altura/lxc-blockdev-wholedisk.conf"),
              "# gen\nlxc.cgroup.devices.deny = b 179:0 rwm\n")
        # filtered fstab in place
        write(os.path.join(r, "run/altura/fstab/vendor-fstab.kirin710"), "#endhalium\n")
        write(os.path.join(r, "var/lib/lxc/android/rootfs/vendor/etc/fstab.kirin710"), "#endhalium\n")
        self.mounts = os.path.join(self.t, "mounts")
        self.mount_lines = [
            f"/dev/{self.store} /altura/store f2fs rw,nosuid,nodev,noatime 0 0",
            f"/dev/{self.vendor} /android/vendor erofs ro,relatime 0 0",
            f"/dev/{self.vendor} /var/lib/lxc/android/rootfs/vendor erofs ro,relatime 0 0",
            "/dev/loop0 / ext4 rw,noatime 0 0",
            "proc /proc proc rw 0 0",
            f"/dev/{partdev(self.layout, 'odm')} /android/odm erofs ro 0 0",
        ]
        self.write_mounts()

    def write_mounts(self):
        write(self.mounts, "\n".join(self.mount_lines) + "\n")

    def tearDown(self):
        shutil.rmtree(self.t)

    def guard(self):
        return run(["bash", os.path.join(LIBEXEC, "container-guard")],
                   env={"ALTURA_Y9_TEST_ROOT": self.root, "ALTURA_Y9_LIBEXEC": LIBEXEC,
                        "ALTURA_Y9_PROC_MOUNTS": self.mounts})

    def assertRefused(self, check):
        r = self.guard()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(f"refused: {check}:", r.stdout)
        self.assertTrue(open(os.path.join(self.root, "run/altura/container-guard.state")).read()
                        .startswith(f"refused {check}"))

    def env_set(self, key, value):
        p = os.path.join(self.root, "run/altura/boot.env")
        lines = [l for l in open(p).read().splitlines() if not l.startswith(key + "=")]
        if value is not None:
            lines.append(f"{key}={value}")
        write(p, "\n".join(lines) + "\n")

    def test_pass(self):
        r = self.guard()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("pass", r.stdout)

    def test_no_bootenv(self):
        os.remove(os.path.join(self.root, "run/altura/boot.env"))
        self.assertRefused("bootenv")

    def test_safe_mode(self):
        self.env_set("ALTURA_BOOT_MODE", "safe")
        self.assertRefused("mode")

    def test_selinux(self):
        for v in ("failed", "absent", "skipped-ro-hooks", None):
            self.env_set("ALTURA_SELINUX", v)
            self.assertRefused("selinux")

    def test_ro_parts_flag(self):
        self.env_set("ALTURA_RO_PARTS", "partial")
        self.assertRefused("ro_parts")

    def test_ro_parts_sysfs(self):
        p = partdev(self.layout, "nvme")
        write(os.path.join(self.root, "sys/block/mmcblk0", p, "ro"), "0\n")
        self.assertRefused("ro_parts")

    def test_ro_whole_disk(self):
        write(os.path.join(self.root, "sys/block/mmcblk0boot0/ro"), "0\n")
        self.assertRefused("ro_parts")

    def test_store_and_bfm_parts_may_be_rw(self):
        # setUp made userdata, bootfail_info, rrecord, dfx writable; that passes
        self.assertEqual(self.guard().returncode, 0)
        # but userdata is only allowed rw when the store is on it
        self.env_set("ALTURA_STORE_KIND", "sdcard")
        self.assertRefused("ro_parts")

    def test_mount_unit_not_masked(self):
        os.remove(os.path.join(self.root, "etc/systemd/system/android-mount.service"))
        self.assertRefused("mount_unit")

    def test_mounter_not_stub(self):
        write(os.path.join(self.root, "usr/sbin/mount-android.sh"), "#!/bin/bash\nmount /dev/x /y\n")
        self.assertRefused("mounter")

    def test_include_missing(self):
        write(os.path.join(self.root, "var/lib/lxc/android/config"), "lxc.rootfs.path = x\n")
        self.assertRefused("lxc_include")

    def test_rules_file_missing(self):
        os.remove(os.path.join(self.root, "etc/altura-y9/lxc-android-blockdev.conf"))
        self.assertRefused("lxc_include")

    def test_wholedisk_file_missing(self):
        os.remove(os.path.join(self.root, "run/altura/lxc-blockdev-wholedisk.conf"))
        self.assertRefused("lxc_include")

    def test_fstab_not_filtered(self):
        shutil.copy(FSTAB, os.path.join(self.root, "var/lib/lxc/android/rootfs/vendor/etc/fstab.kirin710"))
        self.assertRefused("fstab")

    def test_internal_partition_mounted(self):
        self.mount_lines.append(f"/dev/{partdev(self.layout, 'modemnvm_img')} /mnvm2:0 ext4 rw 0 0")
        self.write_mounts()
        self.assertRefused("mounts")

    def test_vendor_mounted_rw(self):
        self.mount_lines.append(f"/dev/{self.vendor} /vendor2 erofs rw 0 0")
        self.write_mounts()
        self.assertRefused("mounts")

    def test_sd_card_mount_is_fine(self):
        self.mount_lines.append("/dev/mmcblk1p1 /media/sd exfat rw 0 0")
        self.write_mounts()
        self.assertEqual(self.guard().returncode, 0)


def partdev_safe(partname):
    with open(os.path.join(FIX, "sysblock-jkm.json")) as f:
        return partdev(json.load(f), partname)


# ------------------------------------------------------------------------------------ generator

class Generator(unittest.TestCase):
    def gen(self, bootenv, vendor):
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t)
        root = os.path.join(t, "root")
        write(os.path.join(root, "run/altura/boot.env"), bootenv)
        if vendor:
            write(os.path.join(root, "android/vendor/build.prop"), "x=1\n")
        dirs = [os.path.join(t, n) for n in ("normal", "early", "late")]
        r = run(["bash", GENERATOR] + dirs, env={"ALTURA_Y9_TEST_ROOT": root})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(dirs[0]), "wrote into the normal dir")
        self.assertFalse(os.path.exists(dirs[2]), "wrote into the late dir")
        return dirs[1]

    def test_safe_mode(self):
        early = self.gen("ALTURA_BOOT_MODE=safe\n", vendor=True)
        self.assertEqual(os.readlink(os.path.join(early, "default.target")),
                         "/usr/lib/systemd/system/altura-safe.target")
        self.assertEqual(os.readlink(os.path.join(early, "lxc@android.service")), "/dev/null")
        self.assertEqual(os.readlink(os.path.join(early, "altura-mobile-session.service")), "/dev/null")

    def test_hwcomposer_mode(self):
        early = self.gen("ALTURA_BOOT_MODE=normal\nALTURA_BOOTTEST=0\n", vendor=True)
        conf = os.path.join(early, "altura-mobile-session.service.d", "50-altura-hwcomposer.conf")
        entries = CR.parse_unit(open(conf).read())
        self.assertIn(("Unit", "Requires", "android-service@hwcomposer.service"), entries)
        self.assertIn(("Unit", "After", "android-service@hwcomposer.service"), entries)
        self.assertFalse(os.path.exists(os.path.join(early, "default.target")))

    def test_drm_mode(self):
        early = self.gen("ALTURA_BOOT_MODE=normal\n", vendor=False)
        self.assertEqual(os.listdir(early) if os.path.isdir(early) else [], [])

    def test_boottest_masks_hal_wait_units(self):
        # QEMU only: no hwcomposer drop-in, and the units that wait forever for Android HAL
        # services are masked so that systemd can finish starting up
        early = self.gen("ALTURA_BOOTTEST=1\n", vendor=True)
        self.assertEqual(sorted(os.listdir(early)),
                         ["bluebinder.service", "droidian-wcnss-enable.service", "sensorfwd.service"])
        for u in os.listdir(early):
            self.assertEqual(os.readlink(os.path.join(early, u)), "/dev/null")
        # never on the phone: without ALTURA_BOOTTEST=1 nothing is masked
        early = self.gen("ALTURA_BOOT_MODE=normal\nALTURA_BOOTTEST=0\n", vendor=True)
        self.assertFalse(os.path.exists(os.path.join(early, "sensorfwd.service")))

    def test_no_bootenv(self):
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t)
        r = run(["bash", GENERATOR, t + "/n", t + "/e", t + "/l"], env={"ALTURA_Y9_TEST_ROOT": t + "/none"})
        self.assertEqual(r.returncode, 0)

    def test_uses_argv2(self):
        text = open(GENERATOR).read()
        self.assertRegex(text, r"early=\$\{2")
        self.assertNotRegex(text, r"\$\{?1[}/]|\$\{?3[}/]")


# ------------------------------------------------------------------------------------ session

class Session(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.root = os.path.join(self.t, "root")
        os.makedirs(os.path.join(self.root, "run/altura"))

    def tearDown(self):
        shutil.rmtree(self.t)

    def session(self, *args, now=1000):
        return run(["bash", os.path.join(LIBEXEC, "session")] + list(args),
                   env={"ALTURA_Y9_TEST_ROOT": self.root, "ALTURA_Y9_LIBEXEC": LIBEXEC,
                        "ALTURA_Y9_NOW": str(now), "ALTURA_Y9_SESSION_DRYRUN": "1"})

    def state(self):
        out = {}
        for l in open(os.path.join(self.root, "run/altura/session.state")).read().splitlines():
            k, v = l.split("=", 1)
            out[k] = v
        return out

    def test_backend_choice(self):
        self.assertEqual(self.session("backend").stdout.strip(), "drm")
        write(os.path.join(self.root, "android/vendor/build.prop"), "x\n")
        self.assertEqual(self.session("backend").stdout.strip(), "hwcomposer")
        write(os.path.join(self.root, "run/altura/boot.env"), "ALTURA_BOOTTEST=1\n")
        self.assertEqual(self.session("backend").stdout.strip(), "drm")

    def test_drm_altura_session(self):
        self.assertEqual(self.session("prepare").returncode, 0)
        st = self.state()
        self.assertEqual((st["session"], st["backend"], st["renderer"]), ("altura", "drm", "pixman"))
        r = self.session("run")
        self.assertIn("WLR_BACKENDS=drm,libinput", r.stdout)
        self.assertIn("WLR_RENDERER=pixman", r.stdout)
        self.assertIn("GDK_DISABLE=gl", r.stdout)
        self.assertIn("GSK_RENDERER=cairo", r.stdout)
        self.assertIn("ALTURA_SHELL_LAYOUT=phone", r.stdout)
        self.assertRegex(r.stdout, r"EXEC phoc .*-E")

    def test_phoc_ini_keeps_phone_geometry(self):
        # our /etc/phosh/phoc.ini wins over the packaged one (which forces QEMU to 720x1440)
        write(os.path.join(self.root, "etc/phosh/phoc.ini"), "[output:Virtual-1]\nscale = 3\n")
        self.assertEqual(self.session("prepare").returncode, 0)
        r = self.session("run")
        self.assertIn("EXEC phoc -C " + os.path.join(self.root, "etc/phosh/phoc.ini") + " -E", r.stdout)
        ini = open(os.path.join(OVERLAY, "etc", "phosh", "phoc.ini")).read()
        self.assertIn("[output:Virtual-1]\nscale = 3", ini)
        self.assertIn("[output:HWCOMPOSER-1]\nscale = 3", ini)
        self.assertNotIn("720x1440", ini.split("[output:HWCOMPOSER-1]")[1])

    def test_vt_helper(self):
        self.assertEqual(self.session("vt", "x").returncode, 2)
        unit = open(os.path.join(OVERLAY, "usr", "lib", "systemd", "system", "altura-mobile-session.service")).read()
        self.assertIn("ExecStartPost=+-/usr/libexec/altura-y9/session vt 7", unit)
        self.assertNotIn("chvt", "\n".join(l for l in unit.splitlines() if not l.startswith("#")))

    def test_hwcomposer_phosh_session(self):
        write(os.path.join(self.root, "android/vendor/build.prop"), "x\n")
        write(os.path.join(self.root, "run/altura/session"), "phosh\n")
        self.session("prepare")
        r = self.session("run")
        self.assertIn("WLR_BACKENDS=hwcomposer,libinput", r.stdout)
        self.assertIn("EGL_PLATFORM=hwcomposer", r.stdout)
        self.assertIn("WLR_HWC_SKIP_VERSION_CHECK=1", r.stdout)
        self.assertIn("XDG_CURRENT_DESKTOP=Phosh:GNOME", r.stdout)
        self.assertIn("EXEC capsh --noamb -- -c exec\\ /usr/bin/phosh-session", r.stdout)
        self.assertEqual(self.state()["reason"], "config")

    def test_crash_fallback(self):
        for i, now in enumerate((1000, 1010, 1020)):
            self.session("prepare", now=now)
            self.assertEqual(self.state()["session"], "altura", i)
        self.session("prepare", now=1030)  # 3 earlier starts within 300 s = 3 crashes
        st = self.state()
        self.assertEqual((st["session"], st["reason"], st["fallback"]), ("phosh", "fallback", "1"))
        # stays on phosh for this boot even after the window
        self.session("prepare", now=5000)
        self.assertEqual(self.state()["session"], "phosh")

    def test_crashes_outside_window_do_not_count(self):
        for now in (1000, 1400, 1800, 2200):
            self.session("prepare", now=now)
        self.assertEqual(self.state()["session"], "altura")

    def test_phosh_execstart_matches_droidian_unit(self):
        # the command line of Droidian's phosh.service ExecStart (phosh 0.49, snapshot 101)
        text = open(os.path.join(LIBEXEC, "session")).read()
        self.assertIn('capsh --noamb -- -c "exec /usr/bin/phosh-session"', text)


# ------------------------------------------------------------------------------------ logs

FAKE_BIG = "#!/bin/bash\nhead -c 9437184 /dev/zero | tr '\\0' 'j'\n"
FAKE_SMALL = "#!/bin/bash\necho small output\n"


class Logs(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.root = os.path.join(self.t, "root")
        self.logs = os.path.join(self.root, "altura/store/altura/logs")
        self.cur = os.path.join(self.logs, "boot-0012")
        os.makedirs(self.cur)
        write(os.path.join(self.root, "run/altura/boot.env"),
              "ALTURA_STORE=/altura/store\nALTURA_LOGDIR=/altura/store/altura/logs/boot-0012\n")
        self.big = os.path.join(self.t, "big")
        self.small = os.path.join(self.t, "small")
        write(self.big, FAKE_BIG, 0o755)
        write(self.small, FAKE_SMALL, 0o755)

    def tearDown(self):
        shutil.rmtree(self.t)

    def logs_run(self, free_kb):
        return run(["bash", os.path.join(LIBEXEC, "logs")],
                   env={"ALTURA_Y9_TEST_ROOT": self.root, "ALTURA_Y9_LIBEXEC": LIBEXEC,
                        "ALTURA_Y9_FREE_KB": str(free_kb), "ALTURA_Y9_JOURNALCTL": self.big,
                        "ALTURA_Y9_DMESG": self.small, "ALTURA_Y9_SYSTEMCTL": self.small,
                        "ALTURA_Y9_MOUNTCMD": self.small})

    def test_free_space_gate(self):
        r = self.logs_run(2 * 1024 * 1024 - 1)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(os.listdir(self.cur), [])

    def test_file_cap(self):
        r = self.logs_run(10 * 1024 * 1024)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(os.path.getsize(os.path.join(self.cur, "journal.txt")), 8 * 1024 * 1024)
        for n in ("dmesg.txt", "failed.txt", "mounts.txt"):
            self.assertTrue(os.path.isfile(os.path.join(self.cur, n)))

    def test_prune_count_and_size(self):
        for i in range(1, 12):
            d = os.path.join(self.logs, f"boot-{i:04d}")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "dmesg.txt"), "wb") as f:
                f.write(b"x" * (7 * 1024 * 1024))
        self.logs_run(10 * 1024 * 1024)
        dirs = sorted(os.listdir(self.logs))
        self.assertIn("boot-0012", dirs)
        self.assertLessEqual(len(dirs), 10)
        total = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(self.logs) for f in fs)
        self.assertLessEqual(total, 64 * 1024 * 1024)
        self.assertNotIn("boot-0001", dirs)

    def test_logdir_outside_store_refused(self):
        write(os.path.join(self.root, "run/altura/boot.env"),
              "ALTURA_STORE=/altura/store\nALTURA_LOGDIR=/etc\n")
        r = self.logs_run(10 * 1024 * 1024)
        self.assertEqual(r.returncode, 0)
        self.assertIn("logs off", r.stdout)


# ------------------------------------------------------------------------------------ password

class Password(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.root = os.path.join(self.t, "root")
        self.cfg = os.path.join(self.root, "altura/store/altura/config")
        os.makedirs(self.cfg)
        os.makedirs(os.path.join(self.root, "home/altura"))
        write(os.path.join(self.root, "run/altura/boot.env"), "ALTURA_STORE=/altura/store\n")
        self.rec = os.path.join(self.t, "chpasswd.in")
        self.fake = os.path.join(self.t, "chpasswd")
        write(self.fake, f"#!/bin/bash\ncat > {self.rec}\n", 0o755)

    def tearDown(self):
        shutil.rmtree(self.t)

    def pw(self):
        return run(["bash", os.path.join(LIBEXEC, "password")],
                   env={"ALTURA_Y9_TEST_ROOT": self.root, "ALTURA_Y9_LIBEXEC": LIBEXEC,
                        "ALTURA_Y9_CHPASSWD": self.fake, "ALTURA_Y9_NO_CHOWN": "1"})

    def test_initial_password_applied_once(self):
        write(os.path.join(self.cfg, "initial-password"), "Qx7pLm2Za9\n", 0o600)
        r = self.pw()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(open(self.rec).read(), "altura:Qx7pLm2Za9\n")
        self.assertNotIn("Qx7pLm2Za9", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.cfg, "initial-password")))
        applied = os.path.join(self.cfg, "initial-password.applied")
        self.assertTrue(os.path.isfile(applied))
        self.assertEqual(stat.S_IMODE(os.stat(applied).st_mode), 0o600)
        os.remove(self.rec)
        self.pw()
        self.assertFalse(os.path.exists(self.rec), "applied twice")

    def test_bad_password_not_applied(self):
        write(os.path.join(self.cfg, "initial-password"), "a:b\n")
        self.pw()
        self.assertFalse(os.path.exists(self.rec))

    def test_authorized_keys(self):
        write(os.path.join(self.cfg, "authorized_keys"), "ssh-ed25519 AAAAC3Nz test\n")
        r = self.pw()
        self.assertEqual(r.returncode, 0, r.stderr)
        k = os.path.join(self.root, "home/altura/.ssh/authorized_keys")
        self.assertEqual(open(k).read(), "ssh-ed25519 AAAAC3Nz test\n")
        self.assertEqual(stat.S_IMODE(os.stat(k).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(k)).st_mode), 0o700)


# ------------------------------------------------------------------------------------ store-config

class StoreConfig(unittest.TestCase):
    def sc(self, bootenv, files):
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t)
        write(os.path.join(t, "run/altura/boot.env"), bootenv)
        for n, v in files.items():
            write(os.path.join(t, "altura/store/altura/config", n), v)
        r = run(["bash", os.path.join(LIBEXEC, "store-config")],
                env={"ALTURA_Y9_TEST_ROOT": t, "ALTURA_Y9_LIBEXEC": LIBEXEC})
        self.assertEqual(r.returncode, 0, r.stderr)
        return os.path.join(t, "run/altura")

    def test_copies_valid_choices_and_banner(self):
        run_dir = self.sc("ALTURA_STORE=/altura/store\nALTURA_MISC_BCB=wipe-pending\n",
                          {"session": "phosh\n", "usb": "rndis\n"})
        self.assertEqual(open(os.path.join(run_dir, "session")).read(), "phosh\n")
        self.assertEqual(open(os.path.join(run_dir, "usb")).read(), "rndis\n")
        banner = open(os.path.join(run_dir, "banner")).read()
        self.assertIn("A data wipe is pending in recovery. Do not enter recovery.", banner)

    def test_invalid_values_ignored_no_banner(self):
        run_dir = self.sc("ALTURA_STORE=/altura/store\nALTURA_MISC_BCB=none\n",
                          {"session": "$(reboot)\n", "usb": "mass-storage\n"})
        self.assertFalse(os.path.exists(os.path.join(run_dir, "session")))
        self.assertFalse(os.path.exists(os.path.join(run_dir, "usb")))
        self.assertFalse(os.path.exists(os.path.join(run_dir, "banner")))

    def test_bootenv_never_executed(self):
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t)
        marker = os.path.join(t, "pwned")
        write(os.path.join(t, "run/altura/boot.env"), f"ALTURA_STORE=$(touch {marker})\ntouch {marker}\n")
        run(["bash", os.path.join(LIBEXEC, "store-config")],
            env={"ALTURA_Y9_TEST_ROOT": t, "ALTURA_Y9_LIBEXEC": LIBEXEC})
        self.assertFalse(os.path.exists(marker))


# ------------------------------------------------------------------------------------ units

class Units(unittest.TestCase):
    def unit(self, name):
        return CR.parse_unit(open(os.path.join(UNITS, name)).read())

    def test_hwcomposer_dropin_masked(self):
        with tempfile.TemporaryDirectory() as t:
            shutil.copytree(os.path.join(FIX, "units"), t, dirs_exist_ok=True)
            entries, _ = CR.effective_unit(t, "android-service@hwcomposer.service")
            self.assertIn("phosh.service", CR.unit_values(entries, "Unit", "BindsTo"))
            d = os.path.join(t, "etc/systemd/system/android-service@hwcomposer.service.d")
            os.makedirs(d)
            os.symlink("/dev/null", os.path.join(d, "20-phosh.conf"))
            entries, files = CR.effective_unit(t, "android-service@hwcomposer.service")
            self.assertNotIn("phosh.service", CR.unit_values(entries, "Unit", "BindsTo"))
            self.assertTrue(any(f.endswith("10-hwcomposer.conf") for f in files))
            self.assertIn(("Service", "ExecStart", "/usr/lib/halium-wrappers/android-service.sh %i start"), entries)

    def test_guard_dropin(self):
        e = CR.parse_unit(open(os.path.join(OVERLAY, "etc/systemd/system/lxc@android.service.d/10-altura-guard.conf")).read())
        self.assertIn(("Service", "ExecCondition", "/usr/libexec/altura-y9/container-guard"), e)
        self.assertIn("altura-y9-lxc-rules.service", CR.unit_values(e, "Unit", "Requires"))
        self.assertIn("altura-y9-android-mount.service", CR.unit_values(e, "Unit", "Requires"))

    def test_session_unit(self):
        e = self.unit("altura-mobile-session.service")
        for kv in [("Service", "User", "altura"), ("Service", "PAMName", "login"),
                   ("Service", "TTYPath", "/dev/tty7"),
                   ("Service", "ExecStart", "/usr/libexec/altura-y9/session run"),
                   ("Install", "WantedBy", "graphical.target")]:
            self.assertIn(kv, e)

    def test_usbnet_holds_ssh_until_address(self):
        # sshd listens only on 172.16.42.1 and Debian's ssh.service does not restart after exit 255
        e = self.unit("altura-y9-usbnet.service")
        self.assertIn(("Unit", "Before", "ssh.service"), e)
        self.assertIn(("Service", "ExecStartPost", "/usr/libexec/altura-y9/usbnet wait"), e)
        text = open(os.path.join(LIBEXEC, "usbnet")).read()
        self.assertIn('if [ "${1:-}" = wait ]; then', text)

    def test_boottest_unit_inert_on_phone(self):
        e = self.unit("altura-boottest.service")
        self.assertIn(("Unit", "ConditionKernelCommandLine", "altura.boottest=1"), e)
        self.assertIn(("Service", "ExecStart", "/usr/libexec/altura-y9/boottest"), e)

    def test_safe_target(self):
        e = self.unit("altura-safe.target")
        wants = CR.unit_values(e, "Unit", "Wants")
        self.assertIn("altura-y9-usbnet.service", wants)
        self.assertIn("ssh.service", wants)
        self.assertIn(("Unit", "Requires", "multi-user.target"), e)
        self.assertIn("lxc@android.service", CR.unit_values(e, "Unit", "Conflicts"))

    def test_android_mount_unit(self):
        e = self.unit("altura-y9-android-mount.service")
        self.assertIn(("Service", "Environment", "BIND_MOUNT_PATH=/var/lib/lxc/android/rootfs"), e)
        self.assertIn(("Install", "RequiredBy", "lxc@android.service"), e)

    def test_logs_timer(self):
        e = self.unit("altura-y9-logs.timer")
        self.assertIn(("Timer", "OnBootSec", "60s"), e)
        self.assertIn(("Timer", "OnUnitActiveSec", "10min"), e)

    def test_config_dropins(self):
        def read(rel):
            return open(os.path.join(OVERLAY, rel)).read()
        self.assertIn("Storage=volatile", read("etc/systemd/journald.conf.d/50-altura-y9.conf"))
        logind = read("etc/systemd/logind.conf.d/50-altura-y9.conf")
        self.assertIn("HandlePowerKey=ignore", logind)
        self.assertIn("HandlePowerKeyLongPress=poweroff", logind)
        sshd = read("etc/ssh/sshd_config.d/50-altura-y9.conf")
        for l in ("ListenAddress 172.16.42.1", "PermitRootLogin no", "PasswordAuthentication yes"):
            self.assertIn(l, sshd.splitlines())
        self.assertIn('UDISKS_IGNORE}="1"', read("etc/udev/rules.d/61-altura-y9-hide-internal.rules"))
        pk = read("etc/polkit-1/rules.d/10-altura-y9-udisks.rules")
        for a in ("modify-device", "format-device", "open-device", "filesystem-mount-system",
                  "filesystem-mount-other-seat", "loop-"):
            self.assertIn(a, pk)
        prefs = read("etc/apt/preferences.d/altura-y9-no-bootimage")
        self.assertIn("Package: flash-bootimage linux-bootimage-*", prefs)
        self.assertIn("Pin-Priority: -1", prefs)
        src = read("etc/apt/sources.list.d/altura-y9.list")
        self.assertIn("signed-by=/usr/share/keyrings/altura-droidian-snapshots.gpg", src)
        self.assertIn("http://releases.droidian.org/snapshots/101.20261023 rolling main contrib non-free", src)

    def test_stub_is_two_lines(self):
        lines = open(os.path.join(OVERLAY, "usr/share/altura-y9/mount-android.sh.stub")).read().splitlines()
        self.assertEqual(lines, ["#!/bin/sh", 'exec /usr/libexec/altura-y9/mount-android "$@"'])


# ------------------------------------------------------------------------------------ static

# files in the overlay that belong to the installer agent (checked by its own tests)
NOT_OURS = {"bootctl", "clear-bcb", "y9-android.json", "org.altura.y9.bootctl.policy"}


class Static(unittest.TestCase):
    def shipped(self):
        files = []
        for top in (os.path.join(CONF, "overlay"), os.path.join(CONF, "hooks")):
            for d, _, names in os.walk(top):
                files += [os.path.join(d, n) for n in names if n not in NOT_OURS]
        files += [os.path.join(SCRIPTS, n) for n in ("build-rootfs.sh", "make-stub-debs.sh",
                                                      "make-rootfs-image.sh")]
        return files

    def test_no_partition_writers(self):
        bad = re.compile(r"\bdd\b[^\n]*\bof=|\bmkfs\.(f2fs|vfat|exfat)|\bresize2fs\b|\bfsck\.f2fs\b|"
                         r"fastboot\s+(flash|erase|format|oem)|blockdev\s+--setrw|\bsgdisk\b|(^|[;&|(]\s*)parted\s|"
                         r"(^|[;&|(]\s*)(blkdiscard|wipefs)\s|>\s*/dev/(mmcblk|sd[a-z]|block/)")
        hits = []
        for f in self.shipped():
            if os.path.basename(f) in ("check-rootfs.py",):
                continue
            for i, line in enumerate(open(f, errors="replace").read().splitlines(), 1):
                if line.lstrip().startswith(("#", "//")):
                    continue
                if bad.search(line):
                    hits.append(f"{os.path.relpath(f, REPO)}:{i}: {line.strip()}")
        self.assertEqual(hits, [])

    def test_mkfs_only_on_image_files(self):
        text = open(os.path.join(SCRIPTS, "make-rootfs-image.sh")).read()
        code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
        for m in re.finditer(r"mkfs\.ext4 -[^\n]*(\n\t[^\n]*)*", code):
            self.assertRegex(m.group(0), r'"\$OUT/(rootfs|home)\.img"')
        for m in re.finditer(r"(?m)^\s*e2fsck -[^\n]*", code):
            self.assertRegex(m.group(0), r'"\$OUT/\$img"')

    def test_no_reboot_to_recovery(self):
        for f in self.shipped():
            text = open(f, errors="replace").read()
            self.assertNotRegex(text, r"reboot[^\n]*recovery", f)

    def test_no_scratch_or_ai_names(self):
        words = ["cla" + "ude", "anthr" + "opic", "open" + "ai", "chat" + "gpt"]
        pat = re.compile(r"\b(" + "|".join(words) + r")\b", re.IGNORECASE)
        files = self.shipped() + [os.path.join(CONF, n) for n in
                                  ("droidian.lock", "packages.txt", "exclude.txt", "audit-allow.txt")]
        files += [os.path.join(SCRIPTS, "check-rootfs.py"), __file__]
        for f in files:
            self.assertIsNone(pat.search(open(f, errors="replace").read()), f)
            self.assertNotIn("/tmp/" + words[0], open(f, errors="replace").read(), f)

    def test_scripts_are_executable_and_parse(self):
        for f in self.shipped():
            first = open(f, errors="replace").readline()
            if not first.startswith("#!"):
                continue
            if f.endswith("common.sh"):
                continue
            self.assertTrue(os.access(f, os.X_OK), f)
            sh = "sh" if first.strip() in ("#!/bin/sh",) else "bash"
            r = run([sh, "-n", f])
            self.assertEqual(r.returncode, 0, f + r.stderr)

    @unittest.skipIf(shutil.which("shellcheck") is None, "shellcheck not installed")
    def test_shellcheck(self):
        bash_files = [f for f in self.shipped() if open(f, errors="replace").readline().startswith("#!") and
                      "bash" in open(f, errors="replace").readline()]
        sh_files = [f for f in self.shipped() if open(f, errors="replace").readline().strip() == "#!/bin/sh"]
        # plain shellcheck, exactly as the workflow runs it (no -x)
        r = run(["shellcheck"] + bash_files)
        self.assertEqual(r.returncode, 0, r.stdout)
        r = run(["shellcheck", "-s", "sh"] + sh_files)
        self.assertEqual(r.returncode, 0, r.stdout)


if __name__ == "__main__":
    unittest.main()
