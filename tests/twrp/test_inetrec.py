"""Tests for Internet Recovery (twrp/inetrec, scripts/inetrec).

  python3 -m unittest discover -s tests/twrp -p 'test_inetrec.py' -v

Engine tests run twrp/inetrec/ramdisk/inetrec/bin/inetrec under the host's busybox with a fake
curl (no network): a fake root, fake microSD card and fake partitions in a temporary dir.
They need `busybox` and `jq` on PATH (skipped otherwise); the patch test needs g++.
"""
import gzip
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import textwrap
import unittest
import xml.etree.ElementTree as ET
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
INETREC = os.path.join(REPO, "twrp", "inetrec")
ENGINE = os.path.join(INETREC, "ramdisk", "inetrec", "bin", "inetrec")
BUILDS_JQ = os.path.join(INETREC, "ramdisk", "inetrec", "lib", "builds.jq")
THEME = os.path.join(INETREC, "theme", "inetrec.xml")
PATCH = os.path.join(INETREC, "patches", "0003-gui-exportvar-importvar.patch")
WORKFLOW = os.path.join(REPO, ".github", "workflows", "jkm-lx2-internet-recovery.yml")
FIX = os.path.join(HERE, "fixtures", "inetrec")
PREFIX = "https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/"
MANIFESTS = ("pixel-experience-jkm-lx2.json", "experience-ui-11-jkm-lx2.json", "experience-ui-12-jkm-lx2.json")
BUSYBOX = shutil.which("busybox")
JQ = shutil.which("jq")


def slurp(path, mode="r"):
    with open(path, mode) as f:
        return f.read()


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pack = load(os.path.join(REPO, "scripts", "inetrec", "pack_inetrec.py"), "pack_inetrec")
tv = load(os.path.join(REPO, "scripts", "twrp", "twres_validate.py"), "twres_validate")
ASSETS = os.path.join(INETREC, "theme", "assets.json")
DOC = os.path.join(REPO, "docs", "releases", "jkm-lx2-internet-recovery.md")


def jq_rows(manifest_text, src="m.json"):
    r = subprocess.run([JQ, "-r", "-f", BUILDS_JQ, "--arg", "src", src, "--arg", "prefix", PREFIX,
                        "--arg", "device", "jkm-lx2"], input=manifest_text, capture_output=True, text=True,
                       check=True)
    return [line.split("\t") for line in r.stdout.splitlines()]


# ------------------------------------------------------------------ manifest program

@unittest.skipUnless(JQ, "jq not installed")
class BuildsJq(unittest.TestCase):
    def test_published_manifests(self):
        rows = {}
        for m in MANIFESTS:
            with open(os.path.join(FIX, m)) as f:
                for r in jq_rows(f.read(), m):
                    self.assertNotEqual(r[0], "#ERR", r)
                    self.assertEqual(len(r), 19, r)
                    self.assertTrue(all(x != "" for x in r), r)
                    rows[(m, r[2], r[3])] = r
        pe = [r for (m, _c, _t), r in rows.items() if m == MANIFESTS[0]]
        self.assertGreaterEqual(len(pe), 3)
        for r in rows.values():
            self.assertTrue(r[7].startswith(PREFIX) and r[7].endswith(".zip"))
            self.assertRegex(r[6], r"^[0-9a-f]{64}$")
            self.assertEqual(r[0], r[6])
            self.assertEqual(r[12], "ok")
            self.assertIn(r[8], ("keep", "erase", "unknown"))
        pe121 = next(r for r in pe if r[3] == "Pixel Experience 12.1")
        self.assertEqual((pe121[8], pe121[11], pe121[9]), ("erase", "1", "28,30,32"))
        self.assertEqual((pe121[17], pe121[18]), ("no", "32"))
        # every published build says boot_tested false today; the field is passed on, not dropped
        self.assertTrue(all(r[17] in ("yes", "no") for r in rows.values()))
        for m in MANIFESTS[1:]:
            self.assertTrue(all(r[8] == "unknown" for (mm, _c, _t), r in rows.items() if mm == m))

    def manifest(self, **over):
        b = dict(version="Test OS 1", android_version="13", date="2026-12-01", data="keep",
                 url=PREFIX + "tag-1/Test-OS-1.zip", size=1234, sha256="ab" * 32, changelog="Fine.",
                 requires={"from_sdk": [33]})
        b.update(over)
        return json.dumps({"schema_version": 2, "device": "jkm-lx2", "channels": {"stable": [b]}})

    def test_refusals(self):
        bad_entries = {
            "other repo": dict(url="https://github.com/someone/else/releases/download/t/x.zip"),
            "not a zip": dict(url=PREFIX + "t/x.img"),
            "dot dot": dict(url=PREFIX + "../x/evil.zip"),
            "query": dict(url=PREFIX + "t/x.zip?a=b"),
            "deep path": dict(url=PREFIX + "t/u/x.zip"),
            "upper sha": dict(sha256="AB" * 32),
            "short sha": dict(sha256="ab" * 31),
            "size string": dict(size="1234"),
            "size zero": dict(size=0),
            "size float": dict(size=12.5),
            "size huge": dict(size=9 * 2 ** 30),
        }
        for why, over in bad_entries.items():
            rows = jq_rows(self.manifest(**over))
            self.assertEqual(len(rows), 1, why)
            self.assertEqual(rows[0][0], "#ERR", why)
        refuse = {
            "unknown requirement": dict(requires={"from_sdk": [33], "bootloader": "x"}),
            "from_sdk text": dict(requires={"from_sdk": "33"}),
            "data missing": dict(data=None),
            "data other": dict(data="wipe"),
            "extra_flash text": dict(extra_flash="vbmeta"),
            "self_erasing text": dict(self_erasing="yes"),
        }
        for why, over in refuse.items():
            rows = jq_rows(self.manifest(**over))
            self.assertEqual(rows[0][12], "refuse", why)
            self.assertNotEqual(rows[0][13], "-", why)
        for doc, why in (({"schema_version": 2, "device": "jkm-lx1", "channels": {}}, "device"),
                         ({"schema_version": 3, "device": "jkm-lx2", "channels": {}}, "schema"),
                         ([1, 2], "not an object")):
            rows = jq_rows(json.dumps(doc))
            self.assertEqual(rows[0][0], "#ERR", why)

    def test_text_is_sanitised(self):
        rows = jq_rows(self.manifest(changelog="a\tb\nc\r%tw_x% {@lang}", version="V\t1",
                                     extra_flash=["step\none", "two"]))
        r = rows[0]
        self.assertEqual(len(r), 19)
        self.assertNotIn("%", r[14])
        self.assertNotIn("{@", r[14])
        self.assertEqual(r[3], "V 1")
        self.assertEqual(r[15], "step one | two")
        long = jq_rows(self.manifest(changelog="é" * 5000))[0][14]
        self.assertLessEqual(len(long.encode()), 3900)
        self.assertTrue(long.endswith("..."))


# ------------------------------------------------------------------ engine

FAKE_CURL = r'''#!/bin/sh
# fake curl for the Internet Recovery tests: no network, files from $FAKE_DIR
echo "curl $*" >> "$FAKE_DIR/curl.log"
out=""; fmt=""; resume=0; head=0; url=""; proto=""
while [ $# -gt 0 ]; do
  case "$1" in
    -k|--insecure) echo "INSECURE" >> "$FAKE_DIR/curl.log"; exit 99 ;;
    -o) out=$2; shift ;;
    -w) fmt=$2; shift ;;
    -C) resume=1; shift ;;
    -I) head=1 ;;
    --proto) proto=$2; shift ;;
    --proto-redir|--cacert|-A|--connect-timeout|--dns-servers|--dns-interface|--max-redirs|--max-time|--max-filesize|--speed-limit|--speed-time) shift ;;
    -*) ;;
    *) url=$1 ;;
  esac
  shift
done
if [ "$head" = 1 ]; then [ -n "${FAKE_DATE:-}" ] && printf 'HTTP/1.1 301\r\nDate: %s\r\n\r\n' "$FAKE_DATE"; exit 0; fi
[ "$proto" = "=https" ] || { echo "NOT HTTPS ONLY" >> "$FAKE_DIR/curl.log"; exit 98; }
case "$url" in
  https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/*)
    [ -f "$FAKE_DIR/manifests/${url##*/}" ] || { printf '404 '; exit 0; }
    printf '302 https://%s/dlm/%s' "${FAKE_MHOST:-release-assets.githubusercontent.com}" "${url##*/}"; exit 0 ;;
  https://*/dlm/*)
    echo "$url" >> "$FAKE_DIR/manifest-hosts.log"
    cat "$FAKE_DIR/manifests/${url##*/}" > "$out"; exit 0 ;;
  https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/*)
    name=${url##*/}
    if [ ! -f "$FAKE_DIR/assets/$name" ]; then printf '404 ' ; exit 0; fi
    printf '%s https://%s/dl/%s' "${FAKE_CODE:-302}" "${FAKE_HOST:-release-assets.githubusercontent.com}" "$name"; exit 0 ;;
  https://*/dl/*)
    src="$FAKE_DIR/assets/${url##*/}"
    if [ "$resume" = 1 ] && [ -n "${FAKE_NO_RESUME:-}" ]; then exit 33; fi
    have=0; [ "$resume" = 1 ] && [ -f "$out" ] && have=$(wc -c < "$out")
    if [ -n "${FAKE_CORRUPT:-}" ]; then
      { head -c 100 "$src"; printf 'X'; tail -c +102 "$src"; } > "$FAKE_DIR/served"
    else
      cp "$src" "$FAKE_DIR/served"
    fi
    if [ -n "${FAKE_CUT:-}" ] && [ ! -f "$FAKE_DIR/cut-done" ]; then
      : > "$FAKE_DIR/cut-done"
      head -c "$FAKE_CUT" "$FAKE_DIR/served" > "$out"; exit 18
    fi
    if [ "$resume" = 1 ]; then tail -c +$((have + 1)) "$FAKE_DIR/served" >> "$out"; else cat "$FAKE_DIR/served" > "$out"; fi
    exit 0 ;;
esac
exit 6
'''


FAKE_WPA_PASSPHRASE = """#!/usr/bin/env python3
# fake wpa_passphrase: the real PBKDF2, the real output format, password from argv only
import hashlib, sys
ssid, pw = sys.argv[1].encode("utf-8", "surrogateescape"), sys.argv[2].encode("utf-8", "surrogateescape")
if not 8 <= len(pw) <= 63:
    print("Passphrase must be 8..63 characters"); sys.exit(1)
print("network={"); print("\\tssid=\\"%s\\"" % sys.argv[1]); print("\\t#psk=\\"%s\\"" % sys.argv[2])
print("\\tpsk=" + hashlib.pbkdf2_hmac("sha1", pw, ssid, 4096, 32).hex()); print("}")
"""


FAKE_WPA_SUPPLICANT = r'''#!/bin/sh
# fake wpa_supplicant: models the start-up results of the real one (2.11, -B: exits non-zero
# when the driver setup fails, before it detaches); no radio, nothing else
echo "wpa_supplicant $*" >> "$FAKE_DIR/wpa.calls"
[ -e "/proc/$$/fd/43" ] && echo "outfd open" >> "$FAKE_DIR/wpa.calls"
log=/dev/null; pid=/dev/null; conf=""
while [ $# -gt 0 ]; do
  case "$1" in -f) log=$2; shift ;; -P) pid=$2; shift ;; -c) conf=$2; shift ;; esac
  shift
done
ctrl=$(sed -n 's/^ctrl_interface=DIR=//p' "$conf")
mode=${FAKE_WPA:-ok}
if [ -f "$FAKE_DIR/wpa.tried" ] && [ -n "${FAKE_WPA2:-}" ]; then mode=$FAKE_WPA2; fi
: > "$FAKE_DIR/wpa.tried"
if [ -e "$ctrl/wlan0" ]; then
  echo "ctrl_iface exists and seems to be in use - cannot override it" >> "$log"; exit 255
fi
case $mode in
  ok) mkdir -p "$ctrl"; : > "$ctrl/wlan0"; echo 4242 > "$pid"; : > "$FAKE_DIR/wpa.running"; exit 0 ;;
  noup) printf "nl80211: Could not set interface 'wlan0' UP\nwlan0: Failed to initialize driver interface\n" >> "$log"
        exit 255 ;;
  early) echo "Failed to open config file '/nope', error: No such file or directory" >&2; exit 255 ;;
  badpsk) printf "Line 6: failed to parse psk '\"sekrit\tpw\"'.\nLine 6: Invalid passphrase length 3 (expected: 8..63) '\"sekritB\"'.\n\tpsk=\"sekritC\"\nFailed to read or parse configuration '%s'.\n" "$conf" >> "$log"
          exit 255 ;;
  silent) exit 0 ;;
esac
exit 1
'''

