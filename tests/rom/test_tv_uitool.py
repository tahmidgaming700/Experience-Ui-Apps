"""Unit tests for scripts/test/tv-uitool.py, the parsing and grading helpers of the Android
TV runtime test (scripts/test/tv-runtime-smoke.sh). No device needed: the fixtures under
fixtures/tv/ are uiautomator dumps from a run on the stock Google Android TV emulator
(API 30), and the `dumpsys role` samples follow Android 11's RoleUserState dump format.
Run: python3 -m unittest discover -s tests/rom
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
TOOL = os.path.join(REPO, "scripts", "test", "tv-uitool.py")
FIX = os.path.join(HERE, "fixtures", "tv")
spec = importlib.util.spec_from_file_location("tv_uitool", TOOL)
uitool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(uitool)

# `dumpsys role` on Android 11 (RoleManagerService -> RoleUserState through
# DualDumpOutputStream): one holder is "holders=<pkg>", several are a bracketed list.
DUMPSYS_ROLE = """ROLE MANAGER STATE (dumpsys role):
  user_states={
    user_id=0
    version=1
    packages_hash=0A1B2C
    roles=[
      {
        name=android.app.role.ASSISTANT
        holders=com.google.android.katniss
      }
      {
        name=android.app.role.HOME
        holders=%s
      }
      {
        name=android.app.role.SMS
      }
      {
        name=android.app.role.EMERGENCY
        holders=[
          com.example.a
          com.example.b
        ]
      }
    ]
  }
