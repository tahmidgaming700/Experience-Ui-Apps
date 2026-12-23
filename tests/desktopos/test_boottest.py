"""Experience Desktop OS boot test driver: parsing and grading (no QEMU needed).

  python3 -m unittest discover -s tests/desktopos -p 'test_boottest.py' -v
"""
import importlib.util
import os
import struct
import tempfile
import types
import unittest
import zlib

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
spec = importlib.util.spec_from_file_location("boottest", os.path.join(REPO, "scripts", "desktopos", "boottest.py"))
bt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bt)


def fake_run(tmp):
    a = types.SimpleNamespace(deadline=10, out=tmp, accel="tcg", cmdline="x", shot_every=0, max_shots=0)
    return bt.Run(a)


class Driver(unittest.TestCase):
    def test_ppm_to_png(self):
        with tempfile.TemporaryDirectory() as t:
            ppm, png = os.path.join(t, "a.ppm"), os.path.join(t, "a.png")
            open(ppm, "wb").write(b"P6\n2 2\n255\n" + bytes([255, 0, 0, 0, 255, 0, 0, 0, 255, 9, 9, 9]))
            bt.ppm_to_png(ppm, png)
            data = open(png, "rb").read()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            w, h = struct.unpack(">II", data[16:24])
            self.assertEqual((w, h), (2, 2))
            idat = data[data.index(b"IDAT") + 4:data.index(b"IEND") - 8]
            self.assertEqual(zlib.decompress(idat), b"\0" + bytes([255, 0, 0, 0, 255, 0]) + b"\0" + bytes([0, 0, 255, 9, 9, 9]))
            st = bt.png_stats(ppm)
            self.assertEqual(st["lit_ratio"], 0.75)

    def test_serial_milestones(self):
        with tempfile.TemporaryDirectory() as t:
            r = fake_run(t)
            r.buf = b"[    0.000000] Linux version 6.1.112-gloria-xanmod1 (jack@orion)\r\n"
            r.scan(b"")
            self.assertTrue(r.res["milestones"]["kernel_booted"])
            self.assertFalse(r.res["milestones"]["initrd_found_system"])
            r.buf += b"Detecting Android-x86...\r\n Found at /dev/sr0\r\n EXPERIENCE\r\n"
            r.scan(b"")
            self.assertTrue(r.res["milestones"]["initrd_found_system"])
            self.assertEqual(r.res["system_found_at"], "/dev/sr0")
            r.buf += b"\tAndroid-x86 console shell. Use only in emergencies.\r\n"
            r.scan(b"")
            self.assertTrue(r.res["initrd_failed"])
            r.finish()
            self.assertFalse(r.res["passed"])
            self.assertTrue(os.path.exists(os.path.join(t, "boot-test.json")))

    def test_pass_needs_boot_completed_and_shell(self):
        with tempfile.TemporaryDirectory() as t:
            r = fake_run(t)
            for k in ("kernel_booted", "initrd_found_system", "android_init", "shell_resumed"):
                r.res["milestones"][k] = True
            r.finish()
            self.assertFalse(r.res["passed"])
            r.res["milestones"]["boot_completed"] = True
            r.finish()
            self.assertFalse(r.res["passed"])          # an ANR dialog or chooser in front is not a pass
            r.res["milestones"]["shell_focused"] = True
            r.finish()
            self.assertFalse(r.res["passed"])          # network adb must ask for authorization too
            r.res["checks"]["adb_auth_required"] = True
            r.finish()
            self.assertFalse(r.res["passed"])          # Experience Updater must be a system app too
            r.res["checks"]["updater_system_app"] = True
            r.finish()
            self.assertTrue(r.res["passed"])
            self.assertIn("adb_auth_required=yes", r.res["summary"])
            self.assertIn("updater_system_app=yes", r.res["summary"])

    def test_updater_must_be_installed_and_a_system_app(self):
        ok = "package:com.experience.updater\n"
        self.assertTrue(bt.updater_is_system_app(ok, ok))
        self.assertTrue(bt.updater_is_system_app("package:com.experience.updater\r\n", " package:com.experience.updater "))
        self.assertFalse(bt.updater_is_system_app(ok, ""))                 # installed, but not a system app
        self.assertFalse(bt.updater_is_system_app("", ok))
        self.assertFalse(bt.updater_is_system_app(None, None))              # the shell did not answer
        # a prefix match is not the package
        self.assertFalse(bt.updater_is_system_app("package:com.experience.updater2\n", "package:com.experience.updater2\n"))

    def test_adb_probe(self):
        import socket
        import struct as st
        import threading
        for reply, want in ((b"AUTH", "AUTH"), (b"CNXN", "CNXN"), (None, "closed")):
            srv = socket.socket()
            srv.bind(("127.0.0.1", 0))
            srv.listen(1)
            got = {}

            def serve():
                c, _ = srv.accept()
                with c:
                    got["hdr"] = c.recv(24)
                    if reply:
                        c.sendall(bt.adb_message(reply, 1, 0, b"x"))
            th = threading.Thread(target=serve)
            th.start()
            r = bt.adb_probe(srv.getsockname()[1], timeout=5)
            th.join()
            srv.close()
            self.assertEqual(r["result"], want)
            cmd, a0, a1, n, _crc, magic = st.unpack("<6I", got["hdr"])
            self.assertEqual(st.pack("<I", cmd), b"CNXN")
            self.assertEqual(magic, cmd ^ 0xffffffff)
            self.assertEqual(n, len(b"host::\0"))

    def test_screens_reserved_for_milestones(self):
        with tempfile.TemporaryDirectory() as t:
            a = types.SimpleNamespace(deadline=10, out=t, accel="tcg", cmdline="x", shot_every=0,
                                      max_shots=bt.RESERVED_SHOTS + 2)
            r = bt.Run(a)

            class Q:
                def cmd(self, name, filename=None, **kw):
                    open(filename, "wb").write(b"P6\n1 1\n255\n" + bytes([200, 10, 10]))
                    return {"return": {}}
            r.qmp = Q()
            for _ in range(10):
                r.screen("periodic")
            self.assertEqual(r.shots, 2)               # periodic screens stop early...
            r.screen("boot_completed")
            r.screen("final")
            self.assertEqual([s["tag"] for s in r.res["screens"]][-2:], ["boot_completed", "final"])

    def test_menu_results_merged(self):
        with tempfile.TemporaryDirectory() as t:
            import json
            json.dump({"name": "uefi", "file": "screens/menu-uefi.png"}, open(os.path.join(t, "menu-uefi.json"), "w"))
            r = fake_run(t)
            r.finish()
            self.assertEqual(r.res["menus"]["uefi"]["file"], "screens/menu-uefi.png")
            self.assertNotIn("bios", r.res["menus"])