FAKE_WPA_CLI = r'''#!/bin/sh
# fake wpa_cli: wpa_cli -p DIR -i wlan0 <command...>
while [ $# -gt 0 ]; do case "$1" in -p|-i) shift 2 ;; *) break ;; esac; done
case "$1" in
  ping) if [ -f "$FAKE_DIR/wpa.running" ]; then echo PONG; exit 0; fi
        echo "Failed to connect to non-global ctrl_ifname: wlan0  error: No such file or directory"; exit 255 ;;
  scan_results) printf 'bssid / frequency / signal level / flags / ssid\n02:00:00:00:00:01\t2412\t-40\t[WPA2-PSK-CCMP][ESS]\tHome\n' ;;
  log_level) echo "log_level $2" >> "$FAKE_DIR/wpa.calls"; echo OK ;;
  *) echo OK ;;
esac
'''

FAKE_IP = r'''#!/bin/sh
echo "ip $*" >> "$FAKE_DIR/ip.calls"
if [ "$*" = "link set wlan0 up" ] && [ -n "${FAKE_IP_UP_ERR:-}" ]; then
  echo "ip: SIOCSIFFLAGS: $FAKE_IP_UP_ERR" >&2; exit 1
fi
exit 0
'''

FAKE_MOUNT = r'''#!/bin/sh
# fake mount: "mounts" $FAKE_DIR/vendorpart (a copy) for .../vendor, refuses everything else
echo "mount $*" >> "$FAKE_DIR/mount.calls"
for a; do dir=$a; done
case "$*" in
  */vendor" "*) [ -d "$FAKE_DIR/vendorpart" ] || exit 32; cp -R "$FAKE_DIR/vendorpart/." "$dir/"; exit 0 ;;
esac
exit 32
'''

FAKE_UMOUNT = r'''#!/bin/sh
echo "umount $*" >> "$FAKE_DIR/mount.calls"
rm -rf "$1"/*
'''

FAKE_DMESG = r'''#!/bin/sh
cat "$FAKE_DIR/dmesg.txt" 2>/dev/null
'''

WIFI_CFG = ("@WiFi patch info\nPARA_VERSION=Hi1102V100;      \n"
            "ADDR_FILE_FILES=1,0x70000,/vendor/firmware/cr4_asic.bin;      \n"
            "@ADDR_FILE_FILES=1,0x1,/vendor/firmware/commented_out.bin;\nQUIT;\n")
BFGX_CFG = ("PARA_VERSION=Hi1102V100;\nADDR_FILE_FILES=1,0x70000,/vendor/firmware/cr4_asic.bin;\n"
            "ADDR_FILE_FILES=1,0x300E4000,/vendor/firmware/CPU_RAM_SCHED.bin;\nQUIT;\n")


def make_zip(payload_size=300000, extra=b""):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_STORED) as z:
        z.writestr("META-INF/com/google/android/update-binary", "#!/sbin/sh\necho test\n")
        z.writestr("payload.bin", os.urandom(payload_size) + extra)
    return b.getvalue()


