"""Tests for the Internet Recovery web browser (Recovery Apps, phase 2).

  python3 -m unittest discover -s tests/twrp -p 'test_recovery_apps.py' -v

Covers: fbkit (C test with fake devices), the launcher rapp-run (privilege drop; needs root for
the positive cases, fails closed otherwise), TWRP patch 0004 (shape, a harness that runs the
runapp action with fake devices, and, with TWRP_SRC=<checkout of the pinned commit>, that 0003
and 0004 apply), the NetSurf patches (and, with NETSURF_SRC=<netsurf-all-3.11 tree>, that they
apply), the apps.lock pin, the engine's apps_get step and app command (fake bundle, fake curl,
no network), the theme and validator rules, and the Recovery Apps workflow.
Needs gcc/g++ for the C/C++ parts, busybox and jq for the engine (skipped otherwise).
"""
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
INETREC = os.path.join(REPO, "twrp", "inetrec")
APPS = os.path.join(INETREC, "apps")
FBKIT = os.path.join(APPS, "fbkit")
ENGINE = os.path.join(INETREC, "ramdisk", "inetrec", "bin", "inetrec")
THEME = os.path.join(INETREC, "theme", "inetrec.xml")
PATCH3 = os.path.join(INETREC, "patches", "0003-gui-exportvar-importvar.patch")
PATCH4 = os.path.join(INETREC, "patches", "0004-gui-runapp.patch")
NS_PATCHES = [os.path.join(APPS, "netsurf", n) for n in ("libnsfb-linux-surface.patch", "netsurf-recovery.patch")]
FIX = os.path.join(HERE, "fixtures", "inetrec")
WORKFLOW = os.path.join(REPO, ".github", "workflows", "jkm-lx2-recovery-apps.yml")
IMAGE_WORKFLOW = os.path.join(REPO, ".github", "workflows", "jkm-lx2-internet-recovery.yml")
BUILD_APPS = os.path.join(REPO, "scripts", "inetrec", "build-apps.sh")
ADDONLY = os.path.join(REPO, "scripts", "ci", "publish-assets-addonly.sh")
PREFIX = "https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/"
BUSYBOX = shutil.which("busybox")
JQ = shutil.which("jq")
CC = shutil.which("gcc") or shutil.which("cc")
CXX = shutil.which("g++")
IS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0


def slurp(path, mode="r"):
    with open(path, mode) as f:
        return f.read()


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pack = load(os.path.join(REPO, "scripts", "inetrec", "pack_inetrec.py"), "pack_inetrec_apps")
tv = load(os.path.join(REPO, "scripts", "twrp", "twres_validate.py"), "twres_validate_apps")
FAKE_CURL = load(os.path.join(HERE, "test_inetrec.py"), "inetrec_fixtures").FAKE_CURL


def added_lines(patch_text, start_marker):
    """The '+' lines of a patch from the line holding start_marker up to the next context line."""
    lines = patch_text.splitlines()
    i = next(n for n, line in enumerate(lines) if start_marker in line)
    out = []
    for line in lines[i:]:
        if not line.startswith("+"):
            break
        out.append(line[1:])
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ fbkit and the launcher

