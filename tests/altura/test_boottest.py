"""Altura OS boot test driver (scripts/altura/boottest.py): marker parsing, QEMU command line,
pass/fail rules, report. No QEMU needed.

    python3 -m unittest discover -s tests/altura -p 'test_boottest*.py'
"""
import importlib.util
import json
import os
import shutil
import tempfile
import types
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
spec = importlib.util.spec_from_file_location("boottest", os.path.join(REPO, "scripts/altura/boottest.py"))
bt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bt)

CMDLINE = ("BOOT_IMAGE=/live/vmlinuz boot=live quiet splash loglevel=3 altura.boottest=1 "
           "console=ttyS0,115200 console=tty0 plymouth.ignore-serial-consoles")
GOOD_UEFI = {
    "grub": "efi", "kernel": "6.18.70-altura", "cmdline": CMDLINE, "os_release": "Altura OS 1.0 (ID=altura)",
    "brand_vendor": "Example Maker", "brand_product": "Example Laptop 14", "brand_logo": "bgrt",
    "plymouth_theme": "altura-glass", "plymouth_running": "yes", "plymouth_unit": "active/success",
    "systemd_ready": "running", "failed_units": "none", "shell_ready": "1.0", "shell_alive": "yes",
    "binderfs": "ok", "flatpak": "flathub", "waydroid_installed": "1.6.3", "wine": "ok",
    "wine32": "ok", "shell_alive_end": "yes", "done": "1",
}


def args(tmp, kvm=True):
    return types.SimpleNamespace(
        out=tmp, iso="/x/AlturaOS-1.0-x86_64.iso", kvm=kvm, tcg_scale=4.0, smp=4, memory=4096,
        vendor="Example Maker", product="Example Laptop 14", version="1.0", qemu="qemu-system-x86_64",
        ovmf_code="/usr/share/OVMF/OVMF_CODE_4M.fd", ovmf_vars=None, allow_failed_unit=[])


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def run_obj(self, name="uefi", full=True, kvm=True):
        a = args(self.tmp, kvm)
        fw = "uefi" if name == "uefi" else "bios"
        r = bt.Run(a, name, fw, "usb" if fw == "uefi" else "cdrom", full)
        self.addCleanup(shutil.rmtree, r.tmp, True)
        r.t0 = 0
        r.elapsed = lambda: 100.0
        return r


class Markers(Base):
    def test_poll_serial_noise(self):
        r = self.run_obj()
        with open(r.serial_path, "w") as f:
            f.write("\x1b[2J\x1b[01;01HBdsDxe: loading\r\n[H[J[1;1HALTURA-BT grub efi\r\n"
                    "[   26.4] systemd[1]: noise\r\n\r\nALTURA-BT kernel 6.18.70-altura\r\n"
                    "ALTURA-BT os_release Altura OS 1.0 (ID=altura)\r\nALTURA-BT kernel later\r\n"
                    "ALTURA-BT done\r\n")
        r.poll_serial()
        self.assertEqual(r.markers["grub"], "efi")
        self.assertEqual(r.markers["kernel"], "6.18.70-altura")  # first value wins
        self.assertEqual(r.markers["os_release"], "Altura OS 1.0 (ID=altura)")
        self.assertEqual(r.markers["done"], "")
        self.assertEqual(r.marker_time["kernel"], 100.0)

    def test_regex(self):
        m = bt.MARK_RE.match("ALTURA-BT brand_product Example Laptop 14")
        self.assertEqual(m.groups(), ("brand_product", "Example Laptop 14"))