"""


def run(*args):
    p = subprocess.run([sys.executable, "-I", TOOL, *args], capture_output=True, text=True)
    return p.returncode, p.stdout


class RoleHolders(unittest.TestCase):
    def test_single_holder(self):
        text = DUMPSYS_ROLE % "com.experience.tvlauncher"
        self.assertEqual(uitool.parse_role_holders(text, "android.app.role.HOME"), ["com.experience.tvlauncher"])

    def test_other_launcher_is_not_ours(self):
        text = DUMPSYS_ROLE % "com.google.android.tvlauncher"
        self.assertEqual(uitool.parse_role_holders(text, "android.app.role.HOME"), ["com.google.android.tvlauncher"])

    def test_several_holders_and_none(self):
        text = DUMPSYS_ROLE % "x"
        self.assertEqual(uitool.parse_role_holders(text, "android.app.role.EMERGENCY"), ["com.example.a", "com.example.b"])
        self.assertEqual(uitool.parse_role_holders(text, "android.app.role.SMS"), [])

    def test_role_missing_or_crlf(self):
        self.assertIsNone(uitool.parse_role_holders("Unknown command: get-role-holders\n", "android.app.role.HOME"))
        text = (DUMPSYS_ROLE % "com.experience.tvlauncher").replace("\n", "\r\n")
        self.assertEqual(uitool.parse_role_holders(text, "android.app.role.HOME"), ["com.experience.tvlauncher"])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "role.txt")
            with open(f, "w") as fh:
                fh.write(DUMPSYS_ROLE % "com.experience.tvlauncher")
            self.assertEqual(run("roleholders", f, "android.app.role.HOME"), (0, "com.experience.tvlauncher\n"))
            with open(f, "w") as fh:
                fh.write("Unknown command: get-role-holders\n")
            self.assertEqual(run("roleholders", f, "android.app.role.HOME")[0], 1)


class RecordedFailures(unittest.TestCase):
    """The checks that failed on the emulator must keep failing on the same screens."""

    def test_notes_search_field_with_ime_fails(self):
        # Notes opened with the search field focused and the TV keyboard up: D-pad keys
        # went to the keyboard and focus never moved.
        rc, out = run("appfocus", os.path.join(FIX, "notes-search-ime-0.xml"),
                      os.path.join(FIX, "notes-search-ime-DOWN.xml"), "com.experience.notes")
        self.assertEqual(rc, 1)
        res = json.loads(out)
        self.assertEqual(res["why"], "focus did not move")
        self.assertTrue(res["retry"])

    def test_home_on_google_launcher_is_not_first_card(self):
        rc, out = run("firstcard", os.path.join(FIX, "home-google-launcher.xml"))
        self.assertEqual(rc, 1)
        self.assertIn("com.google.android.tvlauncher", json.loads(out)["why"])


class SystemUpdates(unittest.TestCase):
    """Settings > System updates on the stock TV emulator (not Experience UI: installed build 0).

    updates-below-fold.xml is the recorded dump of the failed run: the old page order put
    Installed and the channel first, so the two-pane TV layout showed no result at all (the
    status card was below the fold of the right pane) and nothing had D-pad focus.
    updates-offer-top.xml is the same window with the pane in the TV layout of UpdatesPage
    (status card with version, size and Download first, positions from the 1080p TV preview)
    and focus on Download, as after RIGHT from the Settings list.
    """
    MANIFEST = os.path.join(FIX, "ota-experience-ui-11-tv.json")
    SOURCE = ("12-06 16:35:31.502  6565  6589 I ExperienceUpdater: manifest "
              "https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/experience-ui-11-tv.json\n")
    RESULT = ("12-06 16:35:32.410  6565  6589 I ExperienceUpdater: result available build "
              "EXP1.0.1.202612061609.userdebug (channel stable, installed 0)\n")
    BELOW = os.path.join(FIX, "updates-below-fold.xml")
    TOP = os.path.join(FIX, "updates-offer-top.xml")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def file(self, name, text):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    def variant(self, old, new, src=None):
        with open(src or self.TOP) as fh:
            text = fh.read()
        self.assertIn(old, text)
        return self.file("variant.xml", text.replace(old, new))

    def grade(self, *dumps, log=None, http="200"):
        logcat = self.file("logcat.txt", self.SOURCE + self.RESULT if log is None else log)
        rc, out = run("updates", logcat, http, self.MANIFEST, "experience-ui-11-tv.json", *dumps)
        return rc, json.loads(out)

    def test_recorded_below_the_fold_dump_still_fails(self):
        # The failed run's log had only the manifest line.
        rc, res = self.grade(self.BELOW, log=self.SOURCE)
        self.assertEqual(rc, 1)
        self.assertEqual(res["page"], "none")
        self.assertIn("page shows 'none'", res["why"])
        self.assertFalse(res["focus_in_pane"])
        # With the updater's result line, the reason names the off-screen result.
        rc, res = self.grade(self.BELOW)
        self.assertEqual(rc, 1)
        self.assertIn("not on any screen", res["why"])
        self.assertIn("available build EXP1.0.1.202612061609.userdebug", res["why"])

    def test_offer_at_the_top_with_focus_in_the_pane_passes(self):
        rc, res = self.grade(self.TOP)
        self.assertEqual(rc, 0, res)
        self.assertEqual(res["result"], "pass")
        self.assertEqual(res["page"], "available")
        self.assertEqual(res["shown_builds"], ["EXP1.0.1.202612061609.userdebug"])
        self.assertTrue(res["status_on_first_screen"])
        self.assertEqual(res["focus_walk"], ["Download"])

    def test_walk_reads_every_screen(self):
        # First screen without a result, the result after D-pad keys: graded on the walk.
        rc, res = self.grade(self.BELOW, self.TOP)
        self.assertEqual(rc, 0, res)
        self.assertEqual(res["status_on_screens"], [1])
        self.assertFalse(res["status_on_first_screen"])

    def test_no_focus_in_the_pane_fails(self):
        rc, res = self.grade(self.variant('focused="true"', 'focused="false"'))
        self.assertEqual(rc, 1)
        self.assertIn("D-pad focus never reached the System updates pane", res["why"])

    def test_build_not_from_the_live_manifest_fails(self):
        rc, res = self.grade(self.variant("EXP1.0.1.202612061609.userdebug", "EXP1.0.0.202611010000.userdebug"))
        self.assertEqual(rc, 1)
        self.assertIn("no live manifest build number on screen", res["why"])

    def test_up_to_date_on_a_non_experience_device_fails(self):
        rc, res = self.grade(self.variant("Update available", "Your system is up to date"))
        self.assertEqual(rc, 1)
        self.assertIn("must be offered", res["why"])

    def test_up_to_date_without_the_not_experience_text_on_screen_fails(self):
        # The "Not running on Experience UI" texts (Hub card, Installed row) can both be off
        # screen; the updater's logged "installed 0" still proves a stock device.
        dump = self.variant("Update available", "Your system is up to date")
        with open(dump) as fh:
            text = fh.read().replace("Not running on Experience UI", "Experience Hub")
        dump = self.file("uptodate.xml", text)
        uptodate = self.RESULT.replace("result available", "result uptodate")
        rc, res = self.grade(dump, log=self.SOURCE + uptodate)
        self.assertEqual(rc, 1, res)
        self.assertEqual(res["logged_installed"], "0")
        self.assertIn("must be offered", res["why"])
        # No result line: the installed build is unknown, which is no proof either.
        rc, res = self.grade(dump, log=self.SOURCE)
        self.assertEqual(rc, 1, res)
        self.assertIn("no installed Experience UI build is logged", res["why"])
        # Only a logged non-zero installed build lets "up to date" pass.
        experience = uptodate.replace("installed 0", "installed EXP1.0.1.202612061609.userdebug")
        rc, res = self.grade(dump, log=self.SOURCE + experience)
        self.assertEqual(rc, 0, res)

    def test_focus_in_the_settings_list_is_not_in_a_non_scrollable_pane(self):
        # The pane not reported as scrollable must not make the Settings list "the pane".
        with open(self.TOP) as fh:
            text = fh.read()

        def set_attr(text, where, attr, value):
            # Set attr on the one <node> tag that contains `where`.
            tags = [m for m in re.finditer(r"<node [^>]*>", text) if where in m.group(0)]
            self.assertEqual(len(tags), 1, where)
            tag = re.sub(attr + r'="[^"]*"', f'{attr}="{value}"', tags[0].group(0))
            return text[:tags[0].start()] + tag + text[tags[0].end():]
        text = set_attr(text, 'bounds="[898,278][1824,1026]"', "scrollable", "false")
        text = set_attr(text, 'text="Download"', "focused", "false")
        self.assertNotIn('focused="true"', text)
        row = set_attr(text, 'focusable="true" focused="false" scrollable="false" long-clickable="false" '
                             'password="false" selected="false" bounds="[128,790][672,928]"', "focused", "true")
        dump = self.file("nonscroll.xml", row)
        rc, res = self.grade(dump)
        self.assertEqual(rc, 1, res)
        self.assertIn("D-pad focus never reached the System updates pane", res["why"])
        self.assertEqual(json.loads(run("updfocus", dump)[1])["pane"], [898, 54, 1824, 1026])
        # Focus on Download in the same non-scrollable pane still counts.
        dump = self.file("nonscroll-dl.xml", set_attr(text, 'text="Download"', "focused", "true"))
        rc, res = self.grade(dump)
        self.assertEqual(rc, 0, res)
        self.assertEqual(res["focus_walk"], ["Download"])

    def test_offer_without_a_download_control_fails(self):
        rc, res = self.grade(self.variant('text="Download"', 'text="Later"'))
        self.assertEqual(rc, 1)
        self.assertIn("no download control", res["why"])

    def test_error_and_wrong_source(self):
        rc, res = self.grade(self.variant("Update available", "Couldn't check for updates"))
        self.assertEqual(rc, 1)
        self.assertEqual(res["page"], "error")
        rc, res = self.grade(self.TOP, log=self.SOURCE.replace("-tv.json", "-gsi.json"))
        self.assertEqual(rc, 1)
        self.assertIn("expected experience-ui-11-tv.json", res["why"])

    def test_404_is_a_warning_only_when_the_page_says_so(self):
        err = self.variant('text="Update available"', 'text="Couldn\'t check for updates"')
        with open(err) as fh:
            text = fh.read()
        err404 = self.file("err404.xml", text.replace(
            "Experience UI 1.0.1 (build EXP1.0.1.202612061609.userdebug) is ready to download.",
            "Couldn't reach the update server (no manifest published at https://x/experience-ui-11-tv.json)"))
        rc, res = self.grade(err404, log=self.SOURCE, http="404")
        self.assertEqual((rc, res["result"]), (0, "warn"))
        rc, res = self.grade(self.TOP, log=self.SOURCE, http="404")
        self.assertEqual((rc, res["result"]), (1, "fail"))

    def test_updfocus(self):
        self.assertEqual(run("updfocus", self.TOP)[0], 0)
        rc, out = run("updfocus", self.BELOW)
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out)["pane"], [898, 278, 1824, 1026])

    def test_usage(self):
        self.assertEqual(run("updates", "a", "b", "c", "d")[0], 2)


if __name__ == "__main__":
    unittest.main()
