"""Altura OS installer window ("Install Altura OS"): pure logic of altura_installer.ui (no GTK needed),
the launcher and the desktop entry. A GTK smoke test runs only where PyGObject with GTK 4 and
libadwaita can be imported (it never needs a display).

    python3 -m unittest discover -s tests/altura -p 'test_installer_ui.py'
"""
import datetime
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
INST = os.path.join(REPO, "altura", "installer")
SRC = os.path.join(INST, "src")
sys.path.insert(0, SRC)

from altura_installer import plan as planmod  # noqa: E402
from altura_installer.ui import fake, lists, logic, sysinfo  # noqa: E402

GB = 1000 ** 3
MiB = 1024 ** 2
GiB = 1024 ** 3


def probe():
    return fake.fake_probe()


def disk(path):
    return logic.find_disk(probe(), path)


def good_state(**kw):
    s = {"mode": "erase", "disk": "/dev/sda", "partition": None, "free_region_start_bytes": None,
         "locale": "bn_BD.UTF-8", "layout": "bd", "variant": "probhat", "timezone": "Asia/Dhaka",
         "full_name": "Example User", "username": "example", "password": "secret pass",
         "autologin": False, "hostname": "example-pc", "swap": "file"}
    s.update(kw)
    return s


class Sizes(unittest.TestCase):
    def test_human_size(self):
        self.assertEqual(logic.human_size(512110190592), "512 GB")
        self.assertEqual(logic.human_size(1000204886016), "1 TB")
        self.assertEqual(logic.human_size(16 * MiB), "16.8 MB")
        self.assertEqual(logic.human_size(999), "999 bytes")
        self.assertEqual(logic.human_size(None), "?")
        self.assertEqual(logic.human_size(-5), "0 bytes")

    def test_gib(self):
        self.assertEqual(logic.gib_text(logic.MIN_DISK_BYTES), "29 GiB")
        self.assertEqual(logic.MIN_DISK_BYTES, 31138512896)
        self.assertEqual(logic.gib_text(int(3.5 * GiB)), "3.5 GiB")