@unittest.skipUnless(CC, "no C compiler")
class Fbkit(unittest.TestCase):
    STRICT = ["-std=c99", "-Wall", "-Wextra", "-Werror", "-Wundef", "-Wpointer-arith", "-Wcast-align",
              "-Wwrite-strings", "-Wstrict-prototypes", "-Wmissing-prototypes", "-Wmissing-declarations"]

    def test_fbkit_with_fake_devices(self):
        with tempfile.TemporaryDirectory() as d:
            exe = os.path.join(d, "fbkit_test")
            # the flags libnsfb builds its surfaces with
            subprocess.run([CC] + self.STRICT + ["-D_POSIX_C_SOURCE=200112L", "-D_XOPEN_SOURCE=600", "-I", FBKIT,
                            "-o", exe, os.path.join(FIX, "fbkit_test.c"), os.path.join(FBKIT, "fbkit.c")],
                           check=True, capture_output=True)
            with open(os.path.join(d, "fb.raw"), "wb") as f:
                f.write(b"\0" * (64 * 32 * 4))
            r = subprocess.run([exe, os.path.join(d, "fb.raw")], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.strip().splitlines()[-1], "ok")

    def test_launcher_and_probe_build_cleanly(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([CC, "-Wall", "-Wextra", "-Werror", "-o", os.path.join(d, "rapp-run"),
                            os.path.join(FBKIT, "rapp-run.c")], check=True, capture_output=True)
            subprocess.run([CC, "-Wall", "-Wextra", "-Werror", "-I", FBKIT, "-o", os.path.join(d, "fbprobe"),
                            os.path.join(FBKIT, "fbprobe.c"), os.path.join(FBKIT, "fbkit.c")],
                           check=True, capture_output=True)

    def test_launcher_rules_in_source(self):
        src = slurp(os.path.join(FBKIT, "rapp-run.c"))
        # the fixed table: the same apps as the engine and the theme
        ids = re.findall(r'\{ "([a-z]+)", "bin/', src)
        screen = re.findall(r'\{ "([a-z]+)", "bin/[^\n]*A_SCREEN', src)
        self.assertEqual(tuple(screen), pack.APPS)
        # the engine-only entries: the probe of a downloaded video and the mixer listing
        self.assertEqual(tuple(ids), pack.APPS + ("probe", "mixer"))
        engine = slurp(ENGINE)
        self.assertIn(f'APPS_LIST="{" ".join(pack.APPS)}"', engine)
        for need in ("drop_to_app_user(ngroups, ngroups ? groups : NULL)", "AID_INET 3003", "setresgid(RAPP_GID", "setresuid(RAPP_UID",
                     "PR_SET_NO_NEW_PRIVS", "setuid(0) == 0", "RLIMIT_CORE, 0", "execve(path, nargv, nenv)",
                     "(rlim_t)a->nproc", "SYS_capget", "kill(-1, SIGKILL)", "drop_to_app_user(0, NULL)"):
            self.assertIn(need, src)
        # root is dropped before exec, and no grab of the input devices
        self.assertLess(src.index("drop_to_app_user(ngroups, ngroups ? groups : NULL)"), src.index("execve(path"))
        # the browser and fbprobe keep {inet}; the player gets no network group
        self.assertIn('{ "browser", "bin/netsurf-fb", { "-f", "linux", NULL, NULL }, A_SCREEN, AID_INET, 8 }', src)
        self.assertIn('{ "fbprobe", "bin/fbprobe", { NULL, NULL, NULL, NULL }, A_SCREEN, AID_INET, 8 }', src)
        self.assertRegex(src, r'\{ "videos", "bin/rvplay", \{ "--player", NULL, NULL, NULL \}, A_SCREEN \| A_MEDIA, 0, 24 \}')
        # the reaper only signals -1 after the drop was checked
        reap = src[src.index("static int reap(void)"):]
        self.assertLess(reap.index("drop_to_app_user(0, NULL)"), reap.index("kill(-1, SIGKILL)"))
        self.assertNotIn("EVIOCGRAB", src)


@unittest.skipUnless(CC, "no C compiler")
class Launcher(unittest.TestCase):
    """rapp-run built with test paths; the app is a shell script that reports what it got."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="rapp-run-")
        os.chmod(self.d, 0o755)
        self.root, self.home = os.path.join(self.d, "root"), os.path.join(self.d, "home")
        self.inp = os.path.join(self.d, "input")
        for p in (self.root + "/bin", self.inp):
            os.makedirs(p)
        os.chmod(self.root, 0o755)
        os.chmod(self.root + "/bin", 0o755)
        with open(os.path.join(self.d, "fb"), "wb") as f:
            f.write(b"\0" * 4096)
        open(os.path.join(self.inp, "event0"), "w").close()
        open(os.path.join(self.inp, "event2"), "w").close()
        self.exe = os.path.join(self.d, "rapp-run")
        defs = [f'-DRAPP_ROOT="{self.root}"', f'-DRAPP_HOME="{self.home}"', f'-DRAPP_FB_DEV1="{self.d}/fb"',
                f'-DRAPP_FB_DEV2="{self.d}/nofb"', f'-DRAPP_INPUT_DIR="{self.inp}"', "-DRAPP_ACCEPT_NON_EVDEV",
                f'-DRAPP_MEMINFO="{self.d}/meminfo"']
        self.defs = defs
        subprocess.run([CC, "-Wall", "-Wextra", "-Werror"] + defs + ["-o", self.exe, os.path.join(FBKIT, "rapp-run.c")],
                       check=True, capture_output=True)
        os.chmod(self.exe, 0o755)
        self.report = os.path.join(self.home, "report")
        # the launcher's PATH is the bundle's; record the environment, then use the host's tools
        self.app(f"""#!/bin/sh
/usr/bin/env > {self.report}.env
PATH=/usr/bin:/bin
{{ echo "ids $(id -u) $(id -g) $(id -G)"
  grep -E 'NoNewPrivs|^Groups|^Cap(Prm|Eff)' /proc/self/status
  grep -E 'Max core file size|Max processes|Max address space' /proc/self/limits
  ls /proc/self/fd | sort -n | tr '\\n' ' '; echo
  sort {self.report}.env
  echo "args $*"
  echo "cwd $(pwd)"; }} > {self.report}
""")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def app(self, body, name="netsurf-fb"):
        p = os.path.join(self.root, "bin", name)
        with open(p, "w") as f:
            f.write(body)
        os.chmod(p, 0o755)
        return p

    def make_home(self, mode=0o700, uid=10000):
        os.makedirs(self.home, exist_ok=True)
        os.chown(self.home, uid, uid)
        os.chmod(self.home, mode)

    def run_rr(self, *args, preexec=None):
        return subprocess.run([self.exe] + list(args), capture_output=True, text=True, timeout=30,
                              preexec_fn=preexec, env={"PATH": "/usr/bin:/bin", "SECRET": "x"})

    def test_usage_and_unknown_app(self):
        for args in ((), ("nope",), ("browser", "--refresh=fast"), ("../browser",)):
            r = self.run_rr(*args)
            self.assertEqual(r.returncode, 64, (args, r.stderr))

    def test_not_root_fails_closed(self):
        def drop():
            os.setgid(65534)
            os.setuid(65534)
        r = self.run_rr("browser", preexec=drop if IS_ROOT else None)
        self.assertEqual(r.returncode, 71, r.stderr)
        self.assertFalse(os.path.exists(self.report))

    @unittest.skipUnless(IS_ROOT, "needs root (the launcher only runs as root)")
    def test_drops_root_before_the_app(self):
        self.make_home()
        r = self.run_rr("browser", "--refresh=pan")
        self.assertEqual(r.returncode, 0, r.stderr)
        rep = slurp(self.report)
        # uid/gid 10000, and the only supplementary group is inet (3003), for sockets
        self.assertIn("ids 10000 10000 10000 3003\n", rep)
        self.assertRegex(rep, r"Groups:\s*3003\s*\n")
        self.assertRegex(rep, r"CapPrm:\s*0+\n")
        self.assertRegex(rep, r"CapEff:\s*0+\n")
        self.assertRegex(rep, r"NoNewPrivs:\s+1")
        self.assertRegex(rep, r"Max core file size\s+0\s+0")
        self.assertRegex(rep, r"Max processes\s+8\s+8")
        self.assertRegex(rep, r"Max address space\s+1073741824\s+1073741824")   # no meminfo: 1 GiB
        # fb as 3, the two fake input nodes as 4 and 5, nothing else inherited
        self.assertRegex(rep, r"\n0 1 2 3 4 5 (\d+ )?\n")
        self.assertIn("RAPP_FB_FD=3\n", rep)
        self.assertIn("RAPP_INPUT_FDS=4,5\n", rep)
        self.assertIn("FBKIT_REFRESH=pan\n", rep)
        self.assertIn(f"HOME={self.home}\n", rep)
        self.assertNotIn("SECRET", rep)
        self.assertIn("args -f linux\n", rep)
        self.assertIn(f"cwd {self.home}\n", rep)

    @unittest.skipUnless(IS_ROOT, "needs root")
    def test_address_space_follows_free_memory(self):
        # 512 MiB stay for the recovery; the app gets 256 MiB at least and 1 GiB at most (also when
        # less than 512 MiB are free: the subtraction must not wrap)
        self.make_home()
        for avail_kb, want in ((100000, 256 << 20), (524287, 256 << 20), (700000, 256 << 20),
                               (1000000, (1000000 - 524288) * 1024), (3000000, 1 << 30), (0, 1 << 30)):
            with open(os.path.join(self.d, "meminfo"), "w") as f:
                f.write(f"MemTotal: 3800000 kB\nMemFree: 1 kB\nMemAvailable: {avail_kb} kB\n")
            r = self.run_rr("browser")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertRegex(slurp(self.report), rf"Max address space\s+{want}\s+{want}\s", avail_kb)

    @unittest.skipUnless(IS_ROOT, "needs root")
    def test_inherited_fds_above_1024_are_closed(self):
        self.make_home()
        fd = os.open(os.path.join(self.d, "fb"), os.O_RDONLY)
        high = 2000
        os.dup2(fd, high, inheritable=True)
        os.close(fd)
        try:
            r = subprocess.run([self.exe, "browser"], capture_output=True, text=True, timeout=30, pass_fds=(high,),
                               env={"PATH": "/usr/bin:/bin"})
        finally:
            os.close(high)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(slurp(self.report), r"\n0 1 2 3 4 5 (\d+ )?\n")

    @staticmethod
    def app_user_procs():
        out = []
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                st = slurp(f"/proc/{pid}/status")
            except OSError:
                continue
            state = re.search(r"^State:\s+(\S)", st, re.M).group(1)
            uids = re.search(r"^Uid:\s+(.*)$", st, re.M).group(1).split()
            if "10000" in uids and state not in "ZX":
                out.append(int(pid))
        return out

    def test_reap_needs_root(self):
        def drop():
            os.setgid(65534)
            os.setuid(65534)
        r = self.run_rr("--reap", preexec=drop if IS_ROOT else None)
        self.assertEqual(r.returncode, 71, r.stderr)
        self.assertEqual(self.run_rr("--reap", "x").returncode, 64)

    @unittest.skipUnless(IS_ROOT and os.access("/usr/bin/setpriv", os.X_OK), "needs root and setpriv")
    def test_reap_ends_escaped_app_processes(self):
        self.assertEqual(self.app_user_procs(), [], "uid 10000 is in use on this machine")
        drop = ["/usr/bin/setpriv", "--reuid=10000", "--regid=10000", "--clear-groups", "--"]
        # a double fork into a new session, and a plain background process, both as the app user
        subprocess.run(drop + ["/bin/sh", "-c", "setsid sleep 60 < /dev/null > /dev/null 2>&1 & exit 0"], check=True)
        bg = subprocess.Popen(drop + ["sleep", "60"], start_new_session=True)
        # and a zombie of the app user (holds nothing; must not make the reaper fail)
        z = os.fork()
        if z == 0:
            os.setgroups([])
            os.setresgid(10000, 10000, 10000)
            os.setresuid(10000, 10000, 10000)
            os._exit(0)
        try:
            for _ in range(50):
                if len(self.app_user_procs()) >= 2:
                    break
                import time
                time.sleep(0.05)
            self.assertGreaterEqual(len(self.app_user_procs()), 2)
            r = self.run_rr("--reap")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(self.app_user_procs(), [])
            self.assertEqual(bg.wait(timeout=10), -9)
        finally:
            os.waitpid(z, 0)
            if bg.poll() is None:
                bg.kill()
        # nothing left: done at once
        self.assertEqual(self.run_rr("--reap").returncode, 0)

    @unittest.skipUnless(IS_ROOT, "needs root")
    def test_reap_reports_what_it_cannot_end(self):
        # a /proc where a process of the app user never goes away: exit 1 after its rounds
        proc = os.path.join(self.d, "proc", "4242")
        os.makedirs(proc)
        with open(os.path.join(proc, "status"), "w") as f:
            f.write("Name:\tx\nUmask:\t0022\nState:\tS (sleeping)\nTgid:\t4242\nPid:\t4242\n"
                    "Uid:\t10000\t10000\t10000\t10000\nGid:\t10000\t10000\t10000\t10000\n")
        exe = os.path.join(self.d, "rapp-run-fakeproc")
        subprocess.run([CC, "-Wall", "-Wextra", "-Werror"] + self.defs + [f'-DRAPP_PROC="{self.d}/proc"', "-o", exe,
                        os.path.join(FBKIT, "rapp-run.c")], check=True, capture_output=True)
        r = subprocess.run([exe, "--reap"], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("still running", r.stderr)
        # a zombie of the app user does not count
        with open(os.path.join(proc, "status"), "w") as f:
            f.write("Name:\tx\nState:\tZ (zombie)\nUid:\t10000\t10000\t10000\t10000\n")
        self.assertEqual(subprocess.run([exe, "--reap"], capture_output=True, timeout=30).returncode, 0)

    @unittest.skipUnless(IS_ROOT, "needs root")
    def test_refusals_before_the_app_runs(self):
        cases = []
        self.make_home(mode=0o755)
        cases.append(("home mode", 70))
        for label, code in cases:
            r = self.run_rr("browser")
            self.assertEqual(r.returncode, code, (label, r.stderr))
        self.make_home(uid=0)
        self.assertEqual(self.run_rr("browser").returncode, 70)
        self.make_home()
        app = os.path.join(self.root, "bin", "netsurf-fb")
        os.chmod(app, 0o775)                                    # group-writable app
        self.assertEqual(self.run_rr("browser").returncode, 70)
        os.chmod(app, 0o755)
        os.chown(app, 10000, 10000)                             # not root's
        self.assertEqual(self.run_rr("browser").returncode, 70)
        os.chown(app, 0, 0)
        os.chmod(os.path.join(self.root, "bin"), 0o777)         # writable directory
        self.assertEqual(self.run_rr("browser").returncode, 70)
        os.chmod(os.path.join(self.root, "bin"), 0o755)
        os.remove(app)
        os.symlink("/bin/sh", app)                              # a link instead of the app
        self.assertEqual(self.run_rr("browser").returncode, 70)
        os.remove(app)
        self.assertEqual(self.run_rr("browser").returncode, 70)  # missing
        self.app("#!/bin/sh\necho ran > /dev/null\n")
        os.rename(os.path.join(self.d, "fb"), os.path.join(self.d, "fb.off"))
        self.assertEqual(self.run_rr("browser").returncode, 72)  # no framebuffer
        self.assertFalse(os.path.exists(self.report))

    @unittest.skipUnless(IS_ROOT, "needs root")
    def test_setresuid_failure_fails_closed(self):
        # without CAP_SETUID in the bounding set, root keeps uid 0 after exec but cannot drop:
        # the launcher must stop (74) and never run the app
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        PR_CAPBSET_DROP, CAP_SETUID = 24, 7

        def no_setuid():
            if libc.prctl(PR_CAPBSET_DROP, CAP_SETUID, 0, 0, 0) != 0:
                raise OSError(ctypes.get_errno(), "PR_CAPBSET_DROP")
        self.make_home()
        try:
            r = self.run_rr("browser", preexec=no_setuid)
        except subprocess.SubprocessError as e:
            self.skipTest(f"cannot drop CAP_SETUID here: {e}")
        self.assertEqual(r.returncode, 74, r.stderr)
        self.assertIn("setresuid", r.stderr)
        self.assertFalse(os.path.exists(self.report))


# ------------------------------------------------------------------ TWRP patch 0004

class Patch0004(unittest.TestCase):
    def block(self):
        return added_lines(slurp(PATCH4), "+// runapp lends the screen")

    def test_patch_shape(self):
        text = slurp(PATCH4)
        self.assertIn("8bd48201c3ed825a0acecc0e6dcf125449ab1ec2", text)
        self.assertIn("after 0003-gui-exportvar-importvar.patch", text)
        self.assertIn("+\t\tADD_ACTION(runapp);", text)
        self.assertIn("+\tint runapp(std::string arg);", text)
        self.assertIn("+bool gui_inetrec_on_main_thread(void);", text)
        self.assertIn("+\tgui_inetrec_main_thread = pthread_self();", text)
        self.assertIn("+\t\tinit();", text)                     # input reset in processInput
        self.assertIn("+\tbool busy();", text)
        files = re.findall(r"^diff --git a/(\S+) ", text, re.M)
        self.assertEqual(files, ["gui/action.cpp", "gui/gui.cpp", "gui/objects.hpp", "gui/pages.hpp"])
        block = "// runapp lends the screen" + self.block()
        for need in ("FBIOGET_VSCREENINFO", "FBIOPUT_VSCREENINFO", "ev_exit();", "ev_init();",
                     "gui_inetrec_input_reset();", "blankTimer.resetTimerAndUnblank();", "gui_forceRender();",
                     "setsid();", "WNOWAIT", "kill(-pid, SIGKILL)", "KEY_POWER", "INETREC_APP_HOLD_MS 3000",
                     "O_NOFOLLOW", "0600", '"tw_inetrec_app_rc"', "action_thread.busy()", "TW_ACTION_BUSY"):
            self.assertIn(need, block)
        # the child gets a fixed environment and argument list, never the shell's -c
        self.assertNotIn('"-c"', block)
        self.assertIn('(char*)"PATH=/inetrec/bin:/sbin:/system/bin"', block)
        # the hunks only add lines
        self.assertEqual(re.findall(r"^-[^-]", text, re.M), [])

    @unittest.skipUnless(CXX, "g++ not installed")
    def test_harness(self):
        with tempfile.TemporaryDirectory() as d:
            base = os.path.join(d, "base")
            block = "// Internet Recovery (JKM-LX2, unofficial; device/huawei/jkm + twrp/inetrec):\n" + \
                added_lines(slurp(PATCH4), "+// runapp lends the screen")
            for a, b in (('"/dev/graphics/fb0"', 'BASE "/fb0"'), ('"/dev/fb0"', 'BASE "/fb1"'),
                         ('"/dev/input"', 'BASE "/input"'), ('"/tmp/inetrec/app.log"', 'BASE "/app.log"'),
                         ('mkdir("/tmp/inetrec", 0700)', "mkdir(BASE, 0700)"),
                         ('"/inetrec/bin/busybox"', 'BASE "/fakebusybox"'), ('"/inetrec/bin/inetrec"', 'BASE "/engine"')):
                self.assertIn(a, block)
                block = block.replace(a, b)
            self.assertNotIn("/tmp/inetrec", block)
            with open(os.path.join(d, "block.inc"), "w") as f:
                f.write(block)
            shutil.copy(os.path.join(FIX, "runapp_harness.cpp"), os.path.join(d, "h.cpp"))
            exe = os.path.join(d, "h")
            subprocess.run([CXX, "-std=c++17", "-Wall", "-Wextra", "-Werror", f'-DBASE="{base}"', "-o", exe,
                            os.path.join(d, "h.cpp"), "-lpthread"], check=True, cwd=d, capture_output=True)
            r = subprocess.run([exe], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.strip(), "ok")
            if IS_ROOT and os.access("/usr/bin/setpriv", os.X_OK):
                # an app process that escaped its process group was ended (harness step 5b)
                self.assertIn("I:escape checks ran", r.stderr)

    @unittest.skipUnless(os.environ.get("TWRP_SRC") and shutil.which("git"),
                         "set TWRP_SRC to a checkout of android_bootable_recovery at 8bd48201")
    def test_applies_after_0003(self):
        src = os.environ["TWRP_SRC"]
        with tempfile.TemporaryDirectory() as d:
            wt = os.path.join(d, "wt")
            subprocess.run(["git", "-C", src, "worktree", "add", "-q", "--detach", wt, "HEAD"], check=True)
            try:
                for p in (PATCH3, PATCH4):
                    subprocess.run(["git", "-C", wt, "apply", "--check", p], check=True)
                    subprocess.run(["git", "-C", wt, "apply", p], check=True)
                self.assertIn('#define INETREC_APP_LOG "/tmp/inetrec/app.log"', slurp(os.path.join(wt, "gui", "action.cpp")))
            finally:
                subprocess.run(["git", "-C", src, "worktree", "remove", "--force", wt], check=False)

    def test_wired_into_build_and_checks(self):
        sh = slurp(os.path.join(REPO, "scripts", "inetrec", "build-inetrec.sh"))
        self.assertIn('PATCH4="$REPO/twrp/inetrec/patches/0004-gui-runapp.patch"', sh)
        self.assertIn("MARK4='#define INETREC_APP_LOG \"/tmp/inetrec/app.log\"'", sh)
        self.assertLess(sh.index('apply "$PATCH"'), sh.index('apply "$PATCH4"'))
        self.assertIn("runapp", pack.CALLER_THREAD)
        self.assertIn("runapp", tv.ACTIONS)
        self.assertIn('#define INETREC_APP_LOG "/tmp/inetrec/app.log"', slurp(PATCH4))


# ------------------------------------------------------------------ NetSurf patches

class NetsurfPatches(unittest.TestCase):
    def test_patch_content(self):
        surf, rec = (slurp(p) for p in NS_PATCHES)
        self.assertIn("+SURFACE_HANDLER_yes += linux.c fbkit.c", surf)
        self.assertIn("libnsfb/src/surface/linux.c", surf)
        self.assertIn("NSFB_CONTROL_QUIT", surf)
        # no file: fetcher, no certificate override, http/https only, DNS servers option
        self.assertRegex(rec, r"\n-\s*ret = fetch_file_register\(\);")
        self.assertIn("CURLOPT_DNS_SERVERS", rec)
        self.assertIn('CURLOPT_PROTOCOLS_STR, "http,https"', rec)
        self.assertIn('CURLOPT_REDIR_PROTOCOLS_STR, "http,https"', rec)
        self.assertIn("NSOPTION_STRING(dns_servers, NULL)", rec)
        self.assertIn("+\th->permit_invalid_certs = false;", rec)
        self.assertIn("-\treturn h->permit_invalid_certs;", rec)
        self.assertIn('"start.html"', rec)
        for p in (surf, rec):
            self.assertEqual(pack.branding_problems(p), [])

    def test_start_page(self):
        html = slurp(os.path.join(APPS, "netsurf", "start.html"))
        self.assertIn('action="https://html.duckduckgo.com/html/"', html)
        self.assertIn('action="https://en.m.wikipedia.org/w/index.php"', html)
        self.assertNotIn("<script", html.lower())
        self.assertEqual(pack.branding_problems(html), [])

    @unittest.skipUnless(os.environ.get("NETSURF_SRC") and shutil.which("patch"),
                         "set NETSURF_SRC to an unpacked netsurf-all-3.11 tree")
    def test_patches_apply(self):
        for p in NS_PATCHES:
            subprocess.run(["patch", "-p1", "--dry-run", "-s", "-d", os.environ["NETSURF_SRC"], "-i", p], check=True)


# ------------------------------------------------------------------ the pin

class AppsLock(unittest.TestCase):
    GOOD = ("format=1\nstatus=published\nversion=1\nname=recovery-apps-v1-0123456789ab.tar.xz\n"
            f"url={PREFIX}jkm-lx2-recovery-apps/recovery-apps-v1-0123456789ab.tar.xz\n"
            f"bytes=5000000\nsha256={'ab' * 32}\nunpacked_bytes=15000000\n")

    def test_committed_lock_is_valid(self):
        pin = pack.parse_apps_lock(slurp(pack.APPS_LOCK))
        self.assertIn(pin["status"], ("published", "unpublished"))

    def test_published_lock(self):
        pin = pack.parse_apps_lock("# comment\n" + self.GOOD)
        self.assertEqual(pin["bytes"], "5000000")

    def test_bad_locks(self):
        bad = [
            self.GOOD.replace("format=1", "format=2"),
            self.GOOD.replace("status=published", "status=yes"),
            self.GOOD.replace("tahmidgaming700", "someone-else"),
            self.GOOD.replace("jkm-lx2-recovery-apps/", "ota/"),
            self.GOOD.replace("name=recovery-apps-v1-0123456789ab", "name=../x"),
            self.GOOD.replace("bytes=5000000", "bytes=99999999999"),
            self.GOOD.replace("bytes=5000000", "bytes=-1"),
            self.GOOD.replace("ab" * 32, "AB" * 32),
            self.GOOD.replace("unpacked_bytes=15000000\n", ""),
            self.GOOD + "extra=1\n",
            self.GOOD + "bytes=1\n",
            "format=1\nstatus=unpublished\nversion=1\nname=x\nurl=\nbytes=\nsha256=\nunpacked_bytes=\n",
        ]
        for text in bad:
            with self.assertRaises(SystemExit, msg=text):
                pack.parse_apps_lock(text)

    def test_engine_and_packer_agree(self):
        engine = slurp(ENGINE)
        self.assertIn('[ "$u" = "${PREFIX}jkm-lx2-recovery-apps/$n" ]', engine)
        self.assertIn(r"^recovery-apps-v[0-9]+-[0-9a-f]{12}\.tar\.xz$", engine)
        self.assertEqual(pack.APPS_URL_PREFIX, PREFIX + "jkm-lx2-recovery-apps/")
        self.assertIn("APPS_MAX_BYTES=67108864", engine)
        self.assertIn("APPS_MAX_UNPACKED=268435456", engine)


# ------------------------------------------------------------------ engine: apps_get and app

def make_bundle(entries):
    """entries: [(name, kind, data_or_target, mode)] -> tar.xz bytes (kind: file, dir, symlink, hardlink)."""
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:xz", format=tarfile.USTAR_FORMAT) as t:
        for name, kind, data, mode in entries:
            ti = tarfile.TarInfo(name)
            ti.mtime = 1767225600
            ti.mode = mode
            if kind == "dir":
                ti.type = tarfile.DIRTYPE
                t.addfile(ti)
            elif kind in ("symlink", "hardlink"):
                ti.type = tarfile.SYMTYPE if kind == "symlink" else tarfile.LNKTYPE
                ti.linkname = data
                t.addfile(ti)
            else:
                ti.size = len(data)
                t.addfile(ti, io.BytesIO(data))
    return b.getvalue()


RAPP_RUN_STUB = """#!/bin/sh
echo "rapp-run $*" >> "$REPORT.calls"
[ "$1" = --reap ] && exit 0
echo "rapp-run $*" > "$REPORT"
cat "$HOME_DIR/.netsurf/Choices" >> "$REPORT"
exit ${STUB_RC:-0}
"""

FAKE_MOUNT = """#!/bin/sh
# records its arguments; keeps $SYSROOT/proc/mounts like the kernel would
echo "mount $*" >> "$FAKE_DIR/mount.log"
[ "${FAKE_MOUNT_FAIL:-0}" = 1 ] && exit 32
M="$INETREC_SYSROOT/proc/mounts"
case "$1" in
  -t) echo "$5 $6 $2 rw,$4 0 0" >> "$M" ;;
  -o) [ "${FAKE_REMOUNT_STAYS_RW:-0}" = 1 ] && exit 0
      sed -i "s#^rapps $3 tmpfs rw,#rapps $3 tmpfs ro,#" "$M" ;;