class QemuCommand(Base):
    def test_uefi_usb(self):
        r = self.run_obj()
        vars_src = os.path.join(self.tmp, "vars.fd")
        with open(vars_src, "wb") as f:
            f.write(b"\0" * 16)
        r.a.ovmf_vars = vars_src
        cmd = " ".join(r.qemu_cmd())
        self.assertIn("accel=kvm", cmd)
        self.assertIn("-smbios type=1,manufacturer=Example Maker,product=Example Laptop 14", cmd)
        self.assertIn("-smbios type=11,value=altura.boottest=1", cmd)
        self.assertIn("if=pflash", cmd)
        self.assertIn("usb-storage", cmd)
        self.assertIn("restrict=on", cmd)
        self.assertNotIn("-kernel", cmd)  # GRUB is not bypassed

    def test_bios_cdrom_tcg(self):
        r = self.run_obj("bios", full=False, kvm=False)
        cmd = " ".join(r.qemu_cmd())
        self.assertIn("accel=tcg", cmd)
        self.assertIn("media=cdrom", cmd)
        self.assertNotIn("pflash", cmd)
        self.assertIn("-cpu max,avx=off", cmd)
        self.assertIn("smap=off", cmd)


class Verdict(Base):
    def verdict(self, markers, name="uefi", full=True, kvm=True, times=None, splash=3,
                desktop=(80.0, 137, 0.0), allow=()):
        r = self.run_obj(name, full, kvm)
        r.a.allow_failed_unit = list(allow)
        r.markers = dict(markers)
        r.marker_time = times or {k: 50.0 for k in markers}
        r.splash_kept = splash
        r.desktop_stats = desktop
        return r.verdict()

    def failed(self, v):
        return sorted(c["key"] for c in v["checks"] if c["required"] and not c["ok"])

    def test_uefi_pass(self):
        v = self.verdict(GOOD_UEFI)
        self.assertEqual(v["result"], "pass", [c for c in v["checks"] if not c["ok"]])

    def test_wine32_not_required(self):
        m = dict(GOOD_UEFI, wine32="fail x")
        self.assertEqual(self.verdict(m)["result"], "pass")

    def test_degraded_fails_unless_every_failed_unit_is_allowed(self):
        m = dict(GOOD_UEFI, systemd_ready="degraded", failed_units="foo.service,bar.service")
        v = self.verdict(m)
        self.assertEqual(self.failed(v), ["systemd_ready"])
        self.assertTrue(any("degraded" in n for n in v["notes"]))
        self.assertEqual(self.verdict(m, allow=["foo.service"])["result"], "fail")
        self.assertEqual(self.verdict(m, allow=["foo.service", "bar.service"])["result"], "pass")
        self.assertEqual(self.verdict(dict(GOOD_UEFI, systemd_ready="timeout"))["result"], "fail")

    def test_evidence_required(self):
        for key, bad in (("plymouth_running", "no"), ("plymouth_unit", "failed/exit-code"),
                         ("shell_alive", "no"), ("shell_alive_end", "no"),
                         ("cmdline", "BOOT_IMAGE=/live/vmlinuz boot=live altura.boottest=1")):
            m = dict(GOOD_UEFI, **{key: bad})
            self.assertEqual(self.failed(self.verdict(m)), [key], key)
        for key in ("plymouth_running", "cmdline", "shell_alive"):
            m = dict(GOOD_UEFI)
            del m[key]
            self.assertEqual(self.failed(self.verdict(m)), [key], key)

    def test_splash_frames_required_under_uefi(self):
        self.assertEqual(self.failed(self.verdict(GOOD_UEFI, splash=0)), ["splash_frames"])
        self.assertEqual(self.failed(self.verdict(GOOD_UEFI, splash=None)), ["splash_frames"])

    def test_desktop_screenshot_not_blank(self):
        self.assertEqual(self.failed(self.verdict(GOOD_UEFI, desktop=(0.0, 1, 1.0))), ["desktop_screenshot"])
        self.assertEqual(self.failed(self.verdict(GOOD_UEFI, desktop=None)), ["desktop_screenshot"])
        self.assertEqual(self.verdict(GOOD_UEFI, desktop=(60.0, 40, 0.1))["result"], "pass")

    def test_uefi_note_names_the_vm_firmware_logo(self):
        self.assertTrue(any("OVMF" in n for n in self.verdict(GOOD_UEFI)["notes"]))

    def test_uefi_failures(self):
        for key, bad in (("brand_logo", "fallback"), ("brand_vendor", "QEMU"), ("wine", "fail"),
                         ("shell_ready", "timeout"), ("kernel", "6.12.0-amd64"), ("binderfs", "mount-failed"),
                         ("plymouth_theme", "spinner")):
            m = dict(GOOD_UEFI, **{key: bad})
            self.assertEqual(self.verdict(m)["result"], "fail", key)
        m = dict(GOOD_UEFI)
        del m["done"]
        self.assertEqual(self.verdict(m)["result"], "fail")

    def test_bios_short(self):
        m = {k: GOOD_UEFI[k] for k in ("grub", "kernel", "cmdline", "os_release", "plymouth_theme",
                                         "plymouth_running", "plymouth_unit", "systemd_ready",
                                         "shell_ready", "shell_alive")}
        m["grub"] = "pc"
        m["brand_logo"] = "name"
        m["brand_vendor"] = "Example Maker"
        v = self.verdict(m, "bios", full=False)
        self.assertEqual(v["result"], "pass", [c for c in v["checks"] if not c["ok"]])
        # splash frames are reported, not required, for BIOS
        self.assertEqual(self.verdict(m, "bios", full=False, splash=0)["result"], "pass")
        for bad in ("bgrt", "mark", "fallback"):
            m["brand_logo"] = bad
            self.assertEqual(self.verdict(m, "bios", full=False)["result"], "fail", bad)
        m["brand_logo"] = "name"
        m["brand_vendor"] = "QEMU"
        self.assertEqual(self.verdict(m, "bios", full=False)["result"], "fail")

    def test_logo_source_and_firmware_markers(self):
        # Altura OS 1.1 also reports brand_logo_source and brand_firmware; checked when present
        m = dict(GOOD_UEFI, brand_logo_source="bgrt", brand_firmware="uefi")
        self.assertEqual(self.verdict(m)["result"], "pass")
        self.assertEqual(self.failed(self.verdict(dict(m, brand_firmware="bios"))), ["brand_firmware"])
        self.assertEqual(self.failed(self.verdict(dict(m, brand_logo_source="mark"))), ["brand_logo_source"])
        b = {k: GOOD_UEFI[k] for k in ("grub", "kernel", "cmdline", "os_release", "plymouth_theme",
                                         "plymouth_running", "plymouth_unit", "systemd_ready",
                                         "shell_ready", "shell_alive", "brand_vendor")}
        b.update(grub="pc", brand_logo="name", brand_logo_source="name", brand_firmware="bios")
        self.assertEqual(self.verdict(b, "bios", full=False)["result"], "pass")
        self.assertEqual(self.failed(self.verdict(dict(b, brand_firmware="uefi"), "bios", full=False)),
                         ["brand_firmware"])

    def test_deadlines(self):
        times = {k: 50.0 for k in GOOD_UEFI}
        times["shell_ready"] = bt.DEADLINES["shell_ready"] + 1
        self.assertEqual(self.verdict(GOOD_UEFI, times=times)["result"], "fail")
        # under TCG the deadlines are scaled
        self.assertEqual(self.verdict(GOOD_UEFI, kvm=False, times=times)["result"], "pass")