class Disks(unittest.TestCase):
    def test_live_medium_never_listed(self):
        paths = [d["path"] for d in logic.usable_disks(probe())]
        self.assertEqual(paths, ["/dev/sda", "/dev/sdb"])
        p = probe()
        p["disks"][2]["is_live_medium"] = False  # live_device alone is enough too
        self.assertNotIn("/dev/sdc", [d["path"] for d in logic.usable_disks(p)])
        self.assertEqual(logic.usable_disks({}), [])
        self.assertEqual(logic.usable_disks({"disks": [None, {"model": "no path"}]}), [])

    def test_segments_cover_bar_in_order(self):
        segs = logic.disk_segments(disk("/dev/sda"))
        self.assertEqual([s["kind"] for s in segs], ["partition"] * 5 + ["free"])
        self.assertAlmostEqual(sum(s["width"] for s in segs), 1.0, places=9)
        x = 0.0
        for s in segs:
            self.assertAlmostEqual(s["x"], x, places=9)
            self.assertGreaterEqual(s["width"], 0.03 - 1e-9)  # tiny ESP / MSR stay visible
            x += s["width"]
        win = next(s for s in segs if s["path"] == "/dev/sda3")
        free = segs[-1]
        self.assertGreater(win["width"], free["width"])  # 300 GB vs 151 GB stays proportional
        self.assertAlmostEqual(win["width"] / free["width"], 300 / 151, delta=0.05)
        self.assertIn("Windows Boot Manager", win["label"])

    def test_segments_blank_and_gaps(self):
        segs = logic.disk_segments(disk("/dev/sdb"))
        self.assertEqual(len(segs), 1)
        self.assertEqual(segs[0]["kind"], "free")
        self.assertAlmostEqual(segs[0]["width"], 1.0)
        d = {"size_bytes": 100 * GB, "partitions": [], "free_regions": [{"start_bytes": 0, "size_bytes": MiB}]}
        segs = logic.disk_segments(d)  # an alignment gap is not shown; the bar is never empty
        self.assertEqual(len(segs), 1)
        d = {"size_bytes": 10, "partitions": [{"path": "/dev/x1", "start_bytes": "bad", "size_bytes": 5},
                                              {"path": "/dev/x2", "start_bytes": 0, "size_bytes": 0}]}
        self.assertEqual(len(logic.disk_segments(d)), 1)

    def test_many_tiny_segments(self):
        parts = [{"path": f"/dev/v{i}", "start_bytes": i * MiB, "size_bytes": MiB} for i in range(60)]
        segs = logic.disk_segments({"size_bytes": 60 * MiB, "partitions": parts})
        self.assertAlmostEqual(sum(s["width"] for s in segs), 1.0, places=9)
        self.assertTrue(all(s["width"] > 0 for s in segs))

    def test_segment_roles(self):
        d = disk("/dev/sda")
        segs = logic.disk_segments(d)
        self.assertEqual(logic.segment_roles(d, segs, None),
                         ["esp", "other0", "os", "other1", "other2", "free"])
        self.assertEqual(logic.segment_roles(d, segs, "erase"), ["erase"] * 5 + ["free"])
        self.assertEqual(logic.segment_roles(d, segs, "free_space")[-1], "new")
        roles = logic.segment_roles(d, segs, "partition", "/dev/sda5")
        self.assertEqual(roles[4], "erase")
        self.assertEqual(roles.count("erase"), 1)
        b = disk("/dev/sdb")
        self.assertEqual(logic.segment_roles(b, logic.disk_segments(b), "erase"), ["new"])
        self.assertTrue(logic.legend_text(segs[2], "erase").endswith("will be erased"))
        self.assertTrue(logic.legend_text(segs[-1], "new").endswith("for Altura OS"))

    def test_options_windows_disk(self):
        o = logic.disk_options(disk("/dev/sda"))
        self.assertTrue(o["erase"]["available"])
        self.assertTrue(o["free_space"]["available"])
        self.assertEqual(o["free_space"]["region"]["size_bytes"], 151 * GB)
        cands = [p["path"] for p in o["partition"]["candidates"]]
        self.assertEqual(cands, ["/dev/sda3", "/dev/sda5"])  # never the ESP, nothing below 29 GiB

    def test_extended_and_mounted_partitions_are_not_candidates(self):
        """Review finding: an msdos extended partition was offered, and even preselected."""
        G = 1000 ** 3
        d = {"path": "/dev/sdx", "size_bytes": 500 * G, "partition_table": "msdos", "removable": False,
             "is_live_medium": False, "free_regions": [],
             "partitions": [
                 {"path": "/dev/sdx1", "number": 1, "start_bytes": MiB, "size_bytes": 200 * G,
                  "fstype": "ntfs", "label": "", "is_esp": False, "os": "Windows 10", "parttype": "0x7"},
                 {"path": "/dev/sdx2", "number": 2, "start_bytes": 200 * G + MiB, "size_bytes": 299 * G,
                  "fstype": None, "label": "", "is_esp": False, "os": None, "parttype": "0x5"},
                 {"path": "/dev/sdx5", "number": 5, "start_bytes": 200 * G + 3 * MiB, "size_bytes": 100 * G,
                  "fstype": "ext4", "label": "", "is_esp": False, "os": None, "parttype": "0x83"},
                 {"path": "/dev/sdx6", "number": 6, "start_bytes": 300 * G + 4 * MiB, "size_bytes": 100 * G,
                  "fstype": "ext4", "label": "", "is_esp": False, "os": None, "parttype": "0x83",
                  "mountpoints": ["/media/data"]},
             ]}
        cands = logic.disk_options(d)["partition"]["candidates"]
        self.assertEqual([c["path"] for c in cands], ["/dev/sdx1", "/dev/sdx5"])
        self.assertEqual(logic.default_partition(cands), "/dev/sdx5")
        d["partitions"][1]["parttype"] = "5"   # sfdisk spelling
        self.assertNotIn("/dev/sdx2", [c["path"] for c in logic.disk_options(d)["partition"]["candidates"]])

    def test_default_partition_never_an_os(self):
        cands = logic.disk_options(disk("/dev/sda"))["partition"]["candidates"]
        self.assertEqual(logic.default_partition(cands), "/dev/sda5")
        self.assertIsNone(logic.default_partition([c for c in cands if c.get("os")]))
        self.assertIsNone(logic.default_partition([]))

    def test_free_space_explains_shrinking_windows(self):
        d = disk("/dev/sda")
        d["free_regions"] = [{"start_bytes": 0, "size_bytes": 10 * GB}]
        o = logic.disk_options(d)
        self.assertFalse(o["free_space"]["available"])
        self.assertIn("Shrink Volume", o["free_space"]["reason"])
        self.assertIn("Disk Management", o["free_space"]["reason"])
        self.assertIn("10 GB", o["free_space"]["reason"])
        d["free_regions"] = []
        self.assertIn("no free space", logic.disk_options(d)["free_space"]["reason"])

    def test_blank_disk_offers_erase_only(self):
        o = logic.disk_options(disk("/dev/sdb"))
        self.assertTrue(o["erase"]["available"])
        self.assertFalse(o["free_space"]["available"])
        self.assertIn("empty", o["free_space"]["reason"])
        self.assertFalse(o["partition"]["available"])

    def test_largest_region_is_picked(self):
        d = {"size_bytes": 500 * GB, "partitions": [], "partition_table": "gpt",
             "free_regions": [{"start_bytes": 1, "size_bytes": 40 * GB}, {"start_bytes": 9, "size_bytes": 80 * GB},
                              {"start_bytes": 5, "size_bytes": 30 * GB}]}
        self.assertEqual(logic.disk_options(d)["free_space"]["region"]["start_bytes"], 9)

    def test_small_disk(self):
        d = {"path": "/dev/mmcblk0", "size_bytes": 16 * GB, "partitions": [], "free_regions": []}
        o = logic.disk_options(d)
        self.assertFalse(any(v["available"] for v in o.values()))
        self.assertIn("29 GiB", o["erase"]["reason"])

    def test_erase_warning_names_everything(self):
        text = logic.erase_warning(disk("/dev/sda"))
        for p in ("/dev/sda1", "/dev/sda2", "/dev/sda3", "/dev/sda4", "/dev/sda5"):
            self.assertIn(p, text)
        self.assertIn("Windows Boot Manager", text)
        self.assertIn("will no longer start", text)
        self.assertIn("EFI system partition", text)
        self.assertIn("empty", logic.erase_warning(disk("/dev/sdb")))

    def test_partition_titles(self):
        self.assertEqual(logic.partition_title({"path": "/dev/a1", "is_esp": True, "label": "SYSTEM"}),
                         "EFI system partition (/dev/a1)")
        self.assertEqual(logic.partition_title({"path": "/dev/a2"}), "Unformatted partition (/dev/a2)")
        self.assertEqual(logic.partition_title({"path": "/dev/a3", "fstype": "ntfs"}), "NTFS partition (/dev/a3)")
        self.assertEqual(logic.partition_detail({"fstype": "vfat", "size_bytes": 100 * MiB}), "FAT32, 105 MB")


