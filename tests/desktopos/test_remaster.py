"""Experience Desktop OS: remaster pipeline end to end on a mock base ISO, plus static checks.

  python3 -m unittest discover -s tests/desktopos -p 'test_remaster.py' -v

The end-to-end tests need xorriso, e2fsprogs, erofs-utils, squashfs-tools, mtools and isolinux
(apt: xorriso e2fsprogs erofs-utils squashfs-tools mtools isolinux syslinux-common); they skip
when a tool is missing. They run unprivileged: nothing is mounted.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mockiso  # noqa: E402

REPO = mockiso.REPO
SCRIPTS = os.path.join(REPO, "scripts", "desktopos")
CONFIG = os.path.join(REPO, "desktop-os")
sys.path.insert(0, os.path.join(REPO, "scripts", "desktopos"))
import version as product_version  # noqa: E402

VERSION = product_version.read()          # desktop-os/VERSION
NAME = product_version.iso_name(VERSION)  # ExperienceDesktopOS-<version>-x86_64
VOLID = product_version.volume_id(VERSION)
LABEL = "u:object_r:system_file:s0"
# words that must not appear in boot menu titles or desktop-os/ text we ship (vendor trademarks)
TRADEMARKS = ("google", "apple", "youtube", "android one", "windows", "microsoft", "ubuntu", "fedora",
              "debian", "intel inside", "chrome", "gmail", "play store", "playstore")


def sh(*cmd, check=True, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, check=check, **kw)


def debugfs(img, req):
    return sh("debugfs", "-R", req, img).stdout


def stat(img, path):
    r = subprocess.run(["debugfs", "-R", f"stat {path}", img], capture_output=True, text=True)
    if "File not found" in r.stderr or not r.stdout.strip():
        return None
    m = re.search(r"Type:\s+(\S+)\s+Mode:\s+(\d+)", r.stdout)
    u = re.search(r"User:\s+(\d+)\s+Group:\s+(\d+)", r.stdout)
    return {"type": m.group(1), "mode": int(m.group(2), 8), "uid": int(u.group(1)), "gid": int(u.group(2))}


def label(img, path, tmp):
    out = os.path.join(tmp, "lab")
    if os.path.exists(out):
        os.unlink(out)
    debugfs(img, f"ea_get -f {out} {path} security.selinux")
    return open(out, "rb").read().rstrip(b"\0").decode() if os.path.exists(out) else None


def iso_extract(iso, path, dest):
    sh("xorriso", "-osirrox", "on", "-indev", iso, "-extract", path, dest)
    return dest


def rows(path, n):
    out = []
    for ln in open(path):
        ln = ln.split("#", 1)[0].strip()
        if ln:
            out.append(ln.split())
            assert len(out[-1]) == n, ln
    return out


@unittest.skipIf(mockiso.have_tools(), f"missing tools: {mockiso.have_tools()}")
class RemasterEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="edos-test-")
        t = cls.tmp
        os.makedirs(os.path.join(t, "b"))
        cls.base = mockiso.build_base_iso(os.path.join(t, "b"), os.path.join(t, "base.iso"))
        cls.lock = os.path.join(t, "base.lock")
        mockiso.write_lock(cls.lock, cls.base)
        cls.brand = os.path.join(t, "brand")
        mockiso.build_branding(cls.brand)
        cls.config = mockiso.build_config(os.path.join(t, "cfg"))
        cls.apks = os.path.join(t, "apks")
        mockiso.build_apks(cls.apks, cls.config)
        cls.out = os.path.join(t, "out")
        cls.r = cls.remaster(cls.out)
        if cls.r.returncode != 0:
            raise AssertionError(cls.r.stdout + cls.r.stderr)
        cls.iso = os.path.join(cls.out, NAME + ".iso")
        # the system image as shipped: ISO -> system.sfs -> system.img
        x = os.path.join(t, "x")
        os.makedirs(x)
        iso_extract(cls.iso, "/system.sfs", os.path.join(x, "system.sfs"))
        sh("unsquashfs", "-d", os.path.join(x, "sfs"), os.path.join(x, "system.sfs"))
        cls.img = os.path.join(x, "sfs", "system.img")

    @classmethod
    def remaster(cls, out, *extra, base=None, lock=None):
        env = dict(os.environ, SOURCE_DATE_EPOCH="1767225600")
        return subprocess.run(["bash", os.path.join(SCRIPTS, "remaster.sh"), "--base", base or cls.base,
                               "--apks", cls.apks, "--branding", cls.brand, "--out", out, "--config", cls.config,
                               "--lock", lock or cls.lock, *extra], capture_output=True, text=True, env=env)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_outputs_and_sha256sums(self):
        files = sorted(os.listdir(self.out))
        for f in (NAME + ".iso", NAME + ".manifest.json", f"ExperienceDesktopOS-{VERSION}-sources.tar.xz", "SHA256SUMS",
                  "NOTICE.txt"):
            self.assertIn(f, files)
        sums = {}
        for ln in open(os.path.join(self.out, "SHA256SUMS")):
            h, n = ln.split()
            sums[n] = h
        self.assertEqual(set(sums), {f for f in files if os.path.isfile(os.path.join(self.out, f)) and f != "SHA256SUMS"})
        for n, h in sums.items():
            self.assertEqual(hashlib.sha256(open(os.path.join(self.out, n), "rb").read()).hexdigest(), h, n)

    def test_removed_paths(self):
        for (p,) in rows(os.path.join(CONFIG, "remove.txt"), 1):
            self.assertIsNone(stat(self.img, p), p)
        # kept on purpose
        for p in ("/system/system_ext/priv-app/Launcher3QuickStep", "/system/system_ext/priv-app/BlissSystemUI",
                  "/system/system_ext/priv-app/Settings"):
            self.assertIsNotNone(stat(self.img, p), p)

    def test_installed_apps_modes_owners_labels(self):
        apps = rows(os.path.join(CONFIG, "apps.txt"), 3)
        self.assertIn(["desktopos", "system/priv-app", "ExperienceDesktop"], apps)
        for module, part, name in apps:
            d, f = f"/{part}/{name}", f"/{part}/{name}/{name}.apk"
            sd, sf = stat(self.img, d), stat(self.img, f)
            self.assertEqual((sd["type"], sd["mode"] & 0o7777, sd["uid"], sd["gid"]), ("directory", 0o755, 0, 0), d)
            self.assertEqual((sf["type"], sf["mode"] & 0o7777, sf["uid"], sf["gid"]), ("regular", 0o644, 0, 0), f)
            self.assertEqual(label(self.img, d, self.tmp), LABEL, d)
            self.assertEqual(label(self.img, f, self.tmp), LABEL, f)
            got = os.path.join(self.tmp, "apk")
            debugfs(self.img, f"dump {f} {got}")
            self.assertEqual(open(got, "rb").read(), open(os.path.join(self.apks, name + ".apk"), "rb").read())

    def test_overlay_installed(self):
        ov = os.path.join(self.config, "overlay")
        n = 0
        for root, _ds, fs in os.walk(ov):
            for f in fs:
                p = "/" + os.path.relpath(os.path.join(root, f), ov)
                st = stat(self.img, p)
                self.assertEqual((st["mode"] & 0o7777, st["uid"], st["gid"]), (0o644, 0, 0), p)
                self.assertEqual(label(self.img, p, self.tmp), LABEL, p)
                n += 1
        self.assertGreater(n, 0)
        # a directory the overlay created (sysconfig does not exist in the mock base)
        st = stat(self.img, "/system/etc/sysconfig")
        self.assertEqual((st["type"], st["mode"] & 0o7777), ("directory", 0o755))
        self.assertEqual(label(self.img, "/system/etc/sysconfig", self.tmp), LABEL)

    def test_build_prop_and_bootanimation(self):
        prop = debugfs(self.img, "cat /system/build.prop")
        self.assertIn(f"\nro.experience.desktop.version={VERSION}\n", prop)
        self.assertIn("\nro.experience.desktop.base=BlissOS-16.9.7-foss-20241011\n", prop)
        self.assertIn("ro.build.fingerprint=Android-x86/bliss_x86_64/x86_64:13/TQ3A.230901.001.C1/151:userdebug/test-keys\n", prop)
        self.assertEqual(prop.count("ro.build.fingerprint="), 1)
        st = stat(self.img, "/system/build.prop")
        self.assertEqual((st["mode"] & 0o7777, st["uid"], st["gid"]), (0o600, 0, 0))   # as the base has it
        self.assertEqual(label(self.img, "/system/build.prop", self.tmp), LABEL)
        got = os.path.join(self.tmp, "anim")
        debugfs(self.img, f"dump /system/media/bootanimation.zip {got}")
        self.assertEqual(open(got, "rb").read(), open(os.path.join(self.brand, "media/bootanimation.zip"), "rb").read())
        self.assertEqual(label(self.img, "/system/media/bootanimation.zip", self.tmp), LABEL)

    def test_adb_locked_and_nothing_else_changed(self):
        prop = debugfs(self.img, "cat /system/build.prop")
        self.assertIn("\nro.adb.secure=1\n", prop)
        self.assertNotIn("ro.adb.secure=0", prop)
        # every other base line is untouched, in order
        base = [ln for ln in mockiso.SYSTEM_FILES["system/build.prop"][1].decode().splitlines()
                if not ln.startswith("ro.adb.secure=")]
        self.assertEqual([ln for ln in prop.splitlines() if ln in base], base)
        self.assertIn("ro.debuggable=1\npersist.sys.usb.config=adb\n", prop)
        # another prop file that defines the key is changed the same way and keeps its own label
        v = debugfs(self.img, "cat /system/vendor/build.prop")
        self.assertEqual(v, mockiso.SYSTEM_FILES["system/vendor/build.prop"][1].decode().replace("ro.adb.secure=0", "ro.adb.secure=1"))
        self.assertEqual(label(self.img, "/system/vendor/build.prop", self.tmp), mockiso.VENDOR_LABEL)
        self.assertEqual(stat(self.img, "/system/vendor/build.prop")["mode"] & 0o7777, 0o644)
        # a prop file without the key is not touched
        self.assertEqual(debugfs(self.img, "cat /system/system_ext/etc/build.prop"),
                         mockiso.SYSTEM_FILES["system/system_ext/etc/build.prop"][1].decode())
        rep = json.load(open(os.path.join(self.out, "checks", "system-image.json")))
        self.assertEqual(len(rep["prop_overrides"]), 2)
        self.assertTrue(all(o["ok"] for o in rep["prop_overrides"]))
        m = json.load(open(os.path.join(self.out, NAME + ".manifest.json")))
        self.assertEqual(m["properties_changed"], {"ro.adb.secure": "1"})

    def test_only_allowed_overrides(self):
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "sysimg.py"), "plan", "--config", self.config,
                            "--apks", self.apks, "--epoch", "1", "--out", os.path.join(self.tmp, "p.json"),
                            "--prop-override", "ro.build.fingerprint=x"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refusing", r.stderr)
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "sysimg.py"), "plan", "--config", self.config,
                            "--apks", self.apks, "--epoch", "1", "--out", os.path.join(self.tmp, "p.json"),
                            "--prop-override", "ro.adb.secure=0"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "sysimg.py"), "plan", "--config", self.config,
                            "--apks", self.apks, "--epoch", "1", "--out", os.path.join(self.tmp, "p.json"),
                            "--prop-override", "persist.sys.usb.config=none"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)

    def test_fonts_customization_pruned(self):
        xml = debugfs(self.img, "cat /system/product/etc/fonts_customization.xml")
        self.assertNotIn("GoogleSans", xml)
        self.assertNotIn("google-sans", xml)
        self.assertNotIn("SamsungOne", xml)
        self.assertIn('name="kept-sans"', xml)
        self.assertIn('<alias name="kept-sans-regular" to="kept-sans" weight="400" />', xml)
        self.assertIn('name="mixed"', xml)                 # a family keeps its other fonts
        self.assertIn("<!-- licence header -->", xml)
        self.assertNotIn("<!-- Vendor -->", xml)
        import xml.etree.ElementTree as ET
        ET.fromstring(xml)
        self.assertEqual(label(self.img, "/system/product/etc/fonts_customization.xml", self.tmp), LABEL)
        self.assertIsNotNone(stat(self.img, "/system/product/fonts/KeptSans-Regular.ttf"))
        rep = json.load(open(os.path.join(self.out, "checks", "fonts-customization.json")))
        self.assertEqual(rep["removed_families"], ["google-sans"])

    def test_install_img_without_refind(self):
        inst = iso_extract(self.iso, "/install.img", os.path.join(self.tmp, "install-r.img"))
        listing = sh(sys.executable, os.path.join(SCRIPTS, "cpio_patch.py"), inst, "--list").stdout
        self.assertNotIn("refind", listing)
        self.assertIn(" bin/sgdisk\n", listing)          # everything else stays
        s1 = os.path.join(self.tmp, "1-install-r")
        sh(sys.executable, os.path.join(SCRIPTS, "cpio_patch.py"), inst, "--extract", f"scripts/1-install={s1}")
        text = open(s1).read()
        self.assertNotIn('\\"rEFInd Boot Manager\\"', text)
        self.assertIn('\\"Grub2 EFI Bootloader\\"', text)
        self.assertEqual(subprocess.run(["bash", "-n", s1]).returncode, 0)
        self.assertNotIn("refind", open(os.path.join(self.out, "checks", "install-img.txt")).read())
        tmpl = os.path.join(self.tmp, "tmpl-r")
        sh(sys.executable, os.path.join(SCRIPTS, "cpio_patch.py"), inst, "--extract", f"grub2/efi/boot/android.cfg={tmpl}")
        self.assertNotIn("/EFI/ExperienceDesktop/", open(tmpl).read())   # no entry that starts itself again

    def test_cpio_delete_rules(self):
        src = os.path.join(self.tmp, "c.img")
        open(src, "wb").write(mockiso.cpio([("a", 0o40755, None), ("a/b", 0o100644, b"x"), ("ab", 0o100644, b"y")]))
        out = os.path.join(self.tmp, "c2.img")
        sh(sys.executable, os.path.join(SCRIPTS, "cpio_patch.py"), src, out, "--delete", "a")
        listing = sh(sys.executable, os.path.join(SCRIPTS, "cpio_patch.py"), out, "--list").stdout
        self.assertEqual([ln.split()[-1] for ln in listing.splitlines()], ["ab", "TRAILER!!!"])
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "cpio_patch.py"), src, out, "--delete", "zz"],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)

    def test_checks_kept(self):
        log = open(os.path.join(self.out, "checks", "e2fsck-after-edit.log")).read()
        self.assertRegex(log, r"(?m)^rc=[01]$")

    def test_sfs_compression(self):
        x = os.path.join(self.tmp, "default.sfs")
        iso_extract(self.iso, "/system.sfs", x)
        self.assertIn("Compression zstd", sh("unsquashfs", "-s", x).stdout)      # the default
        out = os.path.join(self.tmp, "xz")
        r = self.remaster(out, "--sfs-comp", "xz")
        self.assertEqual(r.returncode, 0, r.stderr)
        x = os.path.join(self.tmp, "xz.sfs")
        iso_extract(os.path.join(out, NAME + ".iso"), "/system.sfs", x)
        self.assertIn("Compression xz", sh("unsquashfs", "-s", x).stdout)
        self.assertIn("xz", json.load(open(os.path.join(out, NAME + ".manifest.json")))["system_img"]["container"])

    def test_system_image_clean_and_same_size(self):
        self.assertEqual(subprocess.run(["e2fsck", "-fn", self.img], capture_output=True).returncode, 0)
        m = json.load(open(os.path.join(self.out, NAME + ".manifest.json")))
        self.assertEqual(os.path.getsize(self.img), m["system_img"]["bytes"])
        self.assertEqual(m["iso"]["volume_id"], VOLID)
        self.assertEqual(m["version"], VERSION)
        self.assertEqual(sorted(m["removed"]), sorted(r[0] for r in rows(os.path.join(CONFIG, "remove.txt"), 1)))
        self.assertTrue(all(len(a["sha256"]) == 64 for a in m["apps"]))
        self.assertIn("BlissOS 16.9.7 FOSS", m["base_credit"])

    def test_iso_layout(self):
        files = open(os.path.join(self.out, "checks", "files.txt")).read().split()
        self.assertIn("/system.sfs", files)
        self.assertNotIn("/system.efs", files)
        self.assertIn("/boot/grub/theme/background.png", files)
        self.assertNotIn("/boot/grub/theme/icons-ubuntu.png", files)   # the base theme is replaced whole
        info = open(iso_extract(self.iso, "/.disk/info", os.path.join(self.tmp, "info"))).read()
        self.assertEqual(info.strip(), f"Experience Desktop OS {VERSION} x86_64")

    def test_el_torito_and_volume_id(self):
        r = sh("xorriso", "-indev", self.iso, "-report_el_torito", "plain").stdout
        self.assertRegex(r, r"El Torito boot img :\s+1\s+BIOS\s+y\s+none")
        self.assertRegex(r, r"El Torito boot img :\s+2\s+UEFI\s+y\s+none")
        self.assertRegex(r, r"El Torito img path :\s+1\s+/isolinux/isolinux.bin")
        self.assertRegex(r, r"El Torito img path :\s+2\s+/boot/grub/efi.img")
        sa = sh("xorriso", "-indev", self.iso, "-report_system_area", "plain").stdout
        self.assertIn("MBR isohybrid", sa)
        self.assertIn("GPT", sa)
        self.assertRegex(sa, r"GPT partition path :\s+2\s+/boot/grub/efi.img")
        pvd = sh("xorriso", "-indev", self.iso, "-pvd_info").stdout
        self.assertRegex(pvd, rf"Volume Id\s+: {VOLID}\n")

    def test_boot_menus(self):
        g = open(iso_extract(self.iso, "/boot/grub/grub.cfg", os.path.join(self.tmp, "g"))).read()
        a = open(iso_extract(self.iso, "/efi/boot/android.cfg", os.path.join(self.tmp, "a"))).read()
        i = open(iso_extract(self.iso, "/isolinux/isolinux.cfg", os.path.join(self.tmp, "i"))).read()
        self.assertRegex(g, r"(?m)^set timeout=5$")
        self.assertIn('set live="(Live)"', g)
        self.assertIn(f'set title="Experience Desktop OS {VERSION} $1"', a)
        self.assertNotIn("@VERSION@", a + i + g)
        first = re.search(r'(?m)^add_entry "([^"]*)"(.*)$', a)
        self.assertEqual(first.group(1), "$live")          # -> "Experience Desktop OS <version> (Live)"
        self.assertEqual(first.group(2).split(), ["quiet", "PC_MODE=1"])
        for want in ("INSTALL=1", "HWC=drm_minigbm GRALLOC=minigbm_arcvm", "nomodeset HWACCEL=0", "DEBUG=2"):
            self.assertIn(want, a)
        self.assertNotIn("BlissOS-16.9.7 2024", a)
        self.assertRegex(i, r"(?m)^timeout 50$")
        labels = re.findall(r"(?m)^label (\S+)\n\tmenu label (.*)\n\tkernel (\S+)\n\tappend (.*)$", i)
        self.assertEqual(labels[0][0], "livem")
        self.assertEqual(labels[0][1], f"Experience Desktop OS {VERSION} (^Live)")
        self.assertIn(("install", f"Experience Desktop OS {VERSION} - ^Install to hard disk"), [(x[0], x[1]) for x in labels])
        self.assertIn("PC_MODE=1", labels[0][3].split())
        self.assertIn("quiet", labels[0][3].split())
        self.assertNotIn("BlissOS", i)

    def test_initrd_and_installer_branding(self):
        ird = iso_extract(self.iso, "/initrd.img", os.path.join(self.tmp, "initrd.img"))
        init, ver = os.path.join(self.tmp, "init"), os.path.join(self.tmp, "ver")
        sh(sys.executable, os.path.join(SCRIPTS, "cpio_patch.py"), ird, "--extract", f"init={init}",
           "--extract", f"scripts/00-ver={ver}")
        t = open(init).read()
        self.assertIn(f"EXPERIENCE DESKTOP OS {VERSION}", t)
        self.assertNotIn("Blissful", t)
        self.assertIn("License: GNU Public License", t)
        self.assertIn("Modified by BlissLabs & Contributors", t)
        # VER is also the installed system's folder (android-<VER>): the installer's upgrade looks for it
        self.assertEqual(open(ver).read(), f'VER={VERSION}\nOS_TITLE="Experience Desktop OS"\n')
        listing = sh(sys.executable, os.path.join(SCRIPTS, "cpio_patch.py"), ird, "--list").stdout
        self.assertRegex(listing, r"0100750 0:0 +\d+ init\n")      # mode/owner kept
        inst = iso_extract(self.iso, "/install.img", os.path.join(self.tmp, "install.img"))
        s1, tmpl = os.path.join(self.tmp, "1-install"), os.path.join(self.tmp, "tmpl")
        sh(sys.executable, os.path.join(SCRIPTS, "cpio_patch.py"), inst, "--extract", f"scripts/1-install={s1}",
           "--extract", f"grub2/efi/boot/android.cfg={tmpl}")
        self.assertIn('EFI_LABEL="ExperienceDesktop"', open(s1).read())
        self.assertIn(f'BACK_TITLE="Experience Desktop OS {VERSION} installer - ', open(s1).read())
        self.assertIn('set title="OS_TITLE VER $1"', open(tmpl).read())
        self.assertIn("linux $kd/kernel CMDLINE $src $@", open(tmpl).read())
        src = sh("tar", "-tJf", os.path.join(self.out, f"ExperienceDesktopOS-{VERSION}-sources.tar.xz")).stdout.split()
        for want in ("initrd/init", "initrd/init.base", "install/1-install", "NOTICE", "repo/scripts/desktopos/remaster.sh",
                     "repo/apps/experience-suite/settings.gradle.kts", "repo/desktop-os/third-party-sources.txt"):
            self.assertTrue(any(p.endswith(want) for p in src), want)
        self.assertFalse(any("/build/" in p and "/apps/experience-suite/" in p for p in src))
        self.assertFalse(any(p.endswith(("local.properties", ".jks", ".keystore")) for p in src))

    def test_notice_names_kernel_source(self):
        n = open(os.path.join(self.out, "NOTICE.txt")).read()
        self.assertIn("https://github.com/android-generic/kernel_common", n)
        self.assertIn("874e123a2f570d0a99a976cfda74c25600fe2c14", n)
        self.assertIn("nothing has been tested on a real pc", n.lower())
        self.assertIn("https://github.com/tiann/KernelSU", n)
        self.assertIn("bd9fcc5417dc223150708a7bb102182598b800c4", n)
        self.assertIn("bec189cd65d7a789ee3f0242e9df7f4296368ee7", n)     # installer source pin
        self.assertIn("BusyBox v1.36.1", n)                                 # third-party-sources.txt appended
        self.assertIn("SELinux runs in permissive mode", n)
        self.assertNotRegex(n, r"@[A-Z_]+@")
        self.assertIn(f"Experience Desktop OS {VERSION} (x86_64) - notices", n)
        self.assertIn(f"ExperienceDesktopOS-{VERSION}-kernel-source-6.1.112-gloria-xanmod1.tar.xz", n)

    def test_size_guard_and_split(self):
        out = os.path.join(self.tmp, "small")
        r = self.remaster(out, "--max-bytes", "1048576")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("use --split", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(out, NAME + ".iso")))
        out2 = os.path.join(self.tmp, "split")
        r = self.remaster(out2, "--max-bytes", "1048576", "--split")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(os.path.join(out2, NAME + ".iso.part00")))

    def test_rejects_wrong_base(self):
        bad = os.path.join(self.tmp, "bad.lock")
        txt = open(self.lock).read()
        open(bad, "w").write(re.sub(r"sha256=\w+", "sha256=" + "0" * 64, txt))
        r = self.remaster(os.path.join(self.tmp, "bad"), lock=bad)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("sha256", r.stderr)

    def test_reproducible(self):
        out = os.path.join(self.tmp, "again")
        r = self.remaster(out)
        self.assertEqual(r.returncode, 0, r.stderr)
        a = json.load(open(os.path.join(self.out, NAME + ".manifest.json")))
        b = json.load(open(os.path.join(out, NAME + ".manifest.json")))
        self.assertEqual(a["system_img"]["sha256"], b["system_img"]["sha256"])


class Static(unittest.TestCase):
    def test_shellcheck(self):
        if not shutil.which("shellcheck"):
            self.skipTest("shellcheck missing")
        scripts = [os.path.join(SCRIPTS, f) for f in os.listdir(SCRIPTS) if f.endswith(".sh")]
        r = subprocess.run(["shellcheck", *scripts], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_base_lock(self):
        kv = {}
        for ln in open(os.path.join(CONFIG, "base.lock")):
            ln = ln.strip()
            if ln and not ln.startswith("#"):
                self.assertRegex(ln, r"^[a-z0-9_]+=\S+$")
                k, v = ln.split("=", 1)
                self.assertNotIn(k, kv)
                kv[k] = v
        self.assertEqual(kv["format"], "1")
        self.assertEqual(kv["version"], "16.9.7")
        self.assertEqual(kv["android"], "13")
        self.assertEqual(kv["bytes"], "2342518784")
        self.assertRegex(kv["sha256"], r"^[0-9a-f]{64}$")
        self.assertTrue(kv["url"].startswith("https://"))
        self.assertTrue(kv["kernel_source_url"].startswith("https://"))
        self.assertRegex(kv["kernel_source_ref"], r"^[0-9a-f]{40}$")
        for k in ("kernelsu_source_ref", "installer_source_ref", "manifest_ref"):
            self.assertRegex(kv[k], r"^[0-9a-f]{40}$", k)
        for k in ("kernelsu_source_url", "installer_source_url", "manifest_url"):
            self.assertTrue(kv[k].startswith("https://github.com/"), k)

    def test_lists(self):
        apps = rows(os.path.join(CONFIG, "apps.txt"), 3)
        names = [a[2] for a in apps]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn(["desktopos", "system/priv-app", "ExperienceDesktop"], apps)
        for m in ("files", "notes", "calculator", "calendar", "clock", "gallery", "converter", "updater"):
            self.assertIn(m, [a[0] for a in apps if a[1] == "system/app"])
        for m, _p, _n in apps:
            self.assertTrue(os.path.isdir(os.path.join(REPO, "apps", "experience-suite", m)) or m == "desktopos", m)
        removed = [r[0] for r in rows(os.path.join(CONFIG, "remove.txt"), 1)]
        for want in ("BlissUpdater", "AboutBliss", "com.google.android.gms", "com.android.vending",
                     "com.google.android.gsf", "com.aurora.store", "smart-dock", "com.farmerbb.taskbar",
                     "com.farmerbb.taskbar.support", "BOSWallpapers"):
            self.assertTrue(any(p.endswith("/" + want) for p in removed), want)
        self.assertFalse(any("Launcher3QuickStep" in p for p in removed))
        for p in removed:
            self.assertTrue(p.startswith("/system/") and p == os.path.normpath(p), p)

    def test_no_forbidden_words(self):
        word = "mac" + "os"
        roots = [CONFIG, SCRIPTS, HERE, os.path.join(REPO, ".github", "workflows", "experience-desktop-os.yml")]
        for root in roots:
            paths = [root] if os.path.isfile(root) else [os.path.join(d, f) for d, _s, fs in os.walk(root) for f in fs]
            for p in paths:
                if p.endswith((".png", ".zip", ".pyc")):
                    continue
                text = open(p, encoding="utf-8", errors="ignore").read().lower()
                self.assertIsNone(re.search(rf"\b{word}\b|\bmac os\b", text), p)

    def test_no_vendor_trademarks_in_menus_and_lists(self):
        texts = []
        for f in ("android.cfg", "isolinux.cfg", "grub.cfg"):
            for ln in open(os.path.join(CONFIG, "boot", f)):
                if re.search(r"add_entry|menuentry|menu label|menu title|add_os_if_exists|submenu|set live", ln):
                    texts.append((f, ln))
        for f in ("apps.txt",):
            texts += [(f, ln) for ln in open(os.path.join(CONFIG, f))]
        ov = os.path.join(CONFIG, "overlay")
        for d, _s, fs in os.walk(ov):
            for f in fs:
                texts += [(f, ln) for ln in open(os.path.join(d, f), errors="ignore")]
        for f, ln in texts:
            low = ln.lower()
            for tm in TRADEMARKS:
                self.assertNotRegex(low, rf"\b{re.escape(tm)}\b", f"{f}: {ln.strip()}")

    def test_menu_default_entry_static(self):
        a = open(os.path.join(CONFIG, "boot", "android.cfg")).read()
        self.assertEqual(re.search(r'(?m)^add_entry (.*)$', a).group(1), '"$live" quiet PC_MODE=1')
        g = open(os.path.join(CONFIG, "boot", "grub.cfg")).read()
        self.assertIn("set timeout=5", g)
        self.assertIn("source /efi/boot/android.cfg", g)

    def test_version_has_one_source(self):
        """desktop-os/VERSION is the product version; nothing else spells it out."""
        self.assertRegex(VERSION, r"^[0-9]+(\.[0-9]+){1,3}$")
        self.assertEqual(VOLID, "EXPERIENCE_DESKTOP_" + VERSION.replace(".", "_"))
        self.assertLessEqual(len(VOLID), 32)                 # ISO 9660 volume id limit
        wf = open(os.path.join(REPO, ".github", "workflows", "experience-desktop-os.yml")).read()
        self.assertIn(f'default: "experience-desktop-os-{VERSION}"', wf)
        self.assertIn("python3 scripts/desktopos/version.py", wf)
        self.assertIn('[[ "$TAG" == "experience-desktop-os-$VERSION" ]]', wf)
        self.assertIn("docs/releases/experience-desktop-os-$VERSION.md", wf)
        literal = re.compile(r"ExperienceDesktopOS-[0-9]|EXPERIENCE_DESKTOP_[0-9]|Experience Desktop OS [0-9]|"
                             r"desktop\.version=[0-9]|experience-desktop-os-[0-9]")
        sources = [os.path.join(SCRIPTS, f) for f in os.listdir(SCRIPTS) if f.endswith((".sh", ".py", ".in"))]
        sources += [os.path.join(CONFIG, f) for f in ("apps.txt", "base.lock", "third-party-sources.txt")]
        sources += [os.path.join(CONFIG, "boot", f) for f in os.listdir(os.path.join(CONFIG, "boot"))]
        for p in sources:
            for n, ln in enumerate(open(p, encoding="utf-8"), 1):
                if p.endswith("sysimg.py") and "prop_append" in ln:
                    continue                                  # an example in the module's docstring
                self.assertIsNone(literal.search(ln), f"{p}:{n}: {ln.strip()}")
        wf_lines = [ln for ln in wf.splitlines() if "default:" not in ln]
        self.assertFalse([ln for ln in wf_lines if literal.search(ln)], "the workflow spells out a version")
        for f in ("android.cfg", "isolinux.cfg"):
            self.assertIn("Experience Desktop OS @VERSION@", open(os.path.join(CONFIG, "boot", f)).read())

    def test_release_notes_of_this_version(self):
        rel = os.path.join(REPO, "docs", "releases")
        n = open(os.path.join(rel, f"experience-desktop-os-{VERSION}.md")).read()
        self.assertIn("\n> BOOT_TEST_RESULT\n", n)
        self.assertLess(n.index("CI boot test result for this build"), n.index("> BOOT_TEST_RESULT"))
        for asset in (f"{NAME}.iso", f"{NAME}.manifest.json", f"ExperienceDesktopOS-{VERSION}-sources.tar.xz",
                      f"ExperienceDesktopOS-{VERSION}-NOTICE.txt", "SHA256SUMS"):
            self.assertIn(asset, n)
        self.assertIn("Experience Updater", n)
        self.assertIn("It has not been tested on any real PC.", n)
        self.assertIn("Back up your data first", n)
        self.assertIn("Do not re-format", n)
        # the 1.0 notes stay as they were (history)
        old = open(os.path.join(rel, "experience-desktop-os-1.0.md")).read()
        self.assertIn("ExperienceDesktopOS-1.0-x86_64.iso", old)

    def test_workflow_rules(self):
        wf = os.path.join(REPO, ".github", "workflows", "experience-desktop-os.yml")
        if not os.path.exists(wf):
            self.skipTest("workflow not present")
        t = open(wf).read()
        self.assertIn("workflow_dispatch", t)
        self.assertIn("publish-assets-addonly.sh", t)
        self.assertNotRegex(t, r"ro\.build\.[a-z.]*fingerprint\s*=")
        for job in ("build-apps", "build-iso", "boot-test", "publish"):
            self.assertRegex(t, rf"(?m)^  {job}:$")


if __name__ == "__main__":
    unittest.main()