esac
"""

FAKE_UMOUNT = """#!/bin/sh
echo "umount $*" >> "$FAKE_DIR/mount.log"
d=$1; [ "$d" = -l ] && d=$2
sed -i "\\# $d #d" "$INETREC_SYSROOT/proc/mounts"
"""


def good_entries():
    return [("root", "dir", None, 0o755), ("root/bin", "dir", None, 0o755),
            ("root/bin/rapp-run", "file", RAPP_RUN_STUB.encode(), 0o755),
            ("root/bin/netsurf-fb", "file", b"\x7fELF fake", 0o755),
            ("root/share", "dir", None, 0o755), ("root/share/netsurf", "dir", None, 0o755),
            ("root/share/netsurf/start.html", "file", b"<html></html>", 0o644),
            ("root/.recovery-apps", "dir", None, 0o755),
            ("root/.recovery-apps/version", "file", b"Recovery Apps 1 (test)\n", 0o644)]


@unittest.skipUnless(BUSYBOX and JQ, "busybox and jq needed")
class EngineApps(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="inetrec-apps-")
        t = self.tmp
        self.R, self.T, self.SD, self.F = (os.path.join(t, d) for d in ("root", "tmp", "sd", "fake"))
        self.RAPPS, self.RHOME = os.path.join(t, "rapps"), os.path.join(t, "rapps-home")
        for d in (self.R + "/bin", self.R + "/etc", self.SD + "/InternetRecovery", self.F + "/assets", self.T,
                  t + "/sys/proc"):
            os.makedirs(d)
        os.symlink(BUSYBOX, self.R + "/bin/busybox")
        os.symlink(JQ, self.R + "/bin/jq")
        with open(self.R + "/bin/curl", "w") as f:
            f.write(FAKE_CURL)
        os.chmod(self.R + "/bin/curl", 0o755)
        for name, body in (("cacert.pem", "x\n"), ("build-epoch", "0\n"), ("version", "test\n")):
            with open(self.R + "/etc/" + name, "w") as f:
                f.write(body)
        with open(self.T + "/iface", "w") as f:
            f.write("wlan0\n")
        with open(self.T + "/dns", "w") as f:
            f.write("192.0.2.53 2001:db8::53 not-an-ip 198.51.100.7 203.0.113.9\n")
        with open(t + "/sys/proc/meminfo", "w") as f:
            f.write("MemTotal: 3800000 kB\nMemAvailable: 2100000 kB\n")
        self.publish(make_bundle(good_entries()))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def publish(self, bundle, lock_sha=None, lock_bytes=None, unpacked=None):
        """Serve bundle as the release asset and pin it (or pin other values)."""
        sha = hashlib.sha256(bundle).hexdigest()
        self.name = f"recovery-apps-v1-{sha[:12]}.tar.xz"
        with open(os.path.join(self.F, "assets", self.name), "wb") as f:
            f.write(bundle)
        self.bundle = bundle
        self.lock(f"format=1\nstatus=published\nversion=1\nname={self.name}\n"
                  f"url={PREFIX}jkm-lx2-recovery-apps/{self.name}\nbytes={lock_bytes or len(bundle)}\n"
                  f"sha256={lock_sha or sha}\nunpacked_bytes={unpacked or 1000000}\n")

    def lock(self, text):
        with open(self.R + "/etc/apps.lock", "w") as f:
            f.write(text)

    def env(self, **extra):
        e = {"PATH": "/usr/bin:/bin", "INETREC_ROOT": self.R, "INETREC_TMP": self.T, "INETREC_SD": self.SD,
             "INETREC_NO_SETTIME": "1", "INETREC_NO_MOUNT": "1", "FAKE_DIR": self.F,
             "INETREC_RAPPS": self.RAPPS, "INETREC_RAPPS_HOME": self.RHOME,
             "INETREC_SYSROOT": self.tmp + "/sys", "REPORT": self.tmp + "/report", "HOME_DIR": self.RHOME}
        e.update(extra)
        return e

    def run_engine(self, *args, **extra):
        return subprocess.run([BUSYBOX, "sh", ENGINE] + list(args), env=self.env(**extra), capture_output=True,
                              text=True, timeout=120)

    def step(self, **extra):
        r = self.run_engine("run", "apps_get", **extra)
        return r, r.stdout + r.stderr

    def out(self, name):
        try:
            return slurp(f"{self.T}/vars/{name}.out").rstrip("\n")
        except FileNotFoundError:
            return None

    def assert_refused(self, r, ui, words):
        self.assertNotEqual(r.returncode, 0, ui)
        self.assertIn(words, ui)
        self.assertFalse(os.path.exists(self.T + "/apps-ok"))
        self.assertFalse(os.path.exists(os.path.join(self.RAPPS, "root")), os.listdir(self.RAPPS)
                         if os.path.isdir(self.RAPPS) else None)
        self.assertFalse(os.path.exists(os.path.join(self.RAPPS, "dl")))

    def test_states_at_boot(self):
        self.run_engine("boot")
        self.assertEqual(self.out("tw_inetrec_apps"), "get")
        self.assertRegex(self.out("tw_inetrec_apps_size"), r"^\d+ MB$")
        shutil.copy(pack.APPS_LOCK, self.R + "/etc/apps.lock")
        self.run_engine("boot")
        want = pack.parse_apps_lock(slurp(pack.APPS_LOCK))["status"]
        self.assertEqual(self.out("tw_inetrec_apps"), "get" if want == "published" else "unpublished")
        self.lock("format=1\nstatus=published\nversion=1\nname=x.tar.xz\nurl=\nbytes=1\nsha256=\nunpacked_bytes=1\n")
        self.run_engine("boot")
        self.assertEqual(self.out("tw_inetrec_apps"), "bad")

    def test_unpublished_pin_refuses(self):
        shutil.copy(pack.APPS_LOCK, self.R + "/etc/apps.lock")
        if pack.parse_apps_lock(slurp(pack.APPS_LOCK))["status"] != "unpublished":
            self.skipTest("the committed pin is published")
        r, ui = self.step()
        self.assert_refused(r, ui, "not published yet")
        self.assertEqual(self.out("tw_inetrec_apps"), "unpublished")
        self.assertFalse(os.path.exists(self.F + "/curl.log"))

    @unittest.skipUnless(os.environ.get("RECOVERY_APPS_BUNDLE"),
                         "set RECOVERY_APPS_BUNDLE to a recovery-apps-v*-*.tar.xz made by build-apps.sh")
    def test_real_bundle_is_accepted(self):
        """The bundle build-apps.sh makes (GNU tar listing, real names) passes the engine's checks."""
        path = os.environ["RECOVERY_APPS_BUNDLE"]
        with open(path, "rb") as f:
            data = f.read()
        meta = json.loads(slurp(path[: -len(".tar.xz")] + ".json"))
        self.publish(data, unpacked=meta["unpacked_bytes"])
        self.assertEqual(self.name[-len("0123456789ab.tar.xz"):], os.path.basename(path)[-len("0123456789ab.tar.xz"):])
        r, ui = self.step()
        self.assertEqual(r.returncode, 0, ui)
        self.assertIn("Verified: size", ui)
        for f in ("bin/netsurf-fb", "bin/rapp-run", "bin/fbprobe", "share/netsurf/start.html",
                  "share/fonts/DejaVuSans.ttf", "licenses/README.txt", ".recovery-apps/version"):
            self.assertTrue(os.path.isfile(os.path.join(self.RAPPS, "root", f)), f)
        self.assertEqual(self.out("tw_inetrec_apps"), "ready")

    def test_download_verify_unpack(self):
        r, ui = self.step()
        self.assertEqual(r.returncode, 0, ui)
        self.assertIn("Verified: size", ui)
        self.assertEqual(slurp(self.T + "/apps-ok").strip(), hashlib.sha256(self.bundle).hexdigest())
        self.assertEqual(slurp(self.RAPPS + "/root/.recovery-apps/version"), "Recovery Apps 1 (test)\n")
        self.assertFalse(os.path.exists(self.RAPPS + "/dl"))
        self.assertEqual(self.out("tw_inetrec_apps"), "ready")
        st = os.stat(self.RAPPS + "/root/bin/netsurf-fb")
        self.assertEqual(st.st_mode & 0o022, 0)
        log = slurp(self.F + "/curl.log")
        self.assertIn("--max-filesize", log)
        self.assertNotIn("INSECURE", log)
        # a second run finds it ready and downloads nothing
        os.remove(self.F + "/curl.log")
        r, ui = self.step()
        self.assertEqual(r.returncode, 0, ui)
        self.assertIn("ready", ui)
        self.assertFalse(os.path.exists(self.F + "/curl.log"))

    def test_bad_sha_and_bad_size_refused(self):
        self.publish(self.bundle, lock_sha="cd" * 32)
        r, ui = self.step()
        self.assert_refused(r, ui, "does not match the pin")
        self.publish(self.bundle, lock_bytes=len(self.bundle) + 1)
        r, ui = self.step()
        self.assert_refused(r, ui, "does not match the pin")

    def test_low_memory_refused(self):
        with open(self.tmp + "/sys/proc/meminfo", "w") as f:
            f.write("MemAvailable: 200000 kB\n")
        r, ui = self.step()
        self.assert_refused(r, ui, "Not enough free memory")

    def test_hostile_bundles_refused(self):
        hostile = {
            "traversal": good_entries() + [("root/../evil", "file", b"x", 0o644)],
            "outside": good_entries() + [("evil", "file", b"x", 0o644)],
            "absolute": good_entries() + [("/tmp/evil", "file", b"x", 0o644)],
            "symlink": good_entries() + [("root/bin/sh", "symlink", "/system/bin/sh", 0o777)],
            "setuid": good_entries() + [("root/bin/su", "file", b"x", 0o4755)],
            "dotdir": good_entries() + [("root/./x", "file", b"x", 0o644)],
            "oddname": good_entries() + [("root/a b", "file", b"x", 0o644)],
            "too-big": good_entries() + [("root/big", "file", b"\0" * 2000000, 0o644)],
            # busybox tar lists a hard link as a plain file "name -> target"
            "hardlink-absolute": good_entries() + [("root/share/x", "hardlink", self.tmp + "/outside", 0o644)],
            "hardlink-up": good_entries() + [("root/share/y", "hardlink", "../outside", 0o644)],
            "hardlink-inside": good_entries() + [("root/share/z", "hardlink", "root/bin/netsurf-fb", 0o644)],
        }
        outside = self.tmp + "/outside"
        with open(outside, "w") as f:
            f.write("not the bundle's\n")
        os.chmod(outside, 0o666)
        for label, entries in hostile.items():
            self.publish(make_bundle(entries))
            r, ui = self.step()
            self.assert_refused(r, ui, "Refused")
            self.assertFalse(os.path.exists(os.path.join(self.tmp, "evil")), label)
            st = os.stat(outside)
            self.assertEqual((st.st_mode & 0o777, st.st_nlink), (0o666, 1), label)
            if label.startswith("hardlink"):
                self.assertIn("holds entries it must not have", ui, label)   # the listing check
        # no version file: unpacked, then refused and removed
        self.publish(make_bundle([e for e in good_entries() if "version" not in e[0]]))
        r, ui = self.step()
        self.assert_refused(r, ui, "no version file")

    def test_microsd_copy_used_only_when_it_matches(self):
        os.remove(self.T + "/iface")                   # offline: only the microSD card can help
        sd = os.path.join(self.SD, "InternetRecovery", "recovery-apps-v1.tar.xz")
        tampered = bytearray(self.bundle)
        tampered[-20] ^= 0xFF
        with open(sd, "wb") as f:
            f.write(bytes(tampered))
        r, ui = self.step()
        self.assert_refused(r, ui, "does not match the pin; not using it")
        self.assertIn("Not connected", ui)
        with open(sd, "wb") as f:
            f.write(self.bundle)
        r, ui = self.step()
        self.assertEqual(r.returncode, 0, ui)
        self.assertIn("The microSD copy matches the pin.", ui)
        self.assertEqual(self.out("tw_inetrec_apps"), "ready")

    def fake_mounts(self):
        """Run with the mount path on: mount/umount are stubs that keep a fake /proc/mounts."""
        self.run_engine("status")                         # makes $T/bbin
        for name, body in (("mount", FAKE_MOUNT), ("umount", FAKE_UMOUNT)):
            p = os.path.join(self.T, "bbin", name)
            os.remove(p)
            with open(p, "w") as f:
                f.write(body)
            os.chmod(p, 0o755)
        open(self.tmp + "/sys/proc/mounts", "w").close()

    def test_bundle_lives_in_its_own_read_only_tmpfs(self):
        self.fake_mounts()
        r, ui = self.step(INETREC_NO_MOUNT="0")
        self.assertEqual(r.returncode, 0, ui)
        log = slurp(self.F + "/mount.log").splitlines()
        size_kb = (len(self.bundle) + 1000000) // 1024 + 8192
        self.assertEqual(log, [f"mount -t tmpfs -o size={size_kb}k,mode=0755,nosuid,nodev rapps {self.RAPPS}",
                               f"mount -o remount,ro,nosuid,nodev {self.RAPPS}"])
        self.assertIn(f"rapps {self.RAPPS} tmpfs ro,", slurp(self.tmp + "/sys/proc/mounts"))
        self.assertEqual(self.out("tw_inetrec_apps"), "ready")
        # a new download first unmounts the old area
        os.remove(self.T + "/apps-ok")
        r, ui = self.step(INETREC_NO_MOUNT="0")
        self.assertEqual(r.returncode, 0, ui)
        self.assertEqual(slurp(self.F + "/mount.log").splitlines()[2], f"umount {self.RAPPS}")

    def test_no_tmpfs_no_bundle(self):
        # without its own memory area nothing is downloaded (no fallback into /tmp)
        self.fake_mounts()
        r, ui = self.step(INETREC_NO_MOUNT="0", FAKE_MOUNT_FAIL="1")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Cannot make a memory area for the browser", ui)
        self.assertFalse(os.path.exists(self.F + "/curl.log"))
        self.assertFalse(os.path.exists(self.RAPPS))
        self.assertFalse(os.path.exists(self.T + "/apps-ok"))
        # and a remount that leaves it writable is refused
        r, ui = self.step(INETREC_NO_MOUNT="0", FAKE_REMOUNT_STAYS_RW="1")
        self.assert_refused(r, ui, "Could not make the bundle read-only")

    def fake_proc(self, pid, uid, state="S (sleeping)"):
        d = os.path.join(self.tmp, "sys", "proc", str(pid))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "status"), "w") as f:
            f.write(f"Name:\tx\nUmask:\t0022\nState:\t{state}\nTgid:\t{pid}\nPid:\t{pid}\n"
                    f"Uid:\t{uid}\t{uid}\t{uid}\t{uid}\nGid:\t{uid}\t{uid}\t{uid}\t{uid}\n")
        return d

    def test_left_over_app_processes_block_get_and_start(self):
        self.fake_proc(100, 0)
        self.fake_proc(101, 1000)
        self.fake_proc(102, 10000, "Z (zombie)")          # a zombie holds nothing
        self.fake_proc(103, 100000)                       # not the app user (no partial match)
        r, ui = self.step()
        self.assertEqual(r.returncode, 0, ui)
        r, rep = self.app("")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(slurp(self.tmp + "/report.calls"), "rapp-run browser\n")
        os.remove(self.tmp + "/report.calls")
        # a live process of uid 10000: the launcher's reaper runs; it is still there -> refused
        self.fake_proc(104, 10000)
        r, rep = self.app("")
        self.assertEqual(r.returncode, 67, r.stdout + r.stderr)
        self.assertEqual(rep, "")
        self.assertEqual(slurp(self.tmp + "/report.calls"), "rapp-run --reap\n")
        self.assertEqual(self.out("tw_inetrec_err"), "Part of the browser from before is still running. Restart the recovery.")
        os.remove(self.T + "/apps-ok")
        os.remove(self.F + "/curl.log")
        r, ui = self.step()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Part of the browser from before is still running. Restart the recovery first.", ui)
        self.assertFalse(os.path.exists(self.T + "/apps-ok"))
        self.assertFalse(os.path.exists(self.F + "/curl.log"))

    def test_app_messages_for_this_run(self):
        r, ui = self.step()
        self.assertEqual(r.returncode, 0, ui)
        os.makedirs(self.T + "/vars", exist_ok=True)
        with open(self.T + "/vars/tw_inetrec_err.out", "w") as f:
            f.write("Wi-Fi: wrong password\n")               # from an earlier step
        r, rep = self.app("")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.out("tw_inetrec_err"), "")
        for rc, words in ((72, "could not open the screen"), (74, "could not drop its root rights"),
                          (70, "not as expected"), (139, "ended by signal 11"), (3, "ended with an error (exit 3)")):
            r = self.run_engine("app", "browser", STUB_RC=str(rc))
            self.assertEqual(r.returncode, rc)
            self.assertIn(words, self.out("tw_inetrec_err"))
            self.assertIn("/tmp/inetrec/app.log", self.out("tw_inetrec_err"))

    def test_redirect_to_other_host_refused(self):
        r, ui = self.step(FAKE_HOST="evil.example.com")
        self.assert_refused(r, ui, "unexpected host")

    def app(self, query=None, helpopen=None):
        for name, value in (("tw_inetrec_query", query), ("tw_inetrec_helpopen", helpopen)):
            if value is not None:
                os.makedirs(self.T + "/vars", exist_ok=True)
                with open(self.T + "/vars/" + name, "w") as f:
                    f.write(value)
        r = self.run_engine("app", "browser")
        rep = slurp(self.tmp + "/report") if os.path.exists(self.tmp + "/report") else ""
        if os.path.exists(self.tmp + "/report"):
            os.remove(self.tmp + "/report")
        return r, rep

    def test_app_needs_the_verified_bundle(self):
        r, rep = self.app()
        self.assertEqual(r.returncode, 65, r.stdout + r.stderr)
        self.assertEqual(rep, "")
        self.assertEqual(self.out("tw_inetrec_err"), "Download the browser first.")
        self.assertEqual(self.run_engine("app", "../x").returncode, 64)
        self.assertEqual(self.run_engine("app", "shell").returncode, 64)

    def test_app_choices_dns_and_query(self):
        r, ui = self.step()
        self.assertEqual(r.returncode, 0, ui)
        r, rep = self.app("")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(rep.startswith("rapp-run browser\n"), rep)
        choices = dict(line.split(":", 1) for line in rep.splitlines()[1:])
        self.assertEqual(choices["homepage_url"], "resource:start.html")
        # DHCP name servers, addresses only, at most three
        self.assertEqual(choices["dns_servers"], "192.0.2.53,2001:db8::53,198.51.100.7")
        self.assertEqual(choices["ca_bundle"], self.R + "/etc/cacert.pem")
        self.assertEqual(choices["enable_javascript"], "0")
        self.assertEqual(choices["fb_touch"], "1")
        self.assertTrue(choices["fb_face_sans_serif"].startswith(self.RAPPS + "/root/share/fonts/"))
        st = os.stat(self.RHOME)
        self.assertEqual(st.st_mode & 0o7777, 0o700)
        if IS_ROOT:
            self.assertEqual((st.st_uid, st.st_gid), (10000, 10000))
        self.assertFalse(os.path.exists(self.T + "/vars/tw_inetrec_query"))  # consumed
        cases = {
            "https://example.org/a?b=c&d=%20": "https://example.org/a?b=c&d=%20",
            "example.org": "https://example.org",
            "en.m.wikipedia.org/wiki/Recovery": "https://en.m.wikipedia.org/wiki/Recovery",
            "how to unbrick; rm -rf": "https://html.duckduckgo.com/html/?q=how+to+unbrick%3B+rm+-rf",
            "file:///etc/passwd": "https://html.duckduckgo.com/html/?q=file%3A%2F%2F%2Fetc%2Fpasswd",
            "javascript:alert(1)": "https://html.duckduckgo.com/html/?q=javascript%3Aalert%281%29",
            "http://x y": "https://html.duckduckgo.com/html/?q=http%3A%2F%2Fx+y",
            "first\nhomepage_url:file:///x": "https://html.duckduckgo.com/html/?q=first",
            "  spaced  ": "https://html.duckduckgo.com/html/?q=spaced",
        }
        for q, want in cases.items():
            r, rep = self.app(q)
            self.assertEqual(r.returncode, 0, r.stderr)
            lines = rep.splitlines()
            self.assertEqual([x for x in lines if x.startswith("homepage_url:")], ["homepage_url:" + want], q)
            self.assertEqual(sum(1 for x in lines if ":" in x and x.split(":", 1)[0] == "homepage_url"), 1)
        # no network yet: the browser still opens (start page), without name servers
        os.remove(self.T + "/dns")
        r, rep = self.app("")
        self.assertIn("dns_servers:\n", rep)

    def test_app_help_link(self):
        # Help, Open on the website: tw_inetrec_helpopen=<id> opens that topic's page, only on the guide's site
        r, ui = self.step()
        self.assertEqual(r.returncode, 0, ui)
        rd = os.path.join(INETREC, "ramdisk", "inetrec")
        os.makedirs(self.R + "/lib", exist_ok=True)
        shutil.copy(os.path.join(rd, "lib", "guide.jq"), self.R + "/lib/guide.jq")
        shutil.copy(os.path.join(rd, "etc", "help.conf"), self.R + "/etc/help.conf")
        base = "https://tahmidgaming700.github.io/lineageos-web-hub/recovery/"
        webs = {"wifi": base + "#wifi", "html": base + "html.html", "other": "https://evil.example/x",
                "pct": base + "a%20b", "up": base + "../x", "quote": base + "a'b", "nl": base + "x\nhomepage_url:file:///"}
        g = {"format": 1, "title": "t", "updated": "2026-12-31", "web": base,
             "topics": [{"id": k, "title": k, "summary": "", "text": "x", "web": v} for k, v in webs.items()]}
        os.makedirs(self.T + "/help", exist_ok=True)
        with open(self.T + "/help/guide.json", "w") as f:
            json.dump(g, f)
        # tw_inetrec_helpopen=<id> (set only by Help's "Open on the website")
        cases = {"wifi": base + "#wifi", "html": base + "html.html", "other": base, "pct": base,
                 "up": base, "quote": base, "nl": base, "nope": base, "../x": base,
                 "wifi\nhomepage_url:file:///": base + "#wifi"}
        for hopen, want in cases.items():
            r, rep = self.app("", helpopen=hopen)
            self.assertEqual(r.returncode, 0, r.stderr)
            lines = rep.splitlines()
            self.assertEqual([x for x in lines if x.startswith("homepage_url:")], ["homepage_url:" + want], hopen)
            self.assertFalse(os.path.exists(self.T + "/vars/tw_inetrec_helpopen"))     # consumed
        # an empty helpopen (every other browser start exports it empty): the typed text as before
        r, rep = self.app("", helpopen="")
        self.assertIn("homepage_url:resource:start.html\n", rep)
        # typed text that starts with "help:" is an ordinary search, never a Help link
        r, rep = self.app("help:wifi")
        self.assertIn("homepage_url:https://html.duckduckgo.com/html/?q=help%3Awifi\n", rep)
        # no guide loaded yet: the guide's base address
        os.remove(self.T + "/help/guide.json")
        r, rep = self.app("", helpopen="wifi")
        self.assertIn("homepage_url:" + base + "\n", rep)
        # without the guide address: the start page
        os.remove(self.R + "/etc/help.conf")
        r, rep = self.app("", helpopen="wifi")
        self.assertIn("homepage_url:resource:start.html\n", rep)

    def test_steps_and_commands_registered(self):
        self.assertIn("apps_get", pack.STEPS)
        engine = slurp(ENGINE)
        self.assertIn("    apps_get) cmd_apps_get ;;", engine)
        self.assertIn('    app) shift; cmd_app "${1:-}" ;;', engine)
        self.assertIn("boot) cmd_boot; apps_status ;;", engine)
        # never runs anything from the microSD card: it is only read (cat) into RAM, then hashed
        self.assertNotRegex(engine, r'\$DLDIR/[^"]*"\s*\|\s*(sh|tar|xzcat)')