class PlanAndSummary(unittest.TestCase):
    def test_build_plan_is_valid_contract(self):
        p = logic.build_plan(good_state())
        self.assertEqual(planmod.validate_plan(p), [])
        d = p.to_dict()
        self.assertEqual(d["version"], 1)
        self.assertEqual(d["keyboard"], {"layout": "bd", "variant": "probhat"})
        self.assertNotIn("partition", d)
        self.assertNotIn("free_region_start_bytes", d)
        d = logic.build_plan(good_state(mode="partition", partition="/dev/sda5")).to_dict()
        self.assertEqual(d["partition"], "/dev/sda5")
        start = disk("/dev/sda")["free_regions"][0]["start_bytes"]
        d = logic.build_plan(good_state(mode="free_space", free_region_start_bytes=start, partition="/dev/sda5")).to_dict()
        self.assertEqual(d["free_region_start_bytes"], start)
        self.assertNotIn("partition", d)

    def test_plan_file_is_private(self):
        path = planmod.write_plan_file(logic.build_plan(good_state()))
        try:
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        finally:
            os.unlink(path)

    def summary(self, **kw):
        plan = logic.build_plan(good_state(**kw)).to_dict()
        return logic.summarize(plan, probe(), locale_name="Bangla", layout_name="Bangla",
                               variant_name="Bangla (Probhat)")

    def test_summary_erase_names_all_partitions(self):
        s = self.summary(mode="erase")
        act = s["action"]
        self.assertTrue(act["destructive"])
        self.assertTrue(act["confirm"])
        for p in ("/dev/sda1", "/dev/sda2", "/dev/sda3", "/dev/sda4", "/dev/sda5"):
            self.assertIn(p, act["text"])
        self.assertEqual(act["erases"], ["/dev/sda1", "/dev/sda2", "/dev/sda3", "/dev/sda4", "/dev/sda5"])
        self.assertIn("Windows Boot Manager", act["text"])
        self.assertIn("whole disk", act["text"])
        rows = dict(s["rows"])
        self.assertEqual(rows["Time zone"], "Asia/Dhaka")
        self.assertEqual(rows["Keyboard"], "Bangla \u2014 Bangla (Probhat)")
        self.assertEqual(rows["Computer name"], "example-pc")
        self.assertIn("example", rows["Your account"])
        self.assertIn("5 seconds", rows["Boot menu"])
        self.assertNotIn("secret pass", json.dumps(s))  # the password is never shown

    def test_summary_erase_blank_disk(self):
        act = self.summary(mode="erase", disk="/dev/sdb")["action"]
        self.assertTrue(act["destructive"])
        self.assertEqual(act["erases"], [])
        self.assertIn("no partitions", act["text"])

    def test_summary_partition_names_only_that_partition(self):
        act = self.summary(mode="partition", partition="/dev/sda5")["action"]
        self.assertTrue(act["confirm"])
        self.assertEqual(act["erases"], ["/dev/sda5"])
        self.assertIn("/dev/sda5", act["text"])
        self.assertIn("Data", act["text"])
        self.assertNotIn("/dev/sda3", act["text"])

    def test_summary_free_space_erases_nothing(self):
        start = disk("/dev/sda")["free_regions"][0]["start_bytes"]
        s = self.summary(mode="free_space", free_region_start_bytes=start)
        act = s["action"]
        self.assertFalse(act["destructive"])
        self.assertFalse(act["confirm"])
        self.assertEqual(act["erases"], [])
        self.assertIn("151 GB", act["text"])
        self.assertIn("Nothing is erased", act["text"])
        self.assertIn("alongside", dict(s["rows"])["Install type"])

    def test_summary_autologin_words(self):
        rows = dict(self.summary(autologin=True)["rows"])
        self.assertIn("Automatically", rows["Log in"])