class ResumedActivity(unittest.TestCase):
    PAT = r"(?:ResumedActivity|topResumedActivity)[^\n]*?\{[^}]*?\s([\w.]+)/([\w.$]+)"

    def parse(self, text):
        import re
        m = re.search(self.PAT, text)
        return f"{m.group(1)}/{m.group(2)}" if m else ""

    def test_pattern_matches_driver(self):
        src = open(os.path.join(REPO, "scripts", "desktopos", "boottest.py")).read()
        self.assertIn(self.PAT.replace("\\", "\\"), src)

    def test_android13_dumpsys(self):
        a13 = ("  ResumedActivity: ActivityRecord{2f1c9a0 u0 com.experience.desktopos/.DesktopActivity t14}\n"
               "  topResumedActivity=ActivityRecord{2f1c9a0 u0 com.experience.desktopos/.DesktopActivity t14}\n")
        self.assertEqual(self.parse(a13), "com.experience.desktopos/.DesktopActivity")
        chooser = "    topResumedActivity=ActivityRecord{7d u0 android/com.android.internal.app.ResolverActivity t3}\n"
        self.assertEqual(self.parse(chooser), "android/com.android.internal.app.ResolverActivity")
        self.assertEqual(self.parse("nothing resumed\n"), "")


if __name__ == "__main__":
    unittest.main()