# ------------------------------------------------------------------ theme and validator

class ThemeWeb(unittest.TestCase):
    def setUp(self):
        self.xml = slurp(THEME, "rb")
        self.root = ET.fromstring(self.xml)
        self.pages = {p.get("name"): p for p in self.root.iter("page")}

    def acts(self, el):
        return [(a.get("function"), (a.text or "").strip()) for a in el.iter("action") if a.get("function")]

    def test_runapp_only_from_taps_in_the_web_pages(self):
        self.assertEqual(pack.thread_check(self.xml), [])
        users = {}
        for name, page in self.pages.items():
            for el in page.iter():
                if el.tag in ("button", "input") and ("runapp", "browser") in self.acts(el):
                    users.setdefault(name, []).append(el.tag)
        # the Help topic's "Open on the website" opens the guide's page (tw_inetrec_helpopen, made by the engine)
        self.assertEqual(users, {"inetrec_web": ["button"], "inetrec_web_go": ["input"], "inetrec_help_topic": ["button"]})
        for name in users:
            for el in self.pages[name].iter():
                if el.tag in ("button", "input") and ("runapp", "browser") in self.acts(el):
                    a = self.acts(el)
                    i = a.index(("runapp", "browser"))
                    self.assertIn(("exportvar", "tw_inetrec_query"), a[:i])
                    # every browser start sets tw_inetrec_helpopen (empty unless Help opens it)
                    self.assertIn(("exportvar", "tw_inetrec_helpopen"), a[:i])
                    self.assertEqual(a[-1], ("page", "inetrec_app_done"))
                    self.assertTrue(all(f in pack.CALLER_THREAD for f, _ in a), a)
        # the rule catches a runapp in a threaded batch, in a page-load action or of an unknown app
        bad1 = self.xml.replace(b'<action function="runapp">browser</action>',
                                b'<action function="runapp">browser</action><action function="cmd">x</action>', 1)
        bad2 = self.xml.replace(b'<action function="runapp">browser</action>', b'<action function="runapp">sh</action>', 1)
        bad3 = self.xml.replace(b'<action function="importvar">tw_inetrec_apps_size</action>\n'
                                b'\t\t\t\t\t<action function="importvar">tw_inetrec_videos</action>\n'
                                b'\t\t\t\t</actions>\n\t\t\t</action>',
                                b'<action function="importvar">tw_inetrec_apps_size</action>\n'
                                b'\t\t\t\t\t<action function="runapp">browser</action>\n'
                                b'\t\t\t\t</actions>\n\t\t\t</action>', 1)
        for bad in (bad1, bad2, bad3):
            self.assertNotEqual(bad, self.xml)
            self.assertTrue(pack.thread_check(bad))

    def test_web_page_states(self):
        web = self.pages["inetrec_web"]
        texts = {t.findtext("text"): t for t in web.iter("text")}
        self.assertIn("Download the browser first:", texts)
        self.assertIn("not published yet", texts)
        home = self.pages["main2"]
        sub = [t for t in home.iter("text") if t.findtext("text") == "Download the browser first: not published yet"]
        self.assertEqual(len(sub), 1)
        self.assertEqual(sub[0].find("condition").attrib, {"var1": "tw_inetrec_apps", "var2": "unpublished"})
        # the download button only in state "get", the open button only in state "ready"
        btns = {}
        for b in web.findall("button"):
            c = b.find("condition")
            btns.setdefault(c.get("var2") if c is not None else None, []).append(self.acts(b))
        self.assertEqual(sorted(k for k in btns if k), ["get", "ready"])
        self.assertIn(("set", "tw_filename=/inetrec/engine/apps_get.zip"), btns["get"][0])
        self.assertEqual(btns["get"][0][-1], ("page", "inetrec_step"))
        self.assertIn(("set", "tw_inetrec_next=inetrec_web"), btns["get"][0])
        self.assertTrue(any(("runapp", "browser") in a for a in btns["ready"]))
        # after the step the state is read again
        run = self.pages["inetrec_run"]
        ok = [a for a in run.findall("action") if a.find("conditions") is not None][0]
        self.assertIn(("importvar", "tw_inetrec_apps"), self.acts(ok))
        # back home only after a normal end with nothing of the app left; a refusal has its own
        # page (no stale engine message: the engine did not run)
        done = self.pages["inetrec_app_done"]
        loads = [x for x in done.findall("action") if x.find("touch") is None]
        conds = [sorted((c.get("var1"), c.get("op", "="), c.get("var2")) for c in x.iter("condition")) for x in loads]
        self.assertEqual(conds[0], [("tw_inetrec_app_left", "=", "0"), ("tw_inetrec_app_rc", "=", "0")])
        self.assertEqual(self.acts(loads[0]), [("page", "main2")])
        self.assertEqual(conds[1], [("tw_inetrec_app_rc", "=", "refused")])
        self.assertEqual(self.acts(loads[1]), [("page", "inetrec_app_refused")])
        left = [t.findtext("text") for t in done.iter("text") if t.find("condition") is not None
                and t.find("condition").attrib == {"var1": "tw_inetrec_app_left", "var2": "1"}]
        self.assertIn("Part of the app is still running.", left)
        self.assertTrue(any("Restart the recovery" in x for x in left))
        refused = self.pages["inetrec_app_refused"]
        self.assertNotIn("%tw_inetrec_err%", ET.tostring(refused, encoding="unicode"))
        # the runapp batches clear nothing the page could show stale: they import the engine's
        # message for this run, which the engine writes before it starts the app
        engine = slurp(ENGINE)
        app = engine[engine.index("cmd_app() {"):]
        self.assertLess(app.index('setout tw_inetrec_err "$what did not start.'), app.index("if ! apps_ready"))
        for n in ("inetrec_web", "inetrec_web_go", "inetrec_app_done", "inetrec_app_refused"):
            self.assertTrue(any(t.get("key") == "back" for t in self.pages[n].iter("touch")), n)
        # "damaged" only for the state bad; an empty state (start-up check not done yet) says so
        bad = [t for t in web.iter("text") if t.findtext("text") == "Its pin in this recovery (apps.lock) is damaged."]
        self.assertEqual(bad[0].find("condition").attrib, {"var1": "tw_inetrec_apps", "var2": "bad"})
        self.assertIn("Checking the browser...", texts)
        # offline: connect first (the browser takes the name servers it finds when it opens)
        hint = [t for t in web.iter("text") if (t.findtext("text") or "").startswith("Not connected: connect first")]
        self.assertEqual(len(hint), 1)
        self.assertIn(("tw_inetrec_net", "not connected"),
                      [(c.get("var1"), c.get("var2")) for c in hint[0].iter("condition")])

    def test_videos_is_its_own_row(self):
        # phase 3: the Videos row opens its page (tests/twrp/test_recovery_videos.py has the rest)
        home = self.pages["main2"]
        texts = {t.findtext("text"): t for t in home.iter("text")}
        self.assertIn("Videos", texts)
        self.assertNotIn("Coming in the next update", texts)
        self.assertEqual(self.xml.count(b'<action function="runapp">videos</action>'), 1)

    def test_validator_rules(self):
        self.assertIn("inetrec_web", tv.INETREC_PROMISED)
        self.assertEqual(tv.INETREC_APP_PAGES, {"inetrec_web", "inetrec_web_go", "inetrec_videos", "inetrec_help_topic"})
        theme = tv.Theme({"ui.xml": b'<recovery><include><xmlfile name="inetrec.xml"/></include></recovery>',
                          "splash.xml": b"<recovery/>", "inetrec.xml": self.xml})
        self.assertIn("runapp", tv.ACTIONS)
        self.assertTrue(theme is not None)

    def test_branding(self):
        for p in (THEME, ENGINE, BUILD_APPS, WORKFLOW, PATCH4, os.path.join(FBKIT, "rapp-run.c"),
                  os.path.join(FBKIT, "fbkit.c"), os.path.join(FBKIT, "fbprobe.c"), pack.APPS_LOCK):
            self.assertEqual(pack.branding_problems(slurp(p)), [], p)