class Progress(unittest.TestCase):
    def test_normal_run(self):
        p = logic.ProgressParser()
        evs = p.feed('{"step":"partition","fraction":0.02,"message":"Creating partitions"}\n')
        prog = [e for e in evs if e["type"] == "progress"]
        self.assertEqual(prog[0]["step"], "partition")
        self.assertEqual(prog[0]["label"], "Preparing the disk")
        self.assertTrue(p.started_partitioning)
        evs = p.feed('{"step":"done","fraction":1.0,"message":"ok"}\n')
        self.assertEqual(evs[-1]["type"], "done")
        self.assertTrue(p.finished)
        self.assertEqual(p.fraction, 1.0)

    def test_confirm_question(self):
        p = logic.ProgressParser()
        evs = p.feed('{"step":"confirm","fraction":0.0,"message":"waiting"}\n')
        self.assertEqual([e["type"] for e in evs], ["log", "confirm"])
        self.assertTrue(p.waiting_for_go)
        self.assertFalse(p.started_partitioning)
        self.assertEqual(p.fraction, 0.0)

    def test_partial_lines_and_garbage(self):
        p = logic.ProgressParser()
        line = json.dumps({"step": "copy", "fraction": 0.5, "message": "Copying"}) + "\n"
        evs = []
        for ch in ("garbage before\n" + line):
            evs += p.feed(ch)
        self.assertEqual(evs[0], {"type": "log", "text": "garbage before"})
        self.assertEqual([e["type"] for e in evs[1:]], ["log", "progress"])
        self.assertEqual(evs[-1]["fraction"], 0.5)
        self.assertEqual(p.feed("{not json\n"), [{"type": "log", "text": "{not json"}])
        self.assertEqual(p.feed('{"no_step": 1}\n')[0]["type"], "log")
        self.assertEqual(p.feed('[1, 2]\n')[0]["type"], "log")
        self.assertEqual(p.feed("\n\n   \n"), [])
        self.assertEqual(p.feed(b"\xff\xfe broken utf-8\n")[0]["type"], "log")
        self.assertEqual(p.feed('{"step":"copy","fraction":0.6}\r\n')[-1]["fraction"], 0.6)

    def test_trailing_line_without_newline(self):
        p = logic.ProgressParser()
        self.assertEqual(p.feed('{"step":"done","fraction":1}'), [])
        self.assertEqual(p.finish()[-1]["type"], "done")
        self.assertEqual(p.finish(), [])

    def test_bad_fractions(self):
        p = logic.ProgressParser()
        self.assertEqual(p.line('{"step":"copy","fraction":7}')[-1]["fraction"], 1.0)
        p = logic.ProgressParser()
        self.assertEqual(p.line('{"step":"copy","fraction":-3}')[-1]["fraction"], 0.0)
        self.assertEqual(p.line('{"step":"copy","fraction":"half"}')[-1]["fraction"], 0.0)
        self.assertEqual(p.line('{"step":"copy","fraction":true}')[-1]["fraction"], 0.0)
        self.assertEqual(p.line('{"step":"copy","fraction":NaN}')[-1]["fraction"], 0.0)
        p.line('{"step":"copy","fraction":0.7}')
        self.assertEqual(p.line('{"step":"copy","fraction":0.4}')[-1]["fraction"], 0.7)  # never backwards

    def test_steps_do_not_go_back_and_unknown_steps(self):
        p = logic.ProgressParser()
        p.line('{"step":"configure","fraction":0.85}')
        self.assertEqual(p.line('{"step":"copy","fraction":0.86}')[-1]["step"], "configure")
        ev = logic.ProgressParser().line('{"step":"warming-up","fraction":0.0,"message":"hi"}')[-1]
        self.assertEqual(ev["type"], "progress")
        self.assertEqual(ev["label"], "Warming-up")

    def test_error_line(self):
        p = logic.ProgressParser()
        evs = p.feed('{"step":"error","message":"grub-install failed","log":"/var/log/altura-installer.log"}\n')
        self.assertEqual(evs[-1], {"type": "error", "message": "grub-install failed",
                                   "log": "/var/log/altura-installer.log"})
        self.assertEqual(p.error, "grub-install failed")
        evs = logic.ProgressParser().line('{"step":"error"}')
        self.assertEqual(evs[-1]["log"], logic.DEFAULT_LOG)
        self.assertTrue(evs[-1]["message"])

    def test_runaway_line(self):
        p = logic.ProgressParser()
        evs = p.feed("x" * (logic.ProgressParser.MAX_LINE + 10))
        self.assertEqual(evs[0]["type"], "log")
        self.assertEqual(p._buf, "")

    def test_step_states_and_exit_messages(self):
        st = logic.step_states("copy")
        self.assertEqual([s[2] for s in st], ["done", "done", "active", "pending", "pending", "pending"])
        self.assertTrue(all(s[2] == "done" for s in logic.step_states("done")))
        self.assertTrue(all(s[2] == "pending" for s in logic.step_states(None)))
        self.assertIn("not given", logic.exit_message(126))
        self.assertIn("not allowed", logic.exit_message(127))
        self.assertEqual(logic.exit_message(0), "")
        self.assertIn("3", logic.exit_message(3))

    def test_probe_output(self):
        p = logic.parse_probe_output(json.dumps(probe()))
        self.assertEqual(len(p["disks"]), 3)
        p = logic.parse_probe_output("warning: something\n" + json.dumps(probe()) + "\n")
        self.assertEqual(p["firmware"], "uefi")
        for bad in ("", "nothing", '{"disks": 3}', "[]"):
            with self.assertRaises(ValueError):
                logic.parse_probe_output(bad)


