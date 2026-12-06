"""Unit tests for scripts/test/tv-uitool.py, the parsing and grading helpers of the Android
TV runtime test (scripts/test/tv-runtime-smoke.sh). No device needed: the fixtures under
fixtures/tv/ are uiautomator dumps from a run on the stock Google Android TV emulator
(API 30), and the `dumpsys role` samples follow Android 11's RoleUserState dump format.
Run: python3 -m unittest discover -s tests/rom
"""
import importlib.util
import json
import os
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


if __name__ == "__main__":
    unittest.main()