# ------------------------------------------------------------------ the Recovery Apps workflow

class AppsWorkflow(unittest.TestCase):
    def setUp(self):
        self.text = slurp(WORKFLOW)

    def test_dispatch_only_and_least_privilege(self):
        self.assertRegex(self.text, r"\n  push:\n    paths:\n      - \"\.github/workflows/jkm-lx2-recovery-apps\.yml\"\n")
        m = re.search(r"\n      publish:\n((?:        .*\n)+)", self.text)
        self.assertIn("default: false", m.group(1))
        self.assertRegex(self.text, r"\npermissions:\n  contents: read\n")
        self.assertEqual(self.text.count("contents: write"), 1)
        pub = self.text[self.text.index("\n  publish:\n"):]
        self.assertIn("    needs: build\n", pub)
        self.assertIn("if: ${{ github.event_name == 'workflow_dispatch' && inputs.publish }}", pub)
        self.assertEqual(self.text.count("GH_TOKEN"), 1)
        self.assertGreater(self.text.index("GH_TOKEN"), self.text.index("\n  publish:\n"))
        self.assertEqual(self.text.count("persist-credentials: false"), self.text.count("uses: actions/checkout@"))

    def test_add_only_and_pinned_container(self):
        self.assertIn("  TAG: jkm-lx2-recovery-apps\n", self.text)
        self.assertRegex(self.text, r"ALPINE: alpine:3\.\d+@sha256:[0-9a-f]{64}\n")
        self.assertIn("publish-assets-addonly.sh", self.text)
        for forbidden in ("publish-release.sh", "gh release delete", "--clobber", "git push", "ota/",
                          "--latest=true", "delete-asset"):
            self.assertNotIn(forbidden, self.text, forbidden)
        script = slurp(ADDONLY)
        self.assertNotIn("--clobber", script)
        self.assertNotIn("delete", script.replace("WITHOUT ever replacing or deleting one", "").replace("nothing is ever deleted", ""))
        self.assertIn("refusing to replace it", script)
        self.assertIn('test "$size" -le 12582912', self.text)

    def test_build_script_pins(self):
        s = slurp(BUILD_APPS)
        for var in ("NS", "CURL", "MBEDTLS", "CARES", "ZLIB", "PNG", "JPEG", "FT", "EXPAT", "DEJAVU", "MUSL"):
            self.assertRegex(s, rf"\n{var}_SHA=[0-9a-f]{{64}}\n", var)
        self.assertIn("NS_SHA=4dea880ff3c2f698bfd62c982b259340f9abcd7f67e6c8eb2b32c61f71644b7b", s)
        self.assertIn("gpgv --status-fd 1", s)
        key = re.search(r"\nCURL_KEY=([0-9A-F]{40})\n", s).group(1)
        self.assertTrue(os.path.exists(os.path.join(REPO, "scripts", "inetrec", "keys", f"curl-{key}.asc")))
        self.assertIn("MAX_XZ=12582912", s)
        self.assertIn("--enable-ares", s)
        self.assertIn("--with-mbedtls", s)
        self.assertIn("NETSURF_USE_DUKTAPE=NO", s)
        self.assertIn("libnsfb-linux-surface.patch", s)
        self.assertIn("netsurf-recovery.patch", s)
        self.assertIn("url=https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/jkm-lx2-recovery-apps/$ID.tar.xz", s)

    def test_image_build_does_not_need_this_workflow(self):
        img = slurp(IMAGE_WORKFLOW)
        self.assertNotIn("recovery-apps-", img.replace("jkm-lx2-recovery-apps.yml", ""))
        self.assertIn("pack_inetrec.py apps-lock --fetch", img)
        self.assertIn("test_recovery_apps.py", img)


if __name__ == "__main__":
    unittest.main()