class Requirements(unittest.TestCase):
    def test_all_good(self):
        c = logic.check_requirements(500 * GB, 8 * GiB, False, False)
        self.assertEqual({k: s for k, s, _t, _x in c},
                         {"disk": "ok", "ram": "ok", "power": "ok", "internet": "ok"})
        self.assertFalse(logic.requirements_block(c))

    def test_warnings(self):
        c = logic.check_requirements(500 * GB, 2 * GiB, True, True)
        st = {k: s for k, s, _t, _x in c}
        self.assertEqual(st["ram"], "warn")
        self.assertEqual(st["power"], "warn")
        self.assertEqual(st["secureboot"], "warn")
        self.assertFalse(logic.requirements_block(c))  # warnings only
        sb = next(x for k, _s, _t, x in c if k == "secureboot")
        self.assertIn("Secure Boot off", sb)

    def test_small_disk_blocks(self):
        c = logic.check_requirements(16 * GB, 8 * GiB, None, None)
        self.assertTrue(logic.requirements_block(c))
        self.assertNotIn("power", [k for k, *_ in c])
        self.assertNotIn("secureboot", [k for k, *_ in c])
        self.assertFalse(logic.requirements_block(logic.check_requirements(None, None, None, None)))

    def test_ram_threshold(self):
        # a PC with 4 GB of memory reports a bit less than 4 GiB: no warning
        st = {k: s for k, s, *_ in logic.check_requirements(500 * GB, int(3.7 * GiB), None, None)}
        self.assertEqual(st["ram"], "ok")


