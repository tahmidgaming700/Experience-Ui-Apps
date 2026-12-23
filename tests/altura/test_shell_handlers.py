"""Tests for the Windows-program and Android-package handlers with fake runners and UIs: no Wine, no
Waydroid, no display, nothing is downloaded.

  python3 -m unittest discover -s tests/altura -p 'test_shell*.py' -v
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "altura", "shell", "src"))

from altura_shell.handlers import android_app, common, windows_app  # noqa: E402


class FakeUI:
    def __init__(self, confirm=True):
        self.events = []
        self._confirm = confirm

    def info(self, title, text):
        self.events.append(("info", title, text))

    def error(self, title, text):
        self.events.append(("error", title, text))

    def confirm(self, title, text, ok_label="Continue"):
        self.events.append(("confirm", title, text, ok_label))
        return self._confirm

    @contextlib.contextmanager
    def progress(self, title, text):
        self.events.append(("progress", title))
        yield

    def kinds(self):
        return [e[0] for e in self.events]


class FakeRunner:
    def __init__(self, have=("wine", "waydroid", "pkexec"), results=None, on_run=None):
        self.have = set(have)
        self.results = results or {}
        self.on_run = on_run
        self.ran, self.spawned = [], []

    def which(self, name):
        return f"/usr/bin/{name}" if name in self.have else None

    def run(self, argv, env=None, timeout=None):
        self.ran.append((list(argv), dict(env or {})))
        if self.on_run:
            self.on_run(argv)
        res = self.results.get(tuple(argv[:3]))
        if callable(res):
            return res()
        return res or (0, "", "")

    def spawn(self, argv, env=None, cwd=None):
        self.spawned.append((list(argv), dict(env or {}), cwd))


class WindowsAppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        self.exe = os.path.join(self.home, "Setup Tool.EXE")
        self.msi = os.path.join(self.home, "pkg.msi")
        for p in (self.exe, self.msi):
            with open(p, "wb") as fh:
                fh.write(b"MZ")
        self.env = {"HOME": self.home, "PATH": "/usr/bin"}
        self.prefix = os.path.join(self.home, ".local", "share", "altura", "wine", "default")

    def tearDown(self):
        self.tmp.cleanup()

    def make_prefix(self, _argv=None):
        os.makedirs(self.prefix, exist_ok=True)
        with open(os.path.join(self.prefix, "system.reg"), "w") as fh:
            fh.write("WINE REGISTRY\n")

    def test_parse_args(self):
        self.assertEqual(windows_app.parse_args(["x", self.exe, "/S"]), (self.exe, ["/S"]))
        self.assertEqual(windows_app.parse_args(["x", "--", "file:///tmp/a%20b.exe"]), ("/tmp/a b.exe", []))
        for bad in (["x"], ["x", "--help"], ["x", "notes.txt"], ["x", "app.apk"]):
            with self.assertRaises(ValueError):
                windows_app.parse_args(bad)

    def test_first_run_creates_prefix_then_launches(self):
        ui, runner = FakeUI(), FakeRunner(on_run=self.make_prefix)
        rc = windows_app.workflow(["x", self.exe, "--flag"], self.env, runner, ui)
        self.assertEqual(rc, 0)
        self.assertEqual(ui.kinds(), ["progress"])
        argv, env = runner.ran[0]
        self.assertEqual(argv, ["wine", "wineboot", "--init"])
        self.assertEqual(env["WINEPREFIX"], self.prefix)
        self.assertEqual(runner.spawned[0][0], ["wine", "start", "/unix", self.exe, "--flag"])
        self.assertEqual(runner.spawned[0][1]["WINEPREFIX"], self.prefix)
        self.assertEqual(runner.spawned[0][2], self.home)

    def test_existing_prefix_and_msi(self):
        self.make_prefix()
        ui, runner = FakeUI(), FakeRunner()
        self.assertEqual(windows_app.workflow(["x", self.msi], self.env, runner, ui), 0)
        self.assertEqual(runner.ran, [])
        self.assertEqual(runner.spawned[0][0], ["wine", "msiexec", "/i", self.msi])

    def test_custom_prefix_and_wine_stable(self):
        custom = os.path.join(self.home, "pfx")
        env = dict(self.env, ALTURA_WINEPREFIX=custom)
        self.assertEqual(windows_app.prefix_dir(env), custom)
        os.makedirs(custom)
        open(os.path.join(custom, "system.reg"), "w").close()
        runner = FakeRunner(have=("wine-stable",))
        self.assertEqual(windows_app.workflow(["x", self.exe], env, runner, FakeUI()), 0)
        self.assertEqual(runner.spawned[0][0][0], "wine-stable")

    def test_errors(self):
        ui = FakeUI()
        self.assertEqual(windows_app.workflow(["x"], self.env, FakeRunner(), ui), 2)
        self.assertEqual(windows_app.workflow(["x", os.path.join(self.home, "missing.exe")], self.env,
                                              FakeRunner(), ui), 2)
        r = FakeRunner(have=())
        self.assertEqual(windows_app.workflow(["x", self.exe], self.env, r, ui), 3)
        self.assertIn("not installed", ui.events[-1][2])
        self.assertEqual(r.spawned, [])
        fail = FakeRunner(results={("wine", "wineboot", "--init"): (1, "", "boom")})
        self.assertEqual(windows_app.workflow(["x", self.exe], self.env, fail, ui), 4)
        self.assertEqual(fail.spawned, [])
        self.assertTrue(all(k in ("error", "progress") for k in ui.kinds()))
        self.assertEqual(ui.kinds()[-1], "error")


class AndroidAppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.apk = os.path.join(self.tmp.name, "My App.apk")
        with open(self.apk, "wb") as fh:
            fh.write(b"PK")

    def tearDown(self):
        self.tmp.cleanup()

    def run_flow(self, status, ui, runner, argv=None):
        return android_app.workflow(argv or ["x", self.apk], {"HOME": self.tmp.name}, runner, ui,
                                    status=lambda: status, sleep=lambda s: None, wait_s=6)

    def test_not_initialised_declined_downloads_nothing(self):
        ui, runner = FakeUI(confirm=False), FakeRunner()
        rc = self.run_flow({"installed": True, "initialised": False}, ui, runner)
        self.assertEqual(rc, 1)
        self.assertEqual(ui.kinds(), ["confirm"])
        self.assertIn("about 1 GB", ui.events[0][2])
        self.assertIn("LineageOS", ui.events[0][2])
        self.assertEqual(runner.ran, [])
        self.assertEqual(runner.spawned, [])

    def test_not_initialised_confirmed(self):
        status_out = iter([(0, "Session:\tSTOPPED\n", ""), (0, "Session:\tRUNNING\n", "")])
        runner = FakeRunner(results={("waydroid", "status"): lambda: next(status_out)})
        ui = FakeUI(confirm=True)
        rc = self.run_flow({"installed": True, "initialised": False}, ui, runner)
        self.assertEqual(rc, 0)
        ran = [a for a, _e in runner.ran]
        self.assertEqual(ran[0], ["pkexec", "waydroid", "init"])
        self.assertNotIn("-s", ran[0])  # never asks for GAPPS images
        self.assertEqual(ran[-1], ["waydroid", "app", "install", self.apk])
        self.assertEqual(runner.spawned[0][0], ["waydroid", "session", "start"])
        self.assertEqual(ui.kinds()[0], "confirm")
        self.assertEqual(ui.kinds()[-1], "info")

    def test_initialised_running_session(self):
        runner = FakeRunner(results={("waydroid", "status"): (0, "Session:\tRUNNING\nContainer:\tRUNNING\n", "")})
        ui = FakeUI()
        self.assertEqual(self.run_flow({"installed": True, "initialised": True}, ui, runner), 0)
        self.assertNotIn("confirm", ui.kinds())
        self.assertEqual([a for a, _e in runner.ran], [["waydroid", "status"], ["waydroid", "app", "install", self.apk]])
        self.assertEqual(runner.spawned, [])

    def test_errors(self):
        ui = FakeUI()
        self.assertEqual(self.run_flow({"installed": False, "initialised": False}, ui, FakeRunner()), 3)
        self.assertIn("not installed", ui.events[-1][2])
        self.assertEqual(self.run_flow({"installed": True, "initialised": True}, ui, FakeRunner(),
                                       ["x", "app.exe"]), 2)
        self.assertEqual(self.run_flow({"installed": True, "initialised": True}, ui, FakeRunner(),
                                       ["x", os.path.join(self.tmp.name, "nope.apk")]), 2)
        self.assertEqual(self.run_flow({"installed": True, "initialised": True}, ui, FakeRunner(),
                                       ["x", self.apk, "extra"]), 2)
        fail_init = FakeRunner(results={("pkexec", "waydroid", "init"): (126, "", "dismissed")})
        self.assertEqual(self.run_flow({"installed": True, "initialised": False}, FakeUI(True), fail_init), 4)
        never = FakeRunner(results={("waydroid", "status"): (0, "Session:\tSTOPPED\n", "")})
        self.assertEqual(self.run_flow({"installed": True, "initialised": True}, FakeUI(), never), 5)
        bad_install = FakeRunner(results={("waydroid", "status"): (0, "Session:\tRUNNING\n", ""),
                                          ("waydroid", "app", "install"): (1, "", "INSTALL_FAILED")})
        self.assertEqual(self.run_flow({"installed": True, "initialised": True}, FakeUI(), bad_install), 6)

    def test_session_running_parser(self):
        self.assertTrue(android_app.session_running("Session:\tRUNNING\n"))
        self.assertFalse(android_app.session_running("Session:\tSTOPPED\n"))
        self.assertFalse(android_app.session_running(""))


class ConsoleUITests(unittest.TestCase):
    def test_console_never_confirms_without_tty(self):
        out = io.StringIO()
        ui = common.ConsoleUI(stream=out, stdin=io.StringIO("y\n"))
        self.assertFalse(ui.confirm("Download?", "1 GB"))
        ui.info("t", "x")
        ui.error("t", "y")
        with ui.progress("p", "q"):
            pass
        self.assertIn("ERROR: t: y", out.getvalue())

    def test_make_ui_without_display(self):
        self.assertIsInstance(common.make_ui("x", {}), common.ConsoleUI)


if __name__ == "__main__":
    unittest.main()