@unittest.skipUnless(BUSYBOX and JQ, "busybox and jq needed")
class Engine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="inetrec-test-")
        t = self.tmp
        self.R, self.T, self.SD, self.BY, self.F = (os.path.join(t, d) for d in ("root", "tmp", "sd", "byname", "fake"))
        for d in (self.R + "/bin", self.R + "/etc", self.R + "/lib", self.SD, self.BY, self.F + "/manifests",
                  self.F + "/assets"):
            os.makedirs(d)
        os.symlink(BUSYBOX, self.R + "/bin/busybox")
        os.symlink(JQ, self.R + "/bin/jq")
        shutil.copy(BUILDS_JQ, self.R + "/lib/builds.jq")
        with open(self.R + "/bin/curl", "w") as f:
            f.write(FAKE_CURL)
        os.chmod(self.R + "/bin/curl", 0o755)
        for name, body in (("cacert.pem", "x\n"), ("build-epoch", "0\n"), ("version", "test\n")):
            with open(self.R + "/etc/" + name, "w") as f:
                f.write(body)
        self.zip, self.zip2 = make_zip(), make_zip(extra=b"2")
        self.sha, self.sha2 = hashlib.sha256(self.zip).hexdigest(), hashlib.sha256(self.zip2).hexdigest()
        for name, body in (("Test-OS-1.zip", self.zip), ("Test-OS-2.zip", self.zip2)):
            with open(self.F + "/assets/" + name, "wb") as f:
                f.write(body)
        self.manifest_entries = [
            dict(version="Test OS keep", android_version="13", date="2026-12-01", data="keep",
                 url=PREFIX + "tag-1/Test-OS-1.zip", size=len(self.zip), sha256=self.sha, changelog="Keeps.",
                 requires={"from_sdk": [33], "experience_ui": False}, extra_flash=["Flash vbmeta later."]),
            dict(version="Test OS erase", android_version="13", date="2026-12-02", data="erase",
                 url=PREFIX + "tag-2/Test-OS-2.zip", size=len(self.zip2), sha256=self.sha2, changelog="Erases."),
            dict(version="Test OS gone", android_version="13", date="2026-12-03", data="keep",
                 url=PREFIX + "tag-3/Missing.zip", size=10, sha256="cd" * 32, requires={"from_sdk": [33]}),
            dict(version="Test OS odd", data="keep", url=PREFIX + "tag-4/Odd.zip", size=10, sha256="ef" * 32,
                 requires={"bootloader": "x"}),
        ]
        self.write_manifest()
        os.makedirs(self.T + "/sys/system")
        self.set_system(sdk=33, exp=False)
        os.makedirs(self.T, exist_ok=True)
        with open(self.T + "/iface", "w") as f:
            f.write("wlan0\n")
        with open(self.T + "/dns", "w") as f:
            f.write("192.0.2.53\n")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_manifest(self):
        with open(self.F + "/manifests/pixel-experience-jkm-lx2.json", "w") as f:
            json.dump({"schema_version": 2, "device": "jkm-lx2", "channels": {"stable": self.manifest_entries}}, f)

    def set_system(self, sdk, exp):
        with open(self.T + "/sys/system/build.prop", "w") as f:
            f.write(f"ro.build.version.sdk={sdk}\n" + ("ro.experience.version=2.0\n" if exp else ""))

    def env(self, **extra):
        e = {"PATH": "/usr/bin:/bin", "INETREC_ROOT": self.R, "INETREC_TMP": self.T, "INETREC_SD": self.SD,
             "INETREC_BYNAME": self.BY, "INETREC_NO_SETTIME": "1", "INETREC_NO_MOUNT": "1", "FAKE_DIR": self.F}
        e.update(extra)
        return e

    def run_engine(self, *args, outfd=False, **extra):
        cmd = [BUSYBOX, "sh", ENGINE] + list(args)
        if not outfd:
            return subprocess.run(cmd, env=self.env(**extra), capture_output=True, text=True, timeout=120), ""
        path = os.path.join(self.tmp, "outfd.txt")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.dup2(fd, 43)
        os.close(fd)
        try:
            r = subprocess.run([BUSYBOX, "sh", ENGINE, "zip", args[0], "43", "/inetrec/engine/x.zip"],
                               env=self.env(**extra), capture_output=True, text=True, timeout=120, pass_fds=(43,))
        finally:
            os.close(43)
        with open(path) as f:
            return r, f.read()

    def var(self, name, value):
        os.makedirs(self.T + "/vars", mode=0o700, exist_ok=True)
        with open(f"{self.T}/vars/{name}", "w") as f:
            f.write(value)

    def out(self, name):
        try:
            with open(f"{self.T}/vars/{name}.out") as f:
                return f.read().rstrip("\n")
        except FileNotFoundError:
            return None

    def fetch_and_pick(self, idx):
        r, ui = self.run_engine("fetch", outfd=True)
        self.assertEqual(r.returncode, 0, r.stderr + ui)
        labels = sorted(os.listdir(self.T + "/ui/builds"))
        pick = next(x for x in labels if x.startswith(f"{idx:02d}  "))
        self.var("tw_inetrec_buildsel", self.T + "/ui/builds/" + pick)
        r, _ = self.run_engine("pick-build")
        self.assertEqual(r.returncode, 0, r.stderr)
        return labels

    def download(self, confirm="", **extra):
        self.var("tw_inetrec_confirm", confirm)
        return self.run_engine("download", outfd=True, **extra)

    # -- build list
    def test_fetch_lists_builds_with_modes(self):
        labels = self.fetch_and_pick(1)
        self.assertEqual(len(labels), 4)  # the refused ("odd") build is listed too, as not supported
        self.assertTrue(any("not supported" in x for x in labels))
        rows = [line.split("\t") for line in slurp(self.T + "/builds.tsv").splitlines()]
        modes = {r[6]: r[1] for r in rows}
        self.assertEqual(modes["Test OS keep"], "keep")
        self.assertEqual(modes["Test OS erase"], "format")
        self.assertEqual(modes["Test OS odd"], "refuse")
        self.assertEqual(self.out("tw_inetrec_mode"), "keep")
        self.assertIn("Flash vbmeta later.", self.out("tw_inetrec_extra"))
        for lab in labels:
            self.assertRegex(lab, r"^[A-Za-z0-9 ._()+,:-]+$")
        log = slurp(self.F + "/curl.log")
        self.assertNotIn("INSECURE", log)
        self.assertIn("--cacert", log)

    def test_mode_depends_on_installed_system(self):
        self.set_system(sdk=30, exp=False)
        self.fetch_and_pick(1)
        self.assertEqual(self.out("tw_inetrec_mode"), "format")
        self.assertIn("SDK 33", self.out("tw_inetrec_compat"))
        self.set_system(sdk=33, exp=True)
        self.fetch_and_pick(1)
        self.assertEqual(self.out("tw_inetrec_mode"), "format")
        os.remove(self.T + "/sys/system/build.prop")
        self.fetch_and_pick(1)
        self.assertEqual(self.out("tw_inetrec_mode"), "format")

    def test_failed_pick_leaves_nothing_behind(self):
        self.fetch_and_pick(1)
        self.var("tw_inetrec_buildsel", self.T + "/ui/builds/zz-not-a-build")
        r, _ = self.run_engine("pick-build")
        self.assertNotEqual(r.returncode, 0)
        self.assertIsNone(self.out("tw_inetrec_mode"))
        self.assertIsNone(self.out("tw_inetrec_title"))
        self.assertFalse(os.path.exists(self.T + "/picked"))
        r, ui = self.download()
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(self.SD + "/InternetRecovery/Test-OS-1.zip"))

    # -- download + verification
    def test_download_keep_verifies_and_installs_nothing(self):
        self.fetch_and_pick(1)
        r, ui = self.download()
        self.assertEqual(r.returncode, 0, ui)
        target = self.SD + "/InternetRecovery/Test-OS-1.zip"
        self.assertEqual(slurp(target, "rb"), self.zip)
        self.assertEqual(slurp(target + ".sha256"), f"{self.sha}  Test-OS-1.zip\n")
        self.assertEqual(self.out("tw_inetrec_target"), target)
        self.assertEqual(self.out("tw_inetrec_needformat"), "0")
        self.assertEqual([f for f in os.listdir(self.SD + "/InternetRecovery") if f.endswith(".part")], [])
        for line in ui.splitlines():
            self.assertRegex(line, r"^(ui_print( .*)?|progress [0-9.]+ [0-9]+|set_progress [0-9.]+)$")
        self.assertIn("Verified: size", ui)
        # verify step (first zip of the install batch) passes and keeps the file
        self.var("tw_inetrec_target", target)
        r, ui = self.run_engine("verify", outfd=True)
        self.assertEqual(r.returncode, 0, ui)
        self.assertTrue(os.path.exists(target))
        # a second download of the same build re-checks the file instead of downloading again
        n = slurp(self.F + "/curl.log").count("/dl/")
        self.var("tw_inetrec_confirm", "")
        r, ui = self.download()
        self.assertEqual(r.returncode, 0, ui)
        self.assertIn("Already downloaded and verified", ui)
        self.assertEqual(slurp(self.F + "/curl.log").count("/dl/"), n)

    def test_checksum_mismatch_deletes_and_refuses(self):
        self.fetch_and_pick(1)
        r, ui = self.download(FAKE_CORRUPT="1")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("checksum mismatch", self.out("tw_inetrec_err"))
        self.assertEqual(os.listdir(self.SD + "/InternetRecovery"), [])
        self.assertEqual(self.out("tw_inetrec_target"), "")

    def test_resume_after_interruption(self):
        self.fetch_and_pick(1)
        r, ui = self.download(FAKE_CUT="100000")
        self.assertEqual(r.returncode, 0, ui)
        self.assertIn("Resuming at", ui)
        self.assertEqual(slurp(self.SD + "/InternetRecovery/Test-OS-1.zip", "rb"), self.zip)
        self.assertRegex(slurp(self.F + "/curl.log"), r"-C - ")

    def test_server_without_resume_restarts(self):
        self.fetch_and_pick(1)
        r, ui = self.download(FAKE_CUT="100000", FAKE_NO_RESUME="1")
        self.assertEqual(r.returncode, 0, ui)
        self.assertIn("starting over", ui)
        self.assertEqual(slurp(self.SD + "/InternetRecovery/Test-OS-1.zip", "rb"), self.zip)

    def test_redirect_to_other_host_refused(self):
        self.fetch_and_pick(1)
        r, ui = self.download(FAKE_HOST="evil.example.com")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unexpected host", self.out("tw_inetrec_err"))
        self.assertNotIn("evil.example.com/dl", slurp(self.F + "/curl.log"))
        self.assertEqual([f for f in os.listdir(self.SD + "/InternetRecovery") if f.endswith(".zip")], [])

    def test_missing_file_404(self):
        labels = self.fetch_and_pick(1)
        gone = next(x for x in labels if "gone" in x)
        self.var("tw_inetrec_buildsel", self.T + "/ui/builds/" + gone)
        self.run_engine("pick-build")
        r, ui = self.download()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("404", self.out("tw_inetrec_err"))

    def test_erase_needs_typed_confirmation(self):
        labels = self.fetch_and_pick(1)
        erase = next(x for x in labels if "erase" in x)
        self.var("tw_inetrec_buildsel", self.T + "/ui/builds/" + erase)
        self.run_engine("pick-build")
        self.assertEqual(self.out("tw_inetrec_mode"), "format")
        for word in ("", "erase", "ERASED", "KERNEL"):
            r, _ = self.download(confirm=word)
            self.assertNotEqual(r.returncode, 0, word)
            self.assertIn("Type ERASE", self.out("tw_inetrec_err"))
            self.assertFalse(os.path.exists(self.SD + "/InternetRecovery/Test-OS-2.zip"))
        r, ui = self.download(confirm="ERASE")
        self.assertEqual(r.returncode, 0, ui)
        self.assertEqual(self.out("tw_inetrec_needformat"), "1")
        self.assertFalse(os.path.exists(f"{self.T}/vars/tw_inetrec_confirm"))

    def test_refused_build_cannot_be_downloaded(self):
        labels = self.fetch_and_pick(1)
        odd = next(x for x in labels if "odd" in x)
        self.var("tw_inetrec_buildsel", self.T + "/ui/builds/" + odd)
        self.run_engine("pick-build")
        self.assertEqual(self.out("tw_inetrec_mode"), "refuse")
        r, _ = self.download(confirm="ERASE")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("cannot be installed", self.out("tw_inetrec_err"))

    def test_verify_refuses_changed_or_other_file(self):
        self.fetch_and_pick(1)
        r, ui = self.download()
        self.assertEqual(r.returncode, 0, ui)
        target = self.SD + "/InternetRecovery/Test-OS-1.zip"
        for queued in (self.SD + "/other.zip", ""):
            self.var("tw_inetrec_target", queued)
            r, _ = self.run_engine("verify", outfd=True)
            self.assertNotEqual(r.returncode, 0, queued)
            self.assertIn("not the verified download", self.out("tw_inetrec_err"))
        # an empty exported variable (TWRP would skip an empty queued zip) is refused too
        os.remove(self.T + "/vars/tw_inetrec_target")
        r, _ = self.run_engine("verify", outfd=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue(os.path.exists(target))
        with open(target + ".sha2", "w") as f:
            f.write("0" * 64)
        with open(target, "r+b") as f:
            f.seek(200)
            f.write(b"Z")
        self.var("tw_inetrec_target", target)
        r, _ = self.run_engine("verify", outfd=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("changed on the microSD card", self.out("tw_inetrec_err"))
        self.assertFalse(os.path.exists(target))
        self.assertFalse(os.path.exists(target + ".sha2"))

    def test_manifest_redirect_host_is_pinned(self):
        r, ui = self.run_engine("fetch", outfd=True, FAKE_MHOST="evil.example.com")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unexpected host", ui)
        self.assertFalse(os.path.exists(self.F + "/manifest-hosts.log"))
        self.fetch_and_pick(1)
        self.assertIn("https://release-assets.githubusercontent.com/dlm/", slurp(self.F + "/manifest-hosts.log"))
        self.assertNotRegex(slurp(self.F + "/curl.log"), r"(^| )-L( |$)")

    def test_details_show_boot_tested(self):
        self.manifest_entries[0]["boot_tested"] = False
        self.manifest_entries[1]["boot_tested"] = True
        self.write_manifest()
        self.fetch_and_pick(1)
        self.assertIn("NOT BOOT-TESTED", self.out("tw_inetrec_tested"))
        self.fetch_and_pick(2)
        self.assertIn("Boot-tested: yes", self.out("tw_inetrec_tested"))
        self.fetch_and_pick(3)
        self.assertIn("unknown", self.out("tw_inetrec_tested"))

    def test_at_most_99_builds_and_strict_index(self):
        base = self.manifest_entries[0]
        self.manifest_entries = [dict(base, version=f"Bulk {i}", url=PREFIX + f"t{i}/B{i}.zip",
                                      sha256=hashlib.sha256(b"%d" % i).hexdigest()) for i in range(105)]
        self.write_manifest()
        r, ui = self.run_engine("fetch", outfd=True)
        self.assertEqual(r.returncode, 0, ui)
        self.assertIn("only the first 99 are shown", ui)
        labels = sorted(os.listdir(self.T + "/ui/builds"))
        self.assertEqual(len(labels), 99)
        self.assertTrue(labels[-1].startswith("99  "))
        for bad in ("100  x", "1  x", "ab  x", "01x"):
            self.var("tw_inetrec_buildsel", self.T + "/ui/builds/" + bad)
            r, _ = self.run_engine("pick-build")
            self.assertNotEqual(r.returncode, 0, bad)
            self.assertIsNone(self.out("tw_inetrec_title"))

    def test_kernel_and_from_sdk_warnings(self):
        e = self.manifest_entries[1]          # data erase, no requirements
        e.update(sdk=32, requires={"from_sdk": [28, 30, 32]})
        self.write_manifest()
        self.set_system(sdk=34, exp=False)
        with open(self.BY + "/kernel", "wb") as f:
            f.write(b"\x01" * 4096)          # not the stock kernel (PixelOS 14 replaced it)
        self.fetch_and_pick(2)
        compat = self.out("tw_inetrec_compat")
        self.assertEqual(self.out("tw_inetrec_mode"), "format")
        self.assertIn("ERASES THE PHONE", compat)
        self.assertIn("Repair kernel", compat)
        self.assertIn("only from SDK 28,30,32", compat)
        os.remove(self.BY + "/kernel")
        self.fetch_and_pick(2)
        self.assertNotIn("Repair kernel", self.out("tw_inetrec_compat"))

    def test_no_connection(self):
        os.remove(self.T + "/dns")
        r, _ = self.run_engine("fetch", outfd=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Connect to the internet", self.out("tw_inetrec_err"))

    # -- other steps
    def test_boot_clears_only_boot_erecovery(self):
        for cmd, cleared in ((b"boot-erecovery", True), (b"boot-recovery", False), (b"boot-erecoveryX", False)):
            misc = cmd + b"\0" * (32 - len(cmd)) + b"recovery\n--x" + b"\0" * 64
            with open(self.BY + "/misc", "wb") as f:
                f.write(misc)
            r, _ = self.run_engine("boot")
            self.assertEqual(r.returncode, 0)
            got = slurp(self.BY + "/misc", "rb")
            self.assertEqual(len(got), len(misc))
            self.assertEqual(got[32:], misc[32:])
            self.assertEqual(got[:32], b"\0" * 32 if cleared else misc[:32], cmd)

    def test_kernel_needs_confirmation_and_stock_kernel(self):
        with open(self.BY + "/kernel", "wb") as f:
            f.write(b"K" * 4096)
        with open(self.BY + "/erecovery_kernel", "wb") as f:
            f.write(b"not stock" * 100)
        r, _ = self.run_engine("kernel", outfd=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Type KERNEL", self.out("tw_inetrec_err"))
        self.var("tw_inetrec_confirm", "KERNEL")
        r, _ = self.run_engine("kernel", outfd=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("No stock kernel", self.out("tw_inetrec_err"))
        self.assertEqual(slurp(self.BY + "/kernel", "rb"), b"K" * 4096)

    def test_die_removes_password_file(self):
        self.var("tw_inetrec_psk", "secret")
        os.remove(self.T + "/dns")
        r, _ = self.run_engine("fetch", outfd=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(f"{self.T}/vars/tw_inetrec_psk"))

    # -- Wi-Fi configuration (written before the radio is started, so it can be checked here)
    def wifi_conf(self, sec, password, hidden=False, ssid_hex="436166c3a9", conf_only=True):
        if os.path.isdir("/sys/class/net/wlan0"):
            self.skipTest("this machine has a wlan0; the Wi-Fi tests rely on its absence")
        with open(self.R + "/bin/wpa_passphrase", "w") as f:
            f.write(FAKE_WPA_PASSPHRASE)
        os.chmod(self.R + "/bin/wpa_passphrase", 0o755)
        os.makedirs(self.T, exist_ok=True)
        with open(self.T + "/nets.tsv", "w") as f:
            f.write(f"01\t{ssid_hex}\t{sec}\tCaf_\n")
        self.var("tw_inetrec_hidden", "1" if hidden else "0")
        self.var("tw_inetrec_hssid", bytes.fromhex(ssid_hex).decode("utf-8", "replace") if hidden else "")
        self.var("tw_inetrec_hsec", sec)
        self.var("tw_inetrec_netsel", self.T + "/ui/nets/01  Caf_  (-40 dBm, WPA2)")
        with open(f"{self.T}/vars/tw_inetrec_psk", "wb") as f:
            f.write(password.encode())
        for f in ("wpa.conf", "wpa.conf.new"):
            if os.path.exists(f"{self.T}/{f}"):
                os.remove(f"{self.T}/{f}")
        r, ui = self.run_engine("wifi_connect", outfd=True, INETREC_WIFI_WAIT="0",
                                INETREC_WIFI_CONF_ONLY="1" if conf_only else "0")
        if not conf_only:
            self.assertNotEqual(r.returncode, 0)  # no wlan0 on the test machine
        self.assertFalse(os.path.exists(f"{self.T}/vars/tw_inetrec_psk"), "password file must be removed")
        conf = self.T + "/wpa.conf"
        return (slurp(conf) if os.path.exists(conf) else None), self.out("tw_inetrec_err")

    def test_wifi_psk_is_derived_not_stored(self):
        pw = 'pass word"123'
        conf, err = self.wifi_conf("psk", pw, conf_only=False)
        self.assertIn("Wi-Fi did not start", err)
        want = hashlib.pbkdf2_hmac("sha1", pw.encode(), "Café".encode(), 4096, 32).hex()
        self.assertIn("\tssid=436166c3a9\n", conf)
        self.assertIn(f"\tpsk={want}\n", conf)
        self.assertIn("key_mgmt=WPA-PSK", conf)
        self.assertNotIn("pass word", conf)
        self.assertEqual(os.stat(self.T + "/wpa.conf").st_mode & 0o777, 0o600)
        conf, _ = self.wifi_conf("psk", "AB" * 32)
        self.assertIn("\tpsk=" + "ab" * 32 + "\n", conf)

    def test_wifi_without_wlan0_and_without_sd(self):
        # the real card path, which is not mounted on this PC
        r, ui = self.run_engine("wifi_scan", outfd=True, INETREC_WIFI_WAIT="0", INETREC_SD="/external_sd")
        self.assertNotEqual(r.returncode, 0)
        err = self.out("tw_inetrec_err")
        if "no wlan0" in err:   # this PC has no wlan0 (normal for CI)
            self.assertNotIn("were saved", err)
            self.assertIn("Insert a microSD card", err)

    def test_wifi_other_security(self):
        conf, _ = self.wifi_conf("sae", "wpa3 secret", hidden=True)
        self.assertIn('\tsae_password="wpa3 secret"\n', conf)
        self.assertIn("\tieee80211w=2\n", conf)
        self.assertIn("\tscan_ssid=1\n", conf)
        self.assertIn("key_mgmt=SAE", conf)
        # once wpa_supplicant has read it (here: the radio did not start), the plain password
        # leaves wpa.conf
        conf, err = self.wifi_conf("sae", "wpa3 secret", hidden=True, conf_only=False)
        self.assertNotIn("wpa3 secret", conf)
        self.assertNotIn("network={", conf)
        self.assertFalse(os.path.exists(self.T + "/wpa.plain"))
        self.assertNotIn("wpa3 secret", slurp(self.T + "/inetrec.log"))
        conf, _ = self.wifi_conf("open", "")
        self.assertIn("key_mgmt=NONE", conf)
        conf, err = self.wifi_conf("psk", "short")
        self.assertIsNone(conf)
        self.assertIn("8 to 63", err)
        # control characters would come back in wpa_supplicant's parse errors: refused, on every path
        for sec, ssid in (("psk", "436166c3a9"), ("psk", "410a42"), ("sae", "436166c3a9")):
            conf, err = self.wifi_conf(sec, "pass\tword\x1b12", ssid_hex=ssid)
            self.assertIsNone(conf, (sec, ssid))
            self.assertIn("control characters", err)
        conf, err = self.wifi_conf("unsupported", "whatever12")
        self.assertIsNone(conf)
        self.assertIn("not supported", err)

    # -- Wi-Fi start-up (fake sysfs/vendor under INETREC_SYSROOT, fake ip/mount/dmesg/wpa_*)
    def wifi_env(self, firmware=True, ini=True, enforce="0"):
        S = self.S = os.path.join(self.tmp, "sysroot")
        for d in ("sys/class/net/wlan0", "sys/fs/selinux", "proc/connectivity", "vendor/firmware", "vendor/etc",
                  "sys/class/rfkill/rfkill0"):
            os.makedirs(os.path.join(S, d), exist_ok=True)
        files = {"sys/fs/selinux/enforce": enforce + "\n", "proc/connectivity/chiptype": "hi110x\n",
                 "sys/class/rfkill/rfkill0/type": "wlan\n", "sys/class/rfkill/rfkill0/soft": "0\n",
                 "sys/class/rfkill/rfkill0/hard": "0\n"}
        if firmware:
            files.update({"vendor/firmware/wifi_cfg": WIFI_CFG, "vendor/firmware/bfgx_and_wifi_cfg": BFGX_CFG,
                          "vendor/firmware/bfgx_cfg": BFGX_CFG, "vendor/firmware/cr4_asic.bin": "fw",
                          "vendor/firmware/CPU_RAM_SCHED.bin": "fw"})
        if ini:
            files["vendor/etc/cfg_jkm_l22_hisi.ini"] = "[HOST_WIFI_NORMAL]\n"
        for name, body in files.items():
            with open(os.path.join(S, name), "w") as f:
                f.write(body)
        # busybox applets first in PATH (as on the phone), with fakes for the ones that touch hardware
        bb = self.T + "/bbin"
        os.makedirs(bb, exist_ok=True)
        for a in subprocess.run([BUSYBOX, "--list"], capture_output=True, text=True).stdout.split():
            if not os.path.lexists(os.path.join(bb, a)):
                os.symlink(BUSYBOX, os.path.join(bb, a))
        for d, name, body in ((bb, "ip", FAKE_IP), (bb, "mount", FAKE_MOUNT), (bb, "umount", FAKE_UMOUNT),
                              (bb, "dmesg", FAKE_DMESG), (self.R + "/bin", "wpa_supplicant", FAKE_WPA_SUPPLICANT),
                              (self.R + "/bin", "wpa_cli", FAKE_WPA_CLI)):
            path = os.path.join(d, name)
            if os.path.lexists(path):
                os.remove(path)
            with open(path, "w") as f:
                f.write(body)
            os.chmod(path, 0o755)
        return S

    def wifi_scan(self, **extra):
        e = dict(INETREC_SYSROOT=self.S, INETREC_WIFI_WAIT="0", INETREC_UP_PAUSE="0", INETREC_RETRY_PAUSE="0",
                 INETREC_WPA_WAIT="2")
        e.update(extra)
        return self.run_engine("wifi_scan", outfd=True, **e)

    def calls(self, name):
        p = os.path.join(self.F, name)
        return slurp(p).splitlines() if os.path.exists(p) else []

    def test_wifi_start_ok(self):
        self.wifi_env()
        r, ui = self.wifi_scan()
        self.assertEqual(r.returncode, 0, r.stderr + ui)
        self.assertIn("ip link set wlan0 up", self.calls("ip.calls"))
        wpa = self.calls("wpa.calls")
        self.assertEqual(len([c for c in wpa if c.startswith("wpa_supplicant ")]), 1, wpa)
        self.assertIn(f"wpa_supplicant -B -d -i wlan0 -D nl80211 -c {self.T}/wpa.conf -P {self.T}/wpa.pid "
                      f"-f {self.T}/wpa.log", wpa)
        self.assertNotIn("outfd open", wpa)            # TWRP's pipe is not kept open by the daemon
        self.assertIn("log_level INFO", wpa)           # the debug level is only for start-up
        self.assertTrue(any("Home" in x for x in os.listdir(self.T + "/ui/nets")))
        self.assertNotIn("Missing", ui)
        self.assertEqual(slurp(self.S + "/sys/fs/selinux/enforce").strip(), "0")
        # a second step reuses the running wpa_supplicant
        r, ui = self.wifi_scan()
        self.assertEqual(r.returncode, 0, r.stderr + ui)
        self.assertEqual(len([c for c in self.calls("wpa.calls") if c.startswith("wpa_supplicant ")]), 1)

    def test_wifi_daemon_error_is_shown(self):
        self.wifi_env()
        with open(self.F + "/dmesg.txt", "w") as f:
            f.write("[   12.345678] hi110x: plat:I]firmware_download success\n")
        r, ui = self.wifi_scan(FAKE_WPA="noup")
        self.assertNotEqual(r.returncode, 0)
        err = self.out("tw_inetrec_err")
        self.assertIn("wpa_supplicant did not start: nl80211: Could not set interface 'wlan0' UP", err)
        self.assertIn("Diagnostics were saved", err)
        self.assertIn("USB tethering", err)
        self.assertNotIn("%", err)
        self.assertIn("Wi-Fi report", ui)
        self.assertIn("chip hi110x, SELinux Permissive, wlan0 up: ok", ui)
        self.assertIn("wpa: nl80211: Could not set interface 'wlan0' UP", ui)
        self.assertIn("kernel: hi110x: plat:I]firmware_download success", ui)
        self.assertEqual(len([c for c in self.calls("wpa.calls") if c.startswith("wpa_supplicant ")]), 2)
        self.assertIn("trying again", ui)
        # with a card, the full report is saved and says what wpa_supplicant printed
        with open(self.F + "/dmesg.txt", "w") as f:
            f.write("")
        os.remove(self.F + "/wpa.calls")
        # the first run saved its own report; its name has the time in seconds, so remove it
        # (otherwise the count below depends on whether both runs fall in the same second)
        for x in os.listdir(self.SD + "/InternetRecovery"):
            if x.endswith("-wpa.txt"):
                os.remove(self.SD + "/InternetRecovery/" + x)
        r, ui = self.wifi_scan(FAKE_WPA="early")
        err = self.out("tw_inetrec_err")
        self.assertIn("Failed to open config file", err)
        self.assertIn("were saved", err)
        diag = [x for x in os.listdir(self.SD + "/InternetRecovery") if x.endswith("-wpa.txt")]
        self.assertEqual(len(diag), 1)
        text = slurp(self.SD + "/InternetRecovery/" + diag[0])
        for part in ("== ip link", "== rfkill", "rfkill0: name= type=wlan soft=0 hard=0", "== SELinux",
                     "enforce: Permissive", "== /proc/modules", "== /vendor/firmware", "cr4_asic.bin",
                     "== wpa_supplicant stdout/stderr", "Failed to open config file", "== connectivity chip"):
            self.assertIn(part, text)

    def test_wifi_wlan0_cannot_go_up(self):
        self.wifi_env()
        with open(self.F + "/dmesg.txt", "w") as f:
            f.write("[   20.1] {wal_netdev_open::wlan_pm_open Fail!}\n")
        r, ui = self.wifi_scan(FAKE_WPA="noup", FAKE_IP_UP_ERR="Input/output error")
        self.assertNotEqual(r.returncode, 0)
        err = self.out("tw_inetrec_err")
        self.assertIn("wlan0 could not be switched on (ip: SIOCSIFFLAGS: Input/output error)", err)
        self.assertIn("firmware", err)
        self.assertIn("kernel: wal_netdev_open::wlan_pm_open Fail", ui)
        self.assertEqual(self.calls("ip.calls").count("ip link set wlan0 up"), 6)   # 3 tries, 2 rounds
        # an error that waiting does not change is not retried within a round
        os.remove(self.F + "/ip.calls")
        r, ui = self.wifi_scan(FAKE_WPA="noup", FAKE_IP_UP_ERR="No such device")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.calls("ip.calls").count("ip link set wlan0 up"), 2)   # 1 try, 2 rounds

    def test_wifi_daemon_that_does_not_answer(self):
        self.wifi_env()
        r, ui = self.wifi_scan(FAKE_WPA="silent", INETREC_SD="/external_sd")
        self.assertNotEqual(r.returncode, 0)
        err = self.out("tw_inetrec_err")
        self.assertIn(f"it runs but does not answer on {self.T}/wpa/wlan0 (Failed to connect", err)
        self.assertIn("The report is on screen", err)
        self.assertIn("wpa_cli: Failed to connect", ui)

    def test_wifi_selinux_enforcing_retry(self):
        self.wifi_env(enforce="1")
        r, ui = self.wifi_scan(FAKE_WPA="noup", FAKE_WPA2="ok")
        self.assertEqual(r.returncode, 0, r.stderr + ui)
        self.assertEqual(slurp(self.S + "/sys/fs/selinux/enforce").strip(), "0")
        self.assertIn("set to Permissive for this try", ui)
        self.assertIn("second try", ui)

    def test_wifi_selinux_set_back_when_permissive_did_not_help(self):
        self.wifi_env(enforce="1")
        r, ui = self.wifi_scan(FAKE_WPA="noup")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("SELinux Enforcing, now Permissive", ui)    # the report shows what was tried
        self.assertIn("SELinux set back to Enforcing.", ui)
        self.assertEqual(slurp(self.S + "/sys/fs/selinux/enforce").strip(), "1")

    def test_wifi_selinux_untouched_when_first_start_works(self):
        self.wifi_env(enforce="1")
        r, ui = self.wifi_scan()
        self.assertEqual(r.returncode, 0, r.stderr + ui)
        self.assertEqual(slurp(self.S + "/sys/fs/selinux/enforce").strip(), "1")
        self.assertNotIn("Permissive", ui)

    def test_wifi_password_never_leaves_the_logs(self):
        self.wifi_env()
        r, ui = self.wifi_scan(FAKE_WPA="badpsk")
        self.assertNotEqual(r.returncode, 0)
        err = self.out("tw_inetrec_err")
        self.assertIn("Failed to read or parse", err)
        self.assertIn("failed to parse psk '[removed]'", ui)
        diag = [x for x in os.listdir(self.SD + "/InternetRecovery") if x.endswith("-wpa.txt")]
        self.assertEqual(len(diag), 1)
        text = slurp(self.SD + "/InternetRecovery/" + diag[0])
        self.assertIn("Invalid passphrase length 3 (expected: 8..63) '[removed]'", text)
        for where, body in (("ui", ui), ("error", err), ("diagnostics", text), ("log", slurp(self.T + "/inetrec.log"))):
            self.assertNotIn("sekrit", body, where)

    def test_wifi_vendor_mounted_in_twrp_is_not_written(self):
        S = self.wifi_env(firmware=False)
        os.makedirs(S + "/proc", exist_ok=True)
        with open(S + "/proc/mounts", "w") as f:
            f.write("rootfs / rootfs rw 0 0\n/dev/block/dm-1 /vendor erofs ro,relatime 0 0\n")
        os.makedirs(self.F + "/vendorpart/firmware")
        with open(self.F + "/vendorpart/firmware/wifi_cfg", "w") as f:
            f.write(WIFI_CFG)
        with open(self.BY + "/vendor", "w") as f:
            f.write("")
        r, ui = self.wifi_scan(INETREC_NO_MOUNT="0")
        self.assertIn("Vendor is mounted in TWRP", ui)
        self.assertIn("Missing /vendor/firmware/wifi_cfg", ui)
        self.assertFalse(os.path.exists(S + "/vendor/firmware/wifi_cfg"))
        self.assertEqual(self.calls("mount.calls"), [])

    def test_wifi_stale_socket_and_hung_daemon(self):
        self.wifi_env()
        os.makedirs(self.T + "/wpa", mode=0o700, exist_ok=True)
        with open(self.T + "/wpa/wlan0", "w") as f:     # stands for a socket nobody answers on
            f.write("")
        with open(self.T + "/wpa.conf", "w") as f:
            f.write(f"ctrl_interface=DIR={self.T}/wpa\nupdate_config=0\nap_scan=1\n")
        os.makedirs(self.F + "/hung")
        with open(self.F + "/hung/wpa_supplicant", "w") as f:
            f.write("while :; do sleep 1; done\n")
        hung = subprocess.Popen(["/bin/sh", self.F + "/hung/wpa_supplicant", "-c", self.T + "/wpa.conf"])
        try:
            with open(self.T + "/wpa.pid", "w") as f:
                f.write(f"{hung.pid}\n")
            r, ui = self.wifi_scan()
            self.assertEqual(r.returncode, 0, r.stderr + ui)
            self.assertIn(f"Stopped an earlier wpa_supplicant ({hung.pid})", ui)
            self.assertIsNotNone(hung.wait(timeout=10))
        finally:
            if hung.poll() is None:
                hung.kill()
        self.assertNotIn("ctrl_iface exists", slurp(self.T + "/wpa.log") if os.path.exists(self.T + "/wpa.log") else "")
        # someone else's process is never touched, even with our pid file
        other = subprocess.Popen(["/bin/sh", "-c", "sleep 30"])
        try:
            os.remove(self.F + "/wpa.running")
            with open(self.T + "/wpa.pid", "w") as f:
                f.write(f"{other.pid}\n")
            r, ui = self.wifi_scan()
            self.assertEqual(r.returncode, 0, r.stderr + ui)
            self.assertIsNone(other.poll())
        finally:
            other.kill()
            other.wait()

    def test_wifi_files_from_vendor_partition(self):
        S = self.wifi_env(firmware=False, ini=False)
        os.makedirs(S + "/sys/hisys/hi110x")
        with open(S + "/sys/hisys/hi110x/ini_file_name", "w") as f:
            f.write("/vendor/etc/cfg_test_hisi.ini\n")
        vp = self.F + "/vendorpart"
        os.makedirs(vp + "/firmware")
        os.makedirs(vp + "/etc")
        for name, body in (("firmware/wifi_cfg", WIFI_CFG), ("firmware/bfgx_and_wifi_cfg", BFGX_CFG),
                           ("firmware/bfgx_cfg", BFGX_CFG), ("firmware/cr4_asic.bin", "fw"),
                           ("firmware/CPU_RAM_SCHED.bin", "fw"), ("etc/cfg_test_hisi.ini", "[HOST_PLAT]\n")):
            with open(os.path.join(vp, name), "w") as f:
                f.write(body)
        with open(self.BY + "/vendor", "w") as f:
            f.write("")
        r, ui = self.wifi_scan(INETREC_NO_MOUNT="0")
        self.assertEqual(r.returncode, 0, r.stderr + ui)
        for name in ("firmware/wifi_cfg", "firmware/bfgx_cfg", "firmware/cr4_asic.bin", "firmware/CPU_RAM_SCHED.bin",
                     "etc/cfg_test_hisi.ini"):
            self.assertEqual(slurp(S + "/vendor/" + name), slurp(vp + "/" + name), name)
        self.assertFalse(os.path.exists(S + "/vendor/firmware/commented_out.bin"))
        self.assertIn("Copied wifi_cfg from the vendor partition.", ui)
        self.assertIn("Copied cr4_asic.bin from the vendor partition.", ui)
        self.assertNotIn("Missing", ui)
        mounts = self.calls("mount.calls")
        self.assertTrue(mounts[0].startswith("mount -t erofs -o ro ") and mounts[0].endswith(f"/vendor {self.T}/vnd"))
        self.assertEqual(mounts[-1], f"umount {self.T}/vnd")
        self.assertTrue(all(" -t " in m for m in mounts if m.startswith("mount ")), mounts)
        # a file the vendor partition lacks too is reported, and Wi-Fi is still tried
        os.remove(S + "/vendor/firmware/CPU_RAM_SCHED.bin")
        os.remove(vp + "/firmware/CPU_RAM_SCHED.bin")
        r, ui = self.wifi_scan(INETREC_NO_MOUNT="0")
        self.assertIn("The vendor partition has no CPU_RAM_SCHED.bin.", ui)
        self.assertIn("Missing /vendor/firmware/CPU_RAM_SCHED.bin", ui)

    # -- Recovery Utilities steps
    def tree(self, *roots):
        """{path: (mode, bytes, mtime)} of every file under the roots (to prove nothing changed)."""
        out = {}
        for root in roots:
            for d, _dirs, files in os.walk(root):
                for f in files:
                    p = os.path.join(d, f)
                    st = os.lstat(p)
                    out[p] = (st.st_mode, slurp(p, "rb") if os.path.isfile(p) and not os.path.islink(p) else
                              os.readlink(p) if os.path.islink(p) else b"", st.st_mtime_ns)
        return out

    def test_disk_info_writes_nothing(self):
        S = os.path.join(self.tmp, "sysroot")
        os.makedirs(S + "/proc")
        with open(S + "/proc/partitions", "w") as f:
            f.write("major minor  #blocks  name\n\n   8        0  62533632 sdd\n   8       30     32768 sdd30\n"
                    "   8       31   7340032 sdd31\n")
        with open(S + "/proc/mounts", "w") as f:
            f.write("/dev/block/sdd31 /cache ext4 rw,seclabel 0 0\n/dev/block/mmcblk1p1 /external_sd vfat rw 0 0\n")
        for name, dev in (("boot", "sdd30"), ("cache", "sdd31")):
            with open(os.path.join(self.tmp, dev), "wb") as f:
                f.write(b"\0" * 64)
            os.symlink(os.path.join(self.tmp, dev), os.path.join(self.BY, name))
        with open(os.path.join(self.SD, "keep.txt"), "w") as f:
            f.write("mine\n")
        before = self.tree(self.SD, self.BY, self.R, S, self.F)
        devs = {d: slurp(os.path.join(self.tmp, d), "rb") for d in ("sdd30", "sdd31")}
        r, ui = self.run_engine("disk_info", outfd=True, INETREC_SYSROOT=S)
        self.assertEqual(r.returncode, 0, r.stderr + ui)
        self.assertIn("boot: 32 MB (sdd30)", ui)
        self.assertIn("cache: 7.00 GB (sdd31)", ui)
        self.assertIn("/cache: ext4 (/dev/block/sdd31, rw)", ui)
        self.assertIn("Nothing was changed.", ui)
        self.assertEqual(self.tree(self.SD, self.BY, self.R, S, self.F), before)
        self.assertEqual({d: slurp(os.path.join(self.tmp, d), "rb") for d in devs}, devs)
        body = re.search(r"\ncmd_disk_info\(\) \{\n(.*?)\n\}\n", slurp(ENGINE), re.S).group(1)
        # and the code itself runs no command that writes (redirections only go to /dev/null)
        self.assertNotRegex(body, r"(?m)(^|[|;&(]|\bthen|\bdo)\s*(mount|umount|dd|rm|mv|cp|mkdir|mkfs\S*|setout|chmod)\b")
        self.assertEqual(re.findall(r">+\s*([^ &|;)\s]+)", body), ["/dev/null"] * len(re.findall(r">", body)))

    def test_net_down_stops_only_our_network(self):
        self.wifi_env()
        r, ui = self.wifi_scan()
        self.assertEqual(r.returncode, 0, r.stderr + ui)
        for name, body in (("iface", "wlan0\n"), ("dns", "192.0.2.53\n"), ("lease", "192.0.2.10/24\n"),
                           ("kind", "wifi\n")):
            with open(os.path.join(self.T, name), "w") as f:
                f.write(body)
        # our supplicant (our config on its command line) is stopped; another one, even with its
        # pid in our pid file, is left alone
        os.makedirs(self.F + "/hung", exist_ok=True)
        with open(self.F + "/hung/wpa_supplicant", "w") as f:
            f.write("while :; do sleep 1; done\n")
        ours = subprocess.Popen(["/bin/sh", self.F + "/hung/wpa_supplicant", "-i", "wlan0", "-c", self.T + "/wpa.conf"])
        other = subprocess.Popen(["/bin/sh", self.F + "/hung/wpa_supplicant", "-i", "wlan0", "-c",
                                  self.tmp + "/other/wpa.conf"])
        try:
            with open(self.T + "/wpa.pid", "w") as f:
                f.write(f"{ours.pid}\n{other.pid}\n{ours.pid}\n")
            r, ui = self.run_engine("net_down", outfd=True, INETREC_SYSROOT=self.S)
            self.assertEqual(r.returncode, 0, r.stderr + ui)
            self.assertIsNotNone(ours.wait(timeout=10))
            self.assertIsNone(other.poll())
        finally:
            for p in (ours, other):
                if p.poll() is None:
                    p.kill()
                p.wait()
        self.assertIn("Disconnected (wlan0).", ui)
        self.assertEqual(ui.count(f"Stopped Wi-Fi (wpa_supplicant {ours.pid})."), 1, ui)
        self.assertNotIn("did not answer", ui)
        self.assertNotIn(str(other.pid), ui)
        ip = self.calls("ip.calls")
        self.assertIn("ip -4 route del default dev wlan0", ip)
        self.assertIn("ip -4 addr flush dev wlan0", ip)
        for name in ("iface", "dns", "lease", "kind", "wpa.pid", "wpa/wlan0"):
            self.assertFalse(os.path.exists(os.path.join(self.T, name)), name)
        self.assertEqual(self.out("tw_inetrec_net"), "not connected")
        # with nothing connected it only says so
        r, ui = self.run_engine("net_down", outfd=True, INETREC_SYSROOT=self.S)
        self.assertEqual(r.returncode, 0, r.stderr + ui)
        self.assertIn("Disconnected.", ui)

    def test_diag_adds_hardware_report(self):
        S = os.path.join(self.tmp, "sysroot")
        for d in ("proc/asound", "sys/class/graphics/fb0"):
            os.makedirs(os.path.join(S, d))
        for name, body in (("proc/meminfo", "MemTotal: 3880000 kB\nMemAvailable: 2100000 kB\n"),
                           ("proc/asound/cards", " 0 [hi6555c]: hisi audio\n"),
                           ("sys/class/graphics/fb0/virtual_size", "1080,4680\n"),
                           ("proc/bus/input/devices", "N: Name=\"huawei,touchscreen\"\n")):
            os.makedirs(os.path.dirname(os.path.join(S, name)), exist_ok=True)
            with open(os.path.join(S, name), "w") as f:
                f.write(body)
        r, ui = self.run_engine("diag", outfd=True, INETREC_SYSROOT=S)
        self.assertEqual(r.returncode, 0, r.stderr + ui)
        hw = [f for f in os.listdir(self.SD + "/InternetRecovery") if f.endswith("-hardware.txt")]
        self.assertEqual(len(hw), 1, os.listdir(self.SD + "/InternetRecovery"))
        text = slurp(os.path.join(self.SD, "InternetRecovery", hw[0]))
        for want in ("MemAvailable: 2100000 kB", "fb0 virtual_size: 1080,4680", "hisi audio", "huawei,touchscreen",
                     "no " + S + "/proc/config.gz"):
            self.assertIn(want, text)
        self.assertIn("Hardware report saved", ui)

    def test_theme_and_engine_agree_on_variables(self):
        theme = slurp(THEME)
        engine = slurp(ENGINE)
        imported = set(re.findall(r'function="importvar">(tw_inetrec_[a-z0-9_]+)<', theme))
        exported = set(re.findall(r'function="exportvar">(tw_inetrec_[a-z0-9_]+)<', theme))
        written = set(re.findall(r"setout (tw_inetrec_[a-z0-9_]+)", engine))
        # the Help topic's display lines tw_inetrec_hl01..hl60 are written in one loop (help_show)
        self.assertIn('> "$VARS/tw_inetrec_hl$(printf \'%02d\' "$_hs_i").out"', engine)
        written |= {f"tw_inetrec_hl{i:02d}" for i in range(1, 61)}
        read = set(re.findall(r"getvar (tw_inetrec_[a-z0-9_]+)", engine))
        self.assertEqual(imported - written, set())
        self.assertEqual(read - exported, set())
        for n in imported | exported:
            self.assertRegex(n, r"^tw_inetrec_[a-z0-9_]{1,32}$")
        steps = set(re.findall(r"/inetrec/engine/([a-z_]+)\.zip", theme))
        self.assertEqual(steps - set(pack.STEPS), set())
        for s in pack.STEPS:
            self.assertRegex(engine, rf"\n    {s}\) cmd_")


# ------------------------------------------------------------------ TWRP patch 0003

HARNESS = r'''
#include <string>
#include <map>
#include <cstdio>
#include <cstdlib>
#include <cassert>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#define LOGERR(...) fprintf(stderr, __VA_ARGS__)
static std::map<std::string, std::string> vars;
struct DM {
  static void GetValue(const std::string& n, std::string& v) { auto i = vars.find(n); if (i != vars.end()) v = i->second; }
  static void SetValue(const std::string& n, const std::string& v) { vars[n] = v; }
};
#define DataManager DM
struct GUIAction { int exportvar(std::string arg); int importvar(std::string arg); };
#include "block.inc"
static std::string slurp(const std::string& p) {
  FILE* f = fopen(p.c_str(), "rb"); std::string s; if (!f) return "<none>";
  char b[8192]; size_t n; while ((n = fread(b, 1, sizeof b, f)) > 0) s.append(b, n); fclose(f); return s;
}
int main() {
  GUIAction a; const std::string V = std::string(BASE) + "/vars/";
  std::string pw = "p@ss'w\"rd; $(reboot) `id` \\ %tw_x% {@x}";
  vars["tw_inetrec_psk"] = pw;
  assert(a.exportvar("tw_inetrec_psk") == 0);
  assert(slurp(V + "tw_inetrec_psk") == pw);
  struct stat st; stat((V + "tw_inetrec_psk").c_str(), &st); assert((st.st_mode & 0777) == 0600);
  stat(V.c_str(), &st); assert((st.st_mode & 0777) == 0700);
  vars["tw_inetrec_psk"] = "second"; assert(a.exportvar("tw_inetrec_psk") == 0);
  assert(slurp(V + "tw_inetrec_psk") == "second");
  std::string victim = std::string(BASE) + "-victim";
  symlink(victim.c_str(), (V + "tw_inetrec_x").c_str()); vars["tw_inetrec_x"] = "v";
  assert(a.exportvar("tw_inetrec_x") == 0); assert(slurp(victim) == "<none>");
  for (const char* bad : {"tw_inetrec_", "tw_other", "tw_inetrec_A", "tw_inetrec_../x", "tw_inetrec_a/b",
                          "tw_inetrec_0123456789012345678901234567890123", "x", "tw_inetrec_a b"})
    assert(a.exportvar(bad) == -1 && a.importvar(bad) == -1);
  assert(a.exportvar("tw_inetrec_01234567890123456789012345678901") == 0);
  FILE* f = fopen((V + "tw_inetrec_t.out").c_str(), "w"); fputs("line one %x%\nline two\n", f); fclose(f);
  assert(a.importvar("tw_inetrec_t") == 0 && vars["tw_inetrec_t"] == "line one %x%");
  std::string big(5000, 'a'); f = fopen((V + "tw_inetrec_b.out").c_str(), "w"); fputs(big.c_str(), f); fclose(f);
  assert(a.importvar("tw_inetrec_b") == 0 && vars["tw_inetrec_b"].size() == 4096);
  vars["tw_inetrec_m"] = "old"; assert(a.importvar("tw_inetrec_m") == 0 && vars["tw_inetrec_m"] == "");
  puts("ok"); return 0;
}
'''


class Patch0003(unittest.TestCase):
    def added_block(self):
        text = slurp(PATCH)
        m = re.search(r"\n\+// Internet Recovery.*?(?=\n \#ifndef TW_EXCLUDE_NANO)", text, re.S)
        self.assertIsNotNone(m)
        return "\n".join(line[1:] for line in m.group(0).strip("\n").splitlines())

    def test_patch_shape(self):
        text = slurp(PATCH)
        self.assertIn("+\t\tADD_ACTION(exportvar);", text)
        self.assertIn("+\t\tADD_ACTION(importvar);", text)
        self.assertIn("+\tint exportvar(std::string arg);", text)
        block = self.added_block()
        self.assertNotRegex(block, r"LOG\w+\([^)]*value")  # values are never logged
        self.assertIn("O_NOFOLLOW", block)
        self.assertIn("0600", block)

    @unittest.skipUnless(shutil.which("g++"), "g++ not installed")
    def test_harness(self):
        with tempfile.TemporaryDirectory() as d:
            base = os.path.join(d, "inetrec")
            block = self.added_block()
            # recovery runs as root, so the patch insists on a root-owned directory; CI runners
            # are not root, so the harness checks ownership against the user running it instead
            self.assertIn("st.st_uid != 0", block)
            block = block.replace('"/tmp/inetrec/vars"', 'BASE "/vars"') \
                .replace('mkdir("/tmp/inetrec", 0700)', "mkdir(BASE, 0700)") \
                .replace("st.st_uid != 0", "st.st_uid != geteuid()")
            self.assertNotIn("/tmp/inetrec", block)
            with open(os.path.join(d, "block.inc"), "w") as f:
                f.write(block)
            with open(os.path.join(d, "h.cpp"), "w") as f:
                f.write(HARNESS)
            exe = os.path.join(d, "h")
            subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", f'-DBASE="{base}"',
                            "-o", exe, os.path.join(d, "h.cpp")], check=True, cwd=d)
            r = subprocess.run([exe], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.strip(), "ok")


# ------------------------------------------------------------------ theme

class Theme(unittest.TestCase):
    def setUp(self):
        self.xml = slurp(THEME, "rb")
        self.root = ET.fromstring(self.xml)
        self.pages = {p.get("name") for p in self.root.iter("page")}

    def test_threading_rule(self):
        self.assertEqual(pack.thread_check(self.xml), [])
        # the rule catches the mistake it exists for
        bad = self.xml.replace(b'<action function="page">inetrec_install</action>\n\t\t\t</action>',
                               b'<action function="page">inetrec_step</action>\n\t\t\t</action>')
        self.assertNotEqual(bad, self.xml)
        self.assertTrue(pack.thread_check(bad))

    def test_page_targets_exist(self):
        known = self.pages | tv.INETREC_PROMISED
        sets = {}
        for a in self.root.iter("action"):
            if a.get("function") == "set" and "=" in (a.text or ""):
                k, v = a.text.split("=", 1)
                sets.setdefault(k, set()).add(v)
        for a in self.root.iter("action"):
            if a.get("function") in ("page", "flash"):
                arg = a.text.strip()
                for t in (sets.get(arg.strip("%"), set()) if arg.startswith("%") else {arg}):
                    self.assertIn(t, known, arg)

    def test_installs_only_after_verify_zip(self):
        install = next(p for p in self.root.iter("page") if p.get("name") == "inetrec_install")
        btn = next(b for b in install.iter("button") if b.findtext("text") == "Install")
        acts = [(a.get("function"), (a.text or "").strip()) for a in btn.iter("action") if a.get("function")]
        zips = []
        for i, (f, arg) in enumerate(acts):
            if f == "queuezip":
                zips.append(next(v for g, v in reversed(acts[:i]) if g == "set" and v.startswith("tw_filename=")))
        self.assertEqual(zips, ["tw_filename=/inetrec/engine/verify.zip", "tw_filename=%tw_inetrec_target%"])
        self.assertEqual(acts[-1], ("flash", "inetrec_installing"))
        self.assertNotIn(b"tw_skip_digest_check_zip", self.xml)

    def test_erase_paths_need_typed_word(self):
        wipes = [p.get("name") for p in self.root.iter("page")
                 if any(a.get("function") == "wipe" for a in p.iter("action"))]
        self.assertEqual(wipes, ["inetrec_downloaded"])
        dl = next(p for p in self.root.iter("page") if p.get("name") == "inetrec_downloaded")
        btn = [b for b in dl.iter("button") if any(a.get("function") == "wipe" for a in b.iter("action"))][0]
        self.assertEqual(btn.find("condition").attrib, {"var1": "tw_inetrec_needformat", "var2": "1"})
        erase = next(p for p in self.root.iter("page") if p.get("name") == "inetrec_confirm_erase")
        r = erase.find("input/restrict")
        self.assertEqual((r.get("minlen"), r.get("maxlen")), ("5", "5"))

    def test_list_selection_cleared_before_list_pages(self):
        # a re-tap of the same entry must count as "modified": the selection is emptied first
        need = {"inetrec_builds": "tw_inetrec_buildsel=", "inetrec_wifi_list": "tw_inetrec_netsel="}
        checked = 0
        for el in self.root.iter():
            if el.tag == "action" and el.get("function"):
                continue
            acts = el.findall("action[@function]") + el.findall("actions/action[@function]")
            for i, a in enumerate(acts):
                if a.get("function") != "page":
                    continue
                target = (a.text or "").strip()
                before = {(x.text or "").strip() for x in acts[:i] if x.get("function") == "set"}
                wanted = list(need.values()) if target == "%tw_inetrec_next%" else [need.get(target)]
                for w in filter(None, wanted):
                    checked += 1
                    self.assertIn(w, before, f"<{el.tag}> opens {target} without {w}")
        self.assertGreaterEqual(checked, 6)

    def test_logo_is_the_experience_mark(self):
        b = slurp(pack.DEFAULT_LOGO, "rb")
        self.assertEqual(b[:8], b"\x89PNG\r\n\x1a\n")
        w, h = struct.unpack(">II", b[16:24])
        self.assertLessEqual((w, h), pack.LOGO_BOX)
        self.assertEqual(b[25], 6)  # RGBA


    # ---- Recovery Utilities home (phase 1)

    def page(self, name):
        return next(p for p in self.root.iter("page") if p.get("name") == name)

    @staticmethod
    def num(el, attr):
        v = el.find("placement").get(attr) if el.find("placement") is not None else None
        return int(v) if v is not None and v.lstrip("-").isdigit() else None

    def rows(self, page):
        """[(label, [(function, arg)...], button)] for the buttons of a page, labelled by the text inside them."""
        out = []
        texts = [t for t in page.findall("text") if self.num(t, "y") is not None]
        for b in page.findall("button"):
            y, h = self.num(b, "y"), self.num(b, "h")
            if y is None or h is None:
                continue
            label = next((t.findtext("text") for t in texts if y <= self.num(t, "y") < y + h
                          and t.find("font").get("resource") in ("inetrec_row", "inetrec_menu")), None)
            acts = [(a.get("function"), (a.text or "").strip()) for a in b.iter("action") if a.get("function")]
            out.append((label, acts, b))
        return out

    def test_home_rows(self):
        rows = {label: acts for label, acts, _b in self.rows(self.page("main2")) if label}
        want = {"Reinstall system": "inetrec_step", "Restore from backup": "inetrec_backup_hub",
                "Disk tools": "inetrec_disk", "Network": "inetrec_net", "Repair and diagnostics": "inetrec_repair",
                "Terminal": "terminalcommand", "Classic TWRP": "twrp_main", "Web browser": "inetrec_web",
                "Videos": "inetrec_videos", "Help and guide": "inetrec_step"}
        self.assertEqual(set(rows), set(want))
        for label, target in want.items():
            self.assertEqual(rows[label][-1], ("page", target), label)
        # Reinstall system is the same fetch step as before
        self.assertIn(("set", "tw_filename=/inetrec/engine/fetch.zip"), rows["Reinstall system"])
        self.assertIn(("set", "tw_inetrec_next=inetrec_builds"), rows["Reinstall system"])
        # Help and guide is the help_get step, then the topic list
        self.assertIn(("set", "tw_filename=/inetrec/engine/help_get.zip"), rows["Help and guide"])
        self.assertIn(("set", "tw_inetrec_next=inetrec_help"), rows["Help and guide"])
        # the sub-pages keep every TWRP tool and every engine flow
        sub = {n: {a[-1] for _l, acts, _b in self.rows(self.page(n)) for a in acts[-1:]}
               for n in ("inetrec_backup_hub", "inetrec_disk", "inetrec_net", "inetrec_repair")}
        self.assertTrue({"restore", "backup"} <= sub["inetrec_backup_hub"])
        self.assertTrue({"wipe", "formatdata", "advancedwipe", "mount", "inetrec_step"} <= sub["inetrec_disk"])
        self.assertTrue({"inetrec_step"} <= sub["inetrec_net"])
        self.assertTrue({"inetrec_kernel", "inetrec_step", "copylog"} <= sub["inetrec_repair"])
        steps = {a[1] for n in sub for _l, acts, _b in self.rows(self.page(n)) for a in acts
                 if a[0] == "set" and a[1].startswith("tw_filename=/inetrec/engine/")}
        self.assertEqual(steps, {f"tw_filename=/inetrec/engine/{s}.zip" for s in
                                 ("disk_info", "wifi_scan", "usb_connect", "net_down", "diag")})
        for s in ("disk_info", "net_down", "wifi_scan", "usb_connect", "diag", "fetch"):
            self.assertIn(s, pack.STEPS)
        # Advanced wipe opens with its error flag cleared, like TWRP's own Wipe page does
        disk = {label: acts for label, acts, _b in self.rows(self.page("inetrec_disk"))}
        adv = next(acts for acts in disk.values() if acts[-1] == ("page", "advancedwipe"))
        self.assertIn(("set", "partitionlisterror=0"), adv)

    def test_videos_row_below_the_web_browser(self):
        home = self.page("main2")
        texts = {t.findtext("text"): t for t in home.findall("text")}
        self.assertNotIn("Coming in the next update", texts)
        theme = tv.Theme({"ui.xml": b'<recovery><include><xmlfile name="inetrec.xml"/></include></recovery>',
                          "splash.xml": b"<recovery/>", "inetrec.xml": self.xml})
        touch = []
        for n in tv.expand(home, theme):
            for b in n.iter("button"):
                pl = b.find("placement")
                vals = [pl.get(k) for k in ("x", "y", "w", "h")]
                if all(v and v.isdigit() for v in vals):
                    acts = [(a.get("function"), (a.text or "").strip()) for a in b.iter("action")]
                    touch.append((tuple(map(int, vals)), acts[-1]))
        for label, target in (("Web browser", "inetrec_web"), ("Videos", "inetrec_videos")):
            t = texts[label]
            x, y = self.num(t, "x"), self.num(t, "y")
            hit = [a for r, a in touch if r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]]
            self.assertEqual(hit, [("page", target)], label)
        for icon in ("inetrec_ic_web", "inetrec_ic_video"):
            self.assertIn(icon.encode(), self.xml)
        self.assertLess(self.num(texts["Web browser"], "y"), self.num(texts["Videos"], "y"))
        # the footer stays below the last row
        self.assertLess(self.num(texts["Videos"], "y") + 140,
                        self.num(texts["Downloads go to the microSD card (InternetRecovery/)."], "y"))

    def test_startup_menu(self):
        frame = next(t for t in self.root.iter("template") if t.get("name") == "inetrec_frame")
        opener = [b for b in frame.iter("button")
                  if any(a.get("function") == "overlay" and (a.text or "").strip() == "inetrec_startup" for a in b.iter("action"))]
        self.assertEqual(len(opener), 1)
        self.assertEqual(opener[0].find("condition").attrib, {"var1": "tw_busy", "var2": "0"})
        menu = self.page("inetrec_startup")
        rows = {label: (acts, b) for label, acts, b in self.rows(menu) if label}
        want = {"Restart": "system", "Restart to recovery": "recovery", "Restart to fastboot": "bootloader",
                "Power off": "poweroff"}
        for label, param in want.items():
            acts, b = rows[label]
            self.assertEqual(acts[0], ("overlay", ""), label)        # the overlay is closed first
            self.assertEqual(acts[-1], ("page", "rebootcheck"), label)
            for kv in ("tw_action=reboot", f"tw_action_param={param}", f"tw_reboot_param={param}", "tw_back=main2"):
                self.assertIn(("set", kv), acts, label)
            self.assertEqual(b.find("condition").attrib, {"var1": f"tw_reboot_{param}", "var2": "1"})
        acts, _b = rows["More restart options"]
        self.assertEqual((acts[0], acts[-1]), (("overlay", ""), ("page", "reboot")))
        # every way out of the overlay closes it; nothing in this theme restarts directly
        for _l, acts, _b in self.rows(menu):
            self.assertEqual(acts[0], ("overlay", ""))
        self.assertFalse([a for a in self.root.iter("action") if a.get("function") == "reboot"])

    def test_no_desktop_os_trademark_in_repo(self):
        # the user's rule: that desktop OS is not named anywhere in the repository (any case);
        # "macosx" (an Android SDK repository value) is a different word and is not matched
        if not os.path.isdir(os.path.join(REPO, ".git")) or not shutil.which("git"):
            self.skipTest("not a git checkout")
        word = "mac" + "os"
        r = subprocess.run(["git", "-C", REPO, "grep", "--untracked", "-n", "-I", "-i", "-w", "-e", word, "-e", "mac" + " os",
                            "--", "."], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)   # 1 = no match

    def test_no_vendor_branding(self):
        files = [THEME, ENGINE, DOC, ASSETS, os.path.join(INETREC, "README.md"),
                 os.path.join(REPO, "scripts", "inetrec", "ui_assets.py"),
                 os.path.join(REPO, "scripts", "inetrec", "preview_inetrec.py"),
                 os.path.join(REPO, "scripts", "inetrec", "build-inetrec.sh"), WORKFLOW]
        for f in files:
            self.assertEqual(pack.branding_problems(slurp(f)), [], f)
        names = "\n".join(sorted(json.loads(slurp(ASSETS))["files"]))
        self.assertEqual(pack.branding_problems(names), [])
        # the list catches what it is for, whole words only, and allows the disclaimer
        self.assertEqual(pack.branding_problems("in the style of " + "mac" + "OS"), ["mac" + "OS"])
        self.assertEqual(pack.branding_problems("Pine" + "apple Time" + "Machine"), [])
        self.assertEqual(pack.branding_problems("It is not a Huawei,\n Google or TWRP product."), [])
        self.assertTrue(pack.branding_problems("Google"))
        # and the pages draw no window "traffic light" buttons: no red/yellow/green dots
        for c in ("#FF5F57", "#FEBC2E", "#28C840"):
            self.assertNotIn(c.encode(), self.xml.upper())

    def test_theme_assets(self):
        man = json.loads(slurp(ASSETS))
        got = pack.theme_assets()
        self.assertEqual(set(got), set(man["files"]))
        self.assertLessEqual(sum(map(len, got.values())), pack.UI_ASSET_CAP)
        self.assertEqual(man["cap_bytes"], pack.UI_ASSET_CAP)
        # every image and font the theme loads is one of them (or the logo, added by pack)
        used = set()
        for res in self.root.iter("resources"):
            for c in res:
                fn = c.get("filename")
                if c.tag == "font":
                    self.assertIn("fonts/" + fn, got, fn)
                    used.add("fonts/" + fn)
                elif c.tag == "image" and fn != "inetrec_logo":
                    self.assertIn(f"images/{fn}.png", got, fn)
                    used.add(f"images/{fn}.png")
        # and every generated asset is loaded by the theme (nothing ships unused)
        self.assertEqual(sorted(set(got) - used), [])
        for rel, b in got.items():
            if rel.endswith(".png"):
                self.assertEqual(b[:8], b"\x89PNG\r\n\x1a\n", rel)
            else:
                self.assertEqual(b[:4], b"\0\1\0\0", rel)  # TrueType outlines (TWRP's FreeType)
        lic = slurp(os.path.join(INETREC, "ramdisk", "inetrec", "licenses", "Inter-OFL-1.1.txt"))
        self.assertIn("SIL OPEN FONT LICENSE Version 1.1", lic)
        self.assertIn("The Inter Project Authors", lic)
        self.assertIn("Inter-OFL-1.1.txt", slurp(os.path.join(REPO, "scripts", "inetrec", "build-inetrec.sh")))

    def test_ui_assets_regenerate(self):
        man = json.loads(slurp(ASSETS))
        try:
            import PIL
        except ImportError:
            self.skipTest("no Pillow")
        if PIL.__version__ != man["versions"]["pillow"]:
            self.skipTest(f"Pillow {PIL.__version__}; assets were made with {man['versions']['pillow']}")
        ua = load(os.path.join(REPO, "scripts", "inetrec", "ui_assets.py"), "ui_assets")
        made = ua.images()
        self.assertEqual(sorted("images/" + n for n in made), sorted(k for k in man["files"] if k.startswith("images/")))
        for n, im in made.items():
            self.assertEqual(ua.sha256(ua.png_bytes(im)), man["files"]["images/" + n]["sha256"], n)

    def test_ui_assets_pinned_for_ci(self):
        # CI regenerates every asset with the exact recorded Pillow/fontTools (hash-pinned) and
        # fails on any skip, so a hand-edited picture or font with a matching assets.json fails.
        man = json.loads(slurp(ASSETS))
        req = slurp(os.path.join(REPO, "scripts", "inetrec", "ui-assets-requirements.txt"))
        pins = dict(re.findall(r"^([a-z]+)==(\S+) \\$", req, re.M))
        self.assertEqual(pins, {"pillow": man["versions"]["pillow"], "fonttools": man["versions"]["fonttools"]})
        for name in pins:
            block = re.search(rf"^{name}==.*?(?=^\S|\Z)", req, re.M | re.S).group(0)
            self.assertGreaterEqual(len(re.findall(r"--hash=sha256:[0-9a-f]{64}", block)), 1, name)
        wf = slurp(WORKFLOW)
        self.assertIn("--require-hashes --only-binary=:all:", wf)
        self.assertIn("-r scripts/inetrec/ui-assets-requirements.txt", wf)
        self.assertRegex(wf, r"ui_assets\.py check --strict \\\n\s+--inter /usr/share/fonts/opentype/inter")
        self.assertRegex(wf, r"apt-get install [^\n]*fonts-inter[^\n]*\n(?:.*\n){0,8}?.*ui_assets\.py check --strict")


# ------------------------------------------------------------------ validator contract (twres_validate.py)

STUB_PORTRAIT = ("<recovery><pages>" + "".join(
    f'<page name="{n}"><action function="key">back</action></page>'
    for n in ("main", "twrp_main", "restore", "backup", "wipe", "advancedwipe", "formatdata", "mount",
              "terminalcommand", "copylog", "reboot", "rebootcheck")) + "</pages></recovery>").encode()


class ValidatorContract(unittest.TestCase):
    def run_contract(self, xml):
        files = {"ui.xml": b'<recovery><include><xmlfile name="portrait.xml"/><xmlfile name="inetrec.xml"/>'
                           b'</include></recovery>',
                 "splash.xml": b"<recovery/>", "portrait.xml": STUB_PORTRAIT, "inetrec.xml": xml}
        theme = tv.Theme(files)
        tv.inetrec_contract(theme, tv.set_values(theme))
        return theme

    def test_theme_keeps_its_promises(self):
        theme = self.run_contract(slurp(THEME, "rb"))
        self.assertEqual(theme.errors, [])
        self.assertTrue(any("promised pages" in n for n in theme.notes))

    def test_catches_broken_promises(self):
        xml = slurp(THEME, "rb")
        lost = xml.replace(b'<action function="page">twrp_main</action>', b'<action function="page">inetrec_net</action>')
        self.assertNotEqual(lost, xml)
        self.assertTrue(any("twrp_main" in e for e in self.run_contract(lost).errors))
        direct = xml.replace(b'<action function="page">mount</action>',
                             b'<action function="reboot">system</action><action function="page">mount</action>', 1)
        self.assertTrue(any("restarts directly" in e for e in self.run_contract(direct).errors))
        wipe = xml.replace(b'<action function="page">mount</action>',
                           b'<action function="wipe">data</action><action function="page">mount</action>', 1)
        self.assertTrue(any("wipe or flash" in e for e in self.run_contract(wipe).errors))
        orphan = xml.replace(b"</pages>", b'<page name="inetrec_orphan"><action function="key">back</action>'
                                          b'</page></pages>', 1)
        self.assertTrue(any("inetrec_orphan" in e for e in self.run_contract(orphan).errors))


# ------------------------------------------------------------------ packing (synthetic image)

def cpio_entry(ino, mode, name, body=b""):
    return [[ino, mode, 0, 0, 1, 0, len(body), 0, 0, 0, 0, len(name) + 1, 0], name.encode(), body]


def fake_elf():
    eh = bytearray(64)
    eh[:4] = b"\x7fELF"; eh[4] = 2; eh[5] = 1; eh[6] = 1
    struct.pack_into("<HHI", eh, 16, 2, 183, 1)
    struct.pack_into("<Q", eh, 32, 64)            # phoff
    struct.pack_into("<HH", eh, 54, 56, 1)        # phentsize, phnum
    ph = struct.pack("<IIQQQQQQ", 1, 5, 0, 0, 0, 0, 0, 0)  # PT_LOAD only: static
    return bytes(eh) + ph


class Packing(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="inetrec-pack-")
        ui = ('<?xml version="1.0"?>\n<recovery>\n\t<include>\n\t\t<xmlfile name="portrait.xml"/>\n'
              '\t</include>\n</recovery>\n')
        portrait = '<?xml version="1.0"?>\n<recovery>\n\t<pages>\n\t\t<page name="main2">\n\t\t</page>\n\t</pages>\n</recovery>\n'
        ents = [cpio_entry(1, 0o040755, "twres"), cpio_entry(2, 0o100644, "twres/ui.xml", ui.encode()),
                cpio_entry(3, 0o100644, "twres/portrait.xml", portrait.encode()),
                cpio_entry(4, 0o040755, "twres/images"),
                cpio_entry(5, 0o100750, "init.recovery.kirin710.rc", b"on boot\n    start fixlinks\n"),
                cpio_entry(6, 0o040755, "system"), cpio_entry(7, 0o040755, "system/bin"),
                cpio_entry(8, 0o100755, "system/bin/recovery",
                           b"TWRP exportvar importvar /tmp/inetrec/vars runapp /tmp/inetrec/app.log"),
                cpio_entry(9, 0o040755, "licenses")]
        for i, n in enumerate(("GPL-2.0.txt", "LGPL-2.1.txt", "Apache-2.0.txt")):
            ents.append(cpio_entry(20 + i, 0o100644, "licenses/" + n, b"licence"))
        ents.append(cpio_entry(99, 0, "TRAILER!!!"))
        rd = gzip.compress(pack.ss.write_cpio(ents), mtime=0)
        hdr = pack.bootimg.HDR.pack(b"ANDROID!", 0, 0x10008000, len(rd), 0x11000000, 0, 0, 0x10000100, 2048, 0,
                                    0, b"", b"", b"\0" * 32, b"")
        img = hdr + b"\0" * (2048 - len(hdr)) + rd + b"\0" * ((2048 - len(rd) % 2048) % 2048)
        self.base = os.path.join(self.d, "base.img")
        with open(self.base, "wb") as f:
            f.write(img)
        self.tools = os.path.join(self.d, "tools")
        os.makedirs(self.tools + "/licenses")
        for t in pack.TOOLS:
            with open(f"{self.tools}/{t}", "wb") as f:
                f.write(fake_elf() + t.encode())
        with open(self.tools + "/cacert.pem", "w") as f:
            f.write("-----BEGIN CERTIFICATE-----\nx\n-----END CERTIFICATE-----\n" * 60)
        with open(self.tools + "/tools.json", "w") as f:
            f.write("{}\n")
        for n in ("README.txt", "curl-COPYING.txt", "jq-COPYING.txt", "wpa_supplicant-COPYING.txt"):
            with open(f"{self.tools}/licenses/{n}", "w") as f:
                f.write("x\n")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_pack_check_relogo(self):
        out = os.path.join(self.d, "out.img")
        pack.main(["pack", self.base, out, "--tools", self.tools, "--build-epoch", "1800000000"])
        rep = pack.check_image(out, self.tools, default_logo=True)
        self.assertTrue(rep["recovery_has_exportvar_importvar"])
        self.assertTrue(rep["recovery_has_runapp"])
        self.assertEqual(rep["apps_lock"]["status"], pack.parse_apps_lock(slurp(pack.APPS_LOCK))["status"])
        self.assertLessEqual(rep["image_bytes"], 33554432)
        _o, _h, _rd, ents = pack.ss.read_image(out)
        by = {e[1].decode(): e for e in ents}
        self.assertIn(b'<page name="twrp_main">', by["twres/portrait.xml"][2])
        self.assertIn(b'<xmlfile name="inetrec.xml"/>', by["twres/ui.xml"][2])
        self.assertTrue(by["init.recovery.kirin710.rc"][2].endswith(b"import /init.inetrec.rc\n"))
        self.assertEqual(by["inetrec/etc/build-epoch"][2], b"1800000000\n")
        self.assertEqual(by["inetrec/etc/apps.lock"][2], slurp(pack.APPS_LOCK, "rb"))
        self.assertEqual(by["inetrec/bin/inetrec"][0][1], 0o100755)
        self.assertEqual(by["inetrec/ui/empty"][0][1], 0o040755)
        with zipfile.ZipFile(io.BytesIO(by["inetrec/engine/verify.zip"][2])) as z:
            ub = z.read("META-INF/com/google/android/update-binary").decode()
        self.assertIn('inetrec zip verify "$2" "$3"', ub)
        self.assertEqual(pack.step_zip("verify"), pack.step_zip("verify"))  # reproducible
        # packing twice is refused
        with self.assertRaises(SystemExit):
            pack.main(["pack", out, os.path.join(self.d, "again.img"), "--tools", self.tools])
        # relogo changes only the logo; the public check then refuses it
        from PIL import Image
        logo = os.path.join(self.d, "logo.png")
        Image.new("RGB", (1200, 300), (10, 20, 30)).save(logo)
        out2 = os.path.join(self.d, "relogo.img")
        pack.main(["relogo", out, out2, "--logo", logo])
        _o, _h, _rd, ents2 = pack.ss.read_image(out2)
        by2 = {e[1].decode(): e for e in ents2}
        self.assertEqual(set(by2), set(by))
        for n in by:
            if n != "twres/images/inetrec_logo.png":
                self.assertEqual(by2[n][2], by[n][2], n)
        b = by2["twres/images/inetrec_logo.png"][2]
        self.assertEqual(struct.unpack(">II", b[16:24]), (600, 150))
        with self.assertRaises(SystemExit):
            pack.check_image(out2, default_logo=True)

    def test_spare_gate(self):
        out = os.path.join(self.d, "out.img")
        pack.main(["pack", self.base, out, "--tools", self.tools, "--build-epoch", "1800000000"])
        self.assertGreaterEqual(pack.check_image(out, self.tools, default_logo=True)["spare_bytes"], pack.MIN_SPARE_BYTES)
        self.assertEqual(pack.MIN_SPARE_BYTES, 2 * 2 ** 20)
        size = os.path.getsize(out)
        with open(out, "ab") as f:  # fits the partition, but leaves less than 2 MiB free
            f.write(b"\0" * (pack.ERECOVERY_RAMDISK_BYTES - pack.MIN_SPARE_BYTES + 2048 - size))
        with self.assertRaises(SystemExit) as cm:
            pack.check_image(out, self.tools, default_logo=True)
        self.assertIn("spare", str(cm.exception))
        self.assertIn("test $((33554432 - size)) -ge 2097152", slurp(WORKFLOW))

    def test_unpatched_recovery_refused(self):
        for rec in (b"TWRP", b"TWRP exportvar importvar /tmp/inetrec/vars"):  # no 0003; 0003 without 0004
            _o, h, _rd, ents = pack.ss.read_image(self.base)
            for e in ents:
                if e[1] == b"system/bin/recovery":
                    e[2] = rec
            rd = gzip.compress(pack.ss.write_cpio(ents), mtime=0)
            unpatched = os.path.join(self.d, "unpatched.img")
            with open(unpatched, "wb") as f:
                f.write(pack.bootimg.build(slurp(self.base, "rb"), rd))
            with self.assertRaises(SystemExit):
                pack.main(["pack", unpatched, os.path.join(self.d, "o.img"), "--tools", self.tools])

    def test_apps_lock_must_be_the_repo_file(self):
        out = os.path.join(self.d, "out.img")
        pack.main(["pack", self.base, out, "--tools", self.tools, "--build-epoch", "1800000000"])
        _o, h, _rd, ents = pack.ss.read_image(out)
        for e in ents:
            if e[1] == b"inetrec/etc/apps.lock":
                e[2] = re.sub(rb"status=\w+", b"status=x", e[2])
        rd = gzip.compress(pack.ss.write_cpio(ents), mtime=0)
        bad = os.path.join(self.d, "badlock.img")
        with open(bad, "wb") as f:
            f.write(pack.bootimg.build(slurp(out, "rb"), rd))
        with self.assertRaises(SystemExit) as cm:
            pack.check_image(bad, self.tools)
        self.assertIn("apps.lock", str(cm.exception))

    def test_too_big_refused(self):
        with open(f"{self.tools}/curl", "ab") as f:
            f.write(os.urandom(34 * 2 ** 20))
        with self.assertRaises(SystemExit):
            pack.main(["pack", self.base, os.path.join(self.d, "big.img"), "--tools", self.tools])


# ------------------------------------------------------------------ stock eRecovery pins

class StockErecovery(unittest.TestCase):
    def setUp(self):
        self.js = load(os.path.join(REPO, "scripts", "twrp", "jkm_stock.py"), "jkm_stock")

    def test_pins_agree(self):
        P = self.js.PINS
        # 9.1.0.373: hashed from Huawei's package; eRecovery items equal the recovery/kernel ones
        self.assertEqual(P["ERECOVERY_RAMDIS"], P["RECOVERY_RAMDISK"])
        self.assertEqual(P["ERECOVERY_VENDOR"], P["RECOVERY_VENDOR"])
        engine = slurp(ENGINE)
        self.assertIn(f"STOCK_KERNEL_SHA={P['ERECOVERY_KERNEL']}\n", engine)
        doc = slurp(os.path.join(REPO, "docs", "releases", "jkm-lx2-internet-recovery.md"))
        self.assertIn(P["ERECOVERY_RAMDIS"], doc)
        self.assertIn("jkm_stock.py erecovery", doc)

    def test_update_app_walk_finds_erecovery_items(self):
        def item(name, data):
            hdr = struct.pack("<III8sII16s16s16s16sHHH", 0xA55AAA55, 98 + 4, 1, b"HW7x27", 0, len(data),
                              b"2021.12.01", b"00.00.00", name.encode().ljust(16, b"\0"), b"", 0, 0x1000, 0)
            pad = (4 - (98 + 4 + len(data)) % 4) % 4
            return hdr + b"\0" * 4 + data + b"\0" * pad
        blob = b"\0" * 92 + b"".join(item(n, d) for n, d in (
            ("KERNEL", b"k" * 10), ("ERECOVERY_KERNEL", b"k" * 10), ("ERECOVERY_RAMDIS", b"r" * 7),
            ("ERECOVERY_VENDOR", b"v" * 5), ("ERECOVERY_VBMETA", b"m" * 3), ("SUPER", b"s" * 9)))
        got = self.js.update_app_items(io.BytesIO(blob), set(self.js.ERECOVERY_ITEMS))
        self.assertEqual(got["ERECOVERY_RAMDIS"], b"r" * 7)
        self.assertEqual(sorted(got), sorted(self.js.ERECOVERY_ITEMS))


# ------------------------------------------------------------------ workflow

class Workflow(unittest.TestCase):
    def setUp(self):
        self.text = slurp(WORKFLOW)

    def test_dispatch_only_and_publish_off_by_default(self):
        self.assertRegex(self.text, r"\n  workflow_dispatch:\n    inputs:\n      publish:\n")
        m = re.search(r"\n      publish:\n((?:        .*\n)+)", self.text)
        self.assertIn("type: boolean", m.group(1))
        self.assertIn("default: false", m.group(1))
        # the push trigger only registers the workflow: every job runs on workflow_dispatch only
        self.assertRegex(self.text, r"\n  push:\n    paths:\n      - \"\.github/workflows/jkm-lx2-internet-recovery\.yml\"\n")
        jobs = re.findall(r"\n  ([a-z_-]+):\n(?:    .*\n)*?    runs-on:", self.text)
        self.assertEqual(sorted(jobs), ["build", "publish", "tools"])
        self.assertEqual(self.text.count("if: ${{ github.event_name == 'workflow_dispatch' }}"), 2)
        self.assertIn("if: ${{ github.event_name == 'workflow_dispatch' && inputs.publish }}", self.text)

    def test_least_privilege(self):
        # read-only token everywhere; write only in the publish job, which needs the build job
        self.assertRegex(self.text, r"\npermissions:\n  contents: read\n")
        self.assertEqual(self.text.count("contents: write"), 1)
        pub = self.text[self.text.index("\n  publish:\n"):]
        self.assertIn("    needs: build\n", pub)
        self.assertIn("    permissions:\n      contents: write\n", pub)
        self.assertNotIn("\n  tools:\n", pub)
        self.assertNotIn("\n  build:\n", pub)
        self.assertEqual(self.text.count("uses: actions/checkout@"), 3)
        self.assertEqual(self.text.count("persist-credentials: false"), 3)
        self.assertEqual(self.text.count("GH_TOKEN"), 1)
        self.assertGreater(self.text.index("GH_TOKEN"), self.text.index("\n  publish:\n"))

    def test_publishes_only_its_prerelease(self):
        self.assertIn("  TAG: jkm-lx2-internet-recovery\n", self.text)
        pub = re.search(r"- name: Publish pre-release.*", self.text, re.S).group(0)
        self.assertIn("if: ${{ inputs.publish }}", pub)
        self.assertRegex(pub, r'publish-release\.sh "\$TAG" \\\n\s+".*" \\\n\s+"\$RUNNER_TEMP/notes\.md" "\$OUT" true false')
        self.assertEqual(self.text.count("publish-release.sh"), 1)
        self.assertEqual(self.text.count("gh api -X PATCH"), 1)
        self.assertIn('refs/tags/$TAG"', pub)
        for forbidden in ("ota/", "pixel-experience-jkm-lx2.json", "gh release delete ", "git push", "--latest=true",
                          "releases/latest"):
            self.assertNotIn(forbidden, self.text, forbidden)

    def test_size_checked(self):
        self.assertIn('test "$size" -le 33554432', self.text)
        self.assertEqual(pack.ERECOVERY_RAMDISK_BYTES, 33554432)
        self.assertIn("pack_inetrec.py\" check \"$IMG\" --tools \"$TOOLS\" --default-logo",
                      slurp(os.path.join(REPO, "scripts", "inetrec", "build-inetrec.sh")))


if __name__ == "__main__":
    unittest.main()