class Lists(unittest.TestCase):
    EVDEV = """! model
  pc105           Generic 105-key PC
! layout
  us              English (US)
  bd              Bangla
  de              German
! variant
  probhat         bd: Bangla (Probhat)
  intl            us: English (US, intl., with dead keys)
  dvorak          us: English (Dvorak)
  nodeadkeys      de: German (no dead keys)
! option
  grp             Switching to another layout
"""

    def test_parse_evdev(self):
        layouts, variants = lists.parse_evdev_lst(self.EVDEV)
        self.assertEqual(layouts, [("bd", "Bangla"), ("us", "English (US)"), ("de", "German")])
        self.assertEqual(variants["us"], [("dvorak", "English (Dvorak)"), ("intl", "English (US, intl., with dead keys)")])
        self.assertEqual(variants["bd"], [("probhat", "Bangla (Probhat)")])
        self.assertNotIn("grp", [n for n, _d in layouts])

    def test_keyboard_fallback(self):
        layouts, variants = lists.keyboard_lists("/nonexistent/evdev.lst")
        self.assertIn("us", [n for n, _d in layouts])
        self.assertIn("bd", variants)

    def test_real_evdev_if_present(self):
        if not os.path.exists(lists.EVDEV_LST):
            self.skipTest("xkb-data not installed")
        layouts, variants = lists.keyboard_lists()
        self.assertGreater(len(layouts), 50)
        self.assertIn("us", [n for n, _d in layouts])

    def test_default_layout(self):
        layouts, _v = lists.parse_evdev_lst(self.EVDEV)
        self.assertEqual(lists.default_layout("bn_BD.UTF-8", layouts, env_layout=""), "bd")
        self.assertEqual(lists.default_layout("de_DE.UTF-8", layouts, env_layout=""), "de")
        self.assertEqual(lists.default_layout("fr_FR.UTF-8", layouts, env_layout=""), "us")
        self.assertEqual(lists.default_layout("en_US.UTF-8", layouts, env_layout="de,us"), "de")

    def test_locales(self):
        self.assertEqual(lists.norm_locale("bn_BD.utf8"), "bn_BD.UTF-8")
        self.assertEqual(lists.norm_locale("sr_RS.utf8@latin"), "sr_RS.UTF-8@latin")
        with tempfile.TemporaryDirectory() as d:
            sup = os.path.join(d, "SUPPORTED")
            with open(sup, "w") as f:
                f.write("en_US.UTF-8 UTF-8\nbn_BD UTF-8\nde_DE ISO-8859-1\n")
            items = lists.locale_list(sup)
            self.assertEqual([c for c, _n, _e in items], ["bn_BD.UTF-8", "en_US.UTF-8"])
        self.assertGreater(len(lists.locale_list("/nonexistent")), 30)
        for code, _n, _e in lists.LOCALES:
            self.assertIsNone(planmod.validate_locale(code), code)
        avail = [c for c, _n, _e in lists.LOCALES]
        self.assertEqual(lists.default_locale("bn_BD.utf8", avail), "bn_BD.UTF-8")
        self.assertEqual(lists.default_locale("de_AT.UTF-8", ["en_US.UTF-8", "de_DE.UTF-8"]), "en_US.UTF-8")
        self.assertEqual(lists.default_locale("C.UTF-8", avail), "en_US.UTF-8")
        self.assertEqual(lists.default_locale("de_DE", avail), "de_DE.UTF-8")
        self.assertIn("Bangla", lists.locale_display("bn_BD.UTF-8"))
        self.assertTrue(lists.match("bang desh", "Bangla (Bangladesh)", "bn_BD.UTF-8"))
        self.assertFalse(lists.match("german", "Bangla"))

    ZONES = "# comment\nBD\t+2343+09025\tAsia/Dhaka\nUS\t+404251-0740023\tAmerica/New_York\n" \
            "US\t+340308-1181434\tAmerica/Los_Angeles\nAR\t-3436-05827\tAmerica/Argentina/Buenos_Aires\n"

    def test_timezones(self):
        with tempfile.TemporaryDirectory() as d:
            tab = os.path.join(d, "zone.tab")
            with open(tab, "w") as f:
                f.write(self.ZONES)
            zones = lists.timezone_list(tab)
            self.assertEqual(zones[-1], ("UTC", "Coordinated Universal Time", "Etc/UTC"))
            self.assertEqual([z[0] for z in zones[:-1]], ["America", "America", "America", "Asia"])
            self.assertIn(("America", "Argentina \u2014 Buenos Aires", "America/Argentina/Buenos_Aires"), zones)
            self.assertEqual(lists.zone_for_country("us", tab), "America/New_York")
            self.assertEqual(lists.guess_timezone("Asia/Dhaka", "en_US.UTF-8", zones, tab), "Asia/Dhaka")
            self.assertEqual(lists.guess_timezone("Etc/UTC", "bn_BD.UTF-8", zones, tab), "Asia/Dhaka")
            self.assertEqual(lists.guess_timezone(None, "en_US.UTF-8", zones, tab), "America/New_York")
            self.assertEqual(lists.guess_timezone("Mars/Base", "fr_FR.UTF-8", zones, tab), "Etc/UTC")
            for _r, _c, tz in zones:
                self.assertIsNone(planmod.validate_timezone(tz), tz)
            etc = os.path.join(d, "timezone")
            with open(etc, "w") as f:
                f.write("Asia/Dhaka\n")
            self.assertEqual(lists.current_timezone("Europe/Berlin\n", etc), "Europe/Berlin")
            self.assertEqual(lists.current_timezone("", etc), "Asia/Dhaka")
            link = os.path.join(d, "localtime")
            os.symlink("/usr/share/zoneinfo/Asia/Kolkata", link)
            self.assertEqual(lists.current_timezone(None, "/nonexistent", link), "Asia/Kolkata")
            self.assertIsNone(lists.current_timezone(None, "/nonexistent", "/nonexistent"))
        self.assertTrue(any(tz == "Asia/Dhaka" for _r, _c, tz in lists.timezone_list("/nonexistent")))

    def test_time_preview(self):
        now = datetime.datetime(2026, 12, 24, 7, 30, tzinfo=datetime.timezone.utc)
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo("Asia/Dhaka")
        except Exception:  # noqa: BLE001
            self.skipTest("no tz database")
        self.assertEqual(lists.local_time_preview("Asia/Dhaka", now), "13:30, Thursday 24 December")
        self.assertEqual(lists.local_time_preview("Not/AZone", now), "")