class Report(Base):
    def test_report_files(self):
        r = self.run_obj()
        r.markers = dict(GOOD_UEFI)
        r.marker_time = {k: 10.0 for k in GOOD_UEFI}
        r.shots = [{"file": "uefi-desktop.png", "label": "desktop", "t": 99.0}]
        r.splash_kept = 2
        r.desktop_stats = (80.0, 137, 0.0)
        v = r.verdict()
        report = {"version": "1.0", "iso": "AlturaOS-1.0-x86_64.iso", "iso_sha256": "0" * 64,
                  "result": v["result"], "sentence": "Boot test passed in QEMU (KVM).", "runs": [v],
                  "tested_on_real_hardware": False}
        bt.write_report(self.tmp, report)
        with open(os.path.join(self.tmp, "boot-test.json")) as f:
            j = json.load(f)
        self.assertEqual(j["result"], "pass")
        self.assertFalse(j["tested_on_real_hardware"])
        with open(os.path.join(self.tmp, "boot-test.md")) as f:
            md = f.read()
        self.assertIn("not on real PCs", md)
        self.assertIn("| brand_logo | bgrt | bgrt |", md)
        self.assertIn("uefi-desktop.png", md)


class SplashPick(Base):
    def test_black_frames_skipped(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed")
        r = self.run_obj()
        frames = []
        for i in range(10):
            p = os.path.join(self.tmp, f"uefi-boot-{i:04d}.png")
            colour = (0, 0, 0) if i in (0, 1) else (40 + i * 10, 30, 90)
            im = Image.new("RGB", (64, 36), colour)
            if i not in (0, 1):
                im.putpixel((5, 5), (255, 255, 255))
            im.save(p)
            frames.append((float(i), p))
        r.marker_time["shell_ready"] = 8.0
        bt.GRUB_TIMEOUT, saved = -2, bt.GRUB_TIMEOUT
        self.addCleanup(setattr, bt, "GRUB_TIMEOUT", saved)
        r.pick_splash(frames)
        kept = [s["file"] for s in r.shots]
        self.assertEqual(len(kept), 6)
        self.assertEqual(r.splash_kept, 6)
        self.assertTrue(all(k.startswith("uefi-splash-") for k in kept))
        self.assertFalse([f for f in os.listdir(self.tmp) if f.startswith("uefi-boot-")])

    def test_grub_frames_skipped(self):
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            self.skipTest("Pillow not installed")
        r = self.run_obj()
        # GRUB menu: blue wallpaper with a menu box; GRUB loading: same wallpaper, black box;
        # boot splash: dark background with a light card
        grub = Image.new("RGB", (640, 360), (40, 60, 160))
        ImageDraw.Draw(grub).rectangle((200, 100, 440, 260), fill=(30, 30, 60))
        grub.save(os.path.join(self.tmp, "uefi-grub-menu.png"))
        loading = grub.copy()
        ImageDraw.Draw(loading).rectangle((200, 100, 440, 260), fill=(0, 0, 0))
        splash = Image.new("RGB", (640, 360), (30, 22, 26))
        ImageDraw.Draw(splash).rectangle((240, 130, 400, 230), fill=(235, 235, 240))
        frames = []
        for i, im in enumerate((loading, loading, splash, splash)):
            p = os.path.join(self.tmp, f"uefi-boot-{i:04d}.png")
            im.save(p)
            frames.append((20.0 + i, p))
        r.marker_time["grub"] = 0.0
        r.pick_splash(frames)
        self.assertEqual(r.splash_kept, 2)
        self.assertEqual([s["t"] for s in r.shots], [22.0, 23.0])

    def test_neutral_default_maker(self):
        with open(os.path.join(REPO, "scripts/altura/boottest.py")) as f:
            ap_src = f.read()
        self.assertIn('default="Example Maker"', ap_src)
        self.assertIn('default="Example Laptop 14"', ap_src)



class Consistency(unittest.TestCase):
    def test_grub_timeout_matches_grub_cfg(self):
        spec2 = importlib.util.spec_from_file_location("make_grub_cfg", os.path.join(REPO, "scripts/altura/make_grub_cfg.py"))
        cfg = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(cfg)
        block = cfg.make("1.0").partition("# Boot test hook")[2]
        self.assertIn(f"set timeout={bt.GRUB_TIMEOUT}\n", block)


if __name__ == "__main__":
    unittest.main()