class SysInfo(unittest.TestCase):
    def mk(self, root, name, **files):
        d = os.path.join(root, name)
        os.makedirs(d)
        for k, v in files.items():
            with open(os.path.join(d, k), "w") as f:
                f.write(v + "\n")

    def test_power(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(sysinfo.on_battery(d))  # desktop / VM: no battery
            self.mk(d, "AC", type="Mains", online="0")
            self.mk(d, "BAT0", type="Battery", status="Discharging")
            self.assertTrue(sysinfo.on_battery(d))
            with open(os.path.join(d, "AC", "online"), "w") as f:
                f.write("1\n")
            self.assertFalse(sysinfo.on_battery(d))
        with tempfile.TemporaryDirectory() as d:
            self.mk(d, "BAT1", type="Battery", status="Charging")
            self.mk(d, "hidpp_battery_0", type="Battery", status="Discharging", scope="Device")
            self.assertFalse(sysinfo.on_battery(d))  # a wireless mouse battery does not count
        self.assertIsNone(sysinfo.on_battery("/nonexistent"))

    def test_secure_boot(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(sysinfo.secure_boot_enabled(d))
            path = os.path.join(d, f"SecureBoot-{sysinfo.SECURE_BOOT_GUID}")
            with open(path, "wb") as f:
                f.write(b"\x06\x00\x00\x00\x01")
            self.assertTrue(sysinfo.secure_boot_enabled(d))
            with open(path, "wb") as f:
                f.write(b"\x06\x00\x00\x00\x00")
            self.assertFalse(sysinfo.secure_boot_enabled(d))
            with open(path, "wb") as f:
                f.write(b"\x06")
            self.assertIsNone(sysinfo.secure_boot_enabled(d))

    def test_ram_mounts_disks(self):
        with tempfile.TemporaryDirectory() as d:
            mi = os.path.join(d, "meminfo")
            with open(mi, "w") as f:
                f.write("MemTotal:        3946780 kB\nMemFree: 1 kB\n")
            self.assertEqual(sysinfo.ram_bytes(mi), 3946780 * 1024)
            self.assertIsNone(sysinfo.ram_bytes("/nonexistent"))
            mounts = os.path.join(d, "mounts")
            for dev, want in (("/dev/sdb1", "sdb"), ("/dev/sdb", "sdb"), ("/dev/nvme0n1p2", "nvme0n1"),
                              ("/dev/nvme1n1", "nvme1n1"), ("/dev/mmcblk0p1", "mmcblk0")):
                with open(mounts, "w") as f:
                    f.write(f"proc /proc proc rw 0 0\n{dev} /run/live/medium iso9660 ro 0 0\n")
                self.assertEqual(sysinfo.live_device(mounts), want, dev)
            with open(mounts, "w") as f:
                f.write("proc /proc proc rw 0 0\n")
            self.assertIsNone(sysinfo.live_device(mounts))
            blk = os.path.join(d, "block")
            self.mk(blk, "sda", size=str(1000215216))
            self.mk(blk, "sdb", size=str(30031872))
            self.mk(blk, "loop0", size=str(99999999999))
            self.mk(blk, "sr0", size=str(99999999999))
            self.assertEqual(sysinfo.largest_disk_bytes(blk), 1000215216 * 512)
            self.assertEqual(sysinfo.largest_disk_bytes(blk, exclude="sda"), 30031872 * 512)
            self.assertIsNone(sysinfo.largest_disk_bytes("/nonexistent"))


class FakeHelper(unittest.TestCase):
    def test_probe_matches_contract(self):
        p = probe()
        for key in ("firmware", "live_device", "ram_bytes", "disks", "min_disk_bytes"):
            self.assertIn(key, p)
        for d in p["disks"]:
            for key in ("path", "model", "size_bytes", "removable", "is_live_medium", "partition_table",
                        "partitions", "free_regions"):
                self.assertIn(key, d)
            for part in d["partitions"]:
                for key in ("path", "number", "start_bytes", "size_bytes", "fstype", "label", "is_esp", "os"):
                    self.assertIn(key, part)
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(fake.main(["--probe"]), 0)
        self.assertEqual(logic.parse_probe_output(buf.getvalue())["disks"][0]["path"], "/dev/sda")

    def run_fake(self, kind, answer=None):
        path = planmod.write_plan_file(logic.build_plan(good_state()))
        env = dict(os.environ, ALTURA_INSTALLER_FAKE=kind, ALTURA_INSTALLER_FAKE_DELAY="0",
                   PYTHONPATH=SRC)
        extra = [] if answer is None else ["--confirm-stdin"]
        r = subprocess.run([sys.executable, "-m", "altura_installer.ui.fake", "--install", path, *extra],
                           input=answer, capture_output=True, text=True, env=env, timeout=60)
        self.assertFalse(os.path.exists(path), "the plan file must be deleted")
        p = logic.ProgressParser()
        evs = p.feed(r.stdout) + p.finish()
        return r.returncode, p, evs

    def test_fake_install_success(self):
        rc, p, evs = self.run_fake("1")
        self.assertEqual(rc, 0)
        self.assertTrue(p.finished)
        self.assertEqual(evs[0]["type"], "log")  # the deliberate non-JSON first line
        steps = [e["step"] for e in evs if e["type"] == "progress"]
        self.assertEqual(list(dict.fromkeys(steps)), [s for s, _l in logic.STEPS])

    def test_fake_install_confirm_go_and_cancel(self):
        rc, p, evs = self.run_fake("1", answer="go\n")
        self.assertEqual(rc, 0)
        self.assertTrue(p.finished)
        types = [e["type"] for e in evs]
        self.assertLess(types.index("confirm"), types.index("progress"))
        for answer in ("cancel\n", ""):   # "" = end of input (the window went away)
            rc, p, evs = self.run_fake("1", answer=answer)
            self.assertEqual(rc, 1)
            self.assertFalse(p.started_partitioning)
            self.assertIn("cancelled", p.error)
            self.assertNotIn("progress", [e["type"] for e in evs])

    def test_window_uses_the_confirm_channel_not_signals(self):
        """Review finding: Cancel sent SIGTERM to the root helper, which the unprivileged window
        cannot do, and said "Cancelling..." while the install went on."""
        with open(os.path.join(SRC, "altura_installer", "ui", "app.py"), encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn("send_signal", text)
        self.assertIn('"--confirm-stdin"', text)
        self.assertIn("STDIN_PIPE", text)
        self.assertIn('self.answer_helper("cancel" if self.cancel_requested else "go")', text)

    def test_fake_install_error(self):
        rc, p, evs = self.run_fake("error")
        self.assertEqual(rc, 1)
        self.assertFalse(p.finished)
        self.assertEqual(evs[-1]["type"], "error")
        self.assertIn("grub-install", p.error)


class Files(unittest.TestCase):
    def test_desktop_entry(self):
        path = os.path.join(INST, "data", "applications", "altura-installer.desktop")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("\nName=Install Altura OS\n", text)
        self.assertIn("\nExec=altura-installer\n", text)
        self.assertRegex(text, r"\nIcon=altura(-installer)?\n")
        self.assertNotIn("calamares", text.lower())
        if shutil.which("desktop-file-validate"):
            r = subprocess.run(["desktop-file-validate", path], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_launcher(self):
        path = os.path.join(INST, "bin", "altura-installer")
        self.assertTrue(os.access(path, os.X_OK))
        subprocess.run(["sh", "-n", path], check=True)
        env = dict(os.environ, ALTURA_INSTALLER_LIB=SRC, ALTURA_PYTHON=sys.executable)
        r = subprocess.run([path, "--version"], capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r"^altura-installer \d")
        r = subprocess.run([path, "--help"], capture_output=True, text=True, env=env, timeout=30)
        self.assertIn("ALTURA_INSTALLER_FAKE", r.stdout)
        r = subprocess.run([path, "--bogus"], capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(r.returncode, 2)
        if shutil.which("shellcheck"):
            r = subprocess.run(["shellcheck", path], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout)

    def test_ui_sources_compile_and_follow_rules(self):
        ui = os.path.join(SRC, "altura_installer", "ui")
        # PC / platform makers, assembled from pieces so that this file does not contain the names
        words = ["ac" + "er", "as" + "us", "de" + "ll", "len" + "ovo", "hua" + "wei", "sam" + "sung",
                 "tosh" + "iba", "fuj" + "itsu", "hew" + "lett", "app" + "le", "goo" + "gle", "micro" + "soft"]
        makers = re.compile(r"\b(" + "|".join(words) + r")\b", re.I)
        for name in sorted(os.listdir(ui)):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(ui, name), encoding="utf-8") as f:
                text = f.read()
            compile(text, name, "exec")
            self.assertIsNone(makers.search(text), name)

    def test_logic_modules_do_not_import_gtk(self):
        code = ("import sys; sys.path.insert(0, %r)\n"
                "import altura_installer.ui.logic, altura_installer.ui.lists, altura_installer.ui.sysinfo, "
                "altura_installer.ui.fake, altura_installer.ui.style\n"
                "assert 'gi' not in sys.modules, 'gi imported'\n") % SRC
        subprocess.run([sys.executable, "-c", code], check=True, timeout=30)


def gtk_available():
    try:
        r = subprocess.run([sys.executable, "-c", "import gi; gi.require_version('Gtk','4.0'); "
                            "gi.require_version('Adw','1'); from gi.repository import Gtk, Adw"],
                           capture_output=True, timeout=30)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


@unittest.skipUnless(gtk_available(), "PyGObject with GTK 4 + libadwaita not importable")
class GtkSmoke(unittest.TestCase):
    def test_app_module_imports(self):
        code = ("import sys; sys.path.insert(0, %r)\n"
                "from altura_installer.ui import app\n"
                "assert app.PAGES[0] == 'welcome' and app.PAGES[-1] == 'done'\n"
                "assert app.helper_argv('--probe')[:2] == ['pkexec', '/usr/libexec/altura/altura-install-helper']\n"
                % SRC)
        env = {k: v for k, v in os.environ.items() if not k.startswith("ALTURA_INSTALL")}
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
