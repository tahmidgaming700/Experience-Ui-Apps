"""Tests for Internet Recovery's Help pages (the recovery guide).

  python3 -m unittest discover -s tests/twrp -p 'test_recovery_help.py' -v

The engine tests run twrp/inetrec/ramdisk/inetrec/bin/inetrec under the host's busybox with a
fake curl (no network) that serves files from a temporary "web" folder. They need busybox and
jq on PATH (skipped otherwise). The contract tests check that scripts/inetrec/guide_contract.py
(used by pack_inetrec.py and the website) and the engine's guide.jq accept the same files.
"""
import copy
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
INETREC = os.path.join(REPO, "twrp", "inetrec")
RD = os.path.join(INETREC, "ramdisk", "inetrec")
ENGINE = os.path.join(RD, "bin", "inetrec")
GUIDE_JQ = os.path.join(RD, "lib", "guide.jq")
SNAPSHOT = os.path.join(RD, "etc", "guide.json")
HELP_CONF = os.path.join(RD, "etc", "help.conf")
THEME = os.path.join(INETREC, "theme", "inetrec.xml")
BUSYBOX = shutil.which("busybox")
JQ = shutil.which("jq")
SLOTS, BUCKET = 60, 12


def slurp(path, mode="r"):
    with open(path, mode) as f:
        return f.read()


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gc = load(os.path.join(REPO, "scripts", "inetrec", "guide_contract.py"), "guide_contract")
pack = load(os.path.join(REPO, "scripts", "inetrec", "pack_inetrec.py"), "pack_inetrec")
tv = load(os.path.join(REPO, "scripts", "twrp", "twres_validate.py"), "twres_validate")
BASE = gc.BASE_URL
WEBDIR = "tahmidgaming700.github.io/lineageos-web-hub/recovery"


def guide(n=3, updated="2026-12-31", **top):
    g = {"format": 1, "title": "Internet Recovery guide", "updated": updated, "web": BASE, "topics": []}
    for i in range(n):
        tid = ("wifi", "troubleshooting", "about")[i] if i < 3 else f"topic-{i}"
        g["topics"].append({"id": tid, "title": f"Topic {i + 1} ({tid})", "summary": "Short.",
                            "text": f"First line of {tid}.\nSecond line.\n\n- item one\n- item two",
                            "web": BASE + "#" + tid})
    g.update(top)
    return g


def dump(g):
    return json.dumps(g, indent=1).encode()


FAKE_CURL = r'''#!/bin/sh
# fake curl for the Help tests: no network; files from $FAKE_DIR/web/<host>/<path>
echo "curl $*" >> "$FAKE_DIR/curl.log"
cfg=""; out=""; proto=""; predir=""
while [ $# -gt 0 ]; do
  case "$1" in
    -K) cfg=$2; shift ;;
    -o) out=$2; shift ;;
    -w) echo "w $2" >> "$FAKE_DIR/curl.log"; shift ;;
    --proto) proto=$2; shift ;;
    --proto-redir) predir=$2; shift ;;
    --cacert|-A|--connect-timeout|--dns-servers|--dns-interface|--max-redirs|--max-time|--max-filesize) shift ;;
    -k|--insecure|-L|--location) echo "FORBIDDEN $1" >> "$FAKE_DIR/curl.log"; exit 99 ;;
    -*) ;;
    *) echo "URL ON ARGV $1" >> "$FAKE_DIR/curl.log"; exit 97 ;;
  esac
  shift
done
{ [ "$proto" = "=https" ] && [ "$predir" = "=https" ]; } || { echo "NOT HTTPS ONLY" >> "$FAKE_DIR/curl.log"; exit 98; }
grep -qx globoff "$cfg" || echo "NO GLOBOFF" >> "$FAKE_DIR/curl.log"
url=$(sed -n 's/^url = "\(.*\)"$/\1/p' "$cfg")
echo "$url" >> "$FAKE_DIR/urls.log"
# what -w '%{stderr}%{http_code} %{redirect_url}\n' prints
wout() { printf '%s %s\n' "$1" "$2" >&2; }
if [ -n "${FAKE_RC:-}" ]; then wout 000 ""; exit "$FAKE_RC"; fi
f="$FAKE_DIR/web/${url#https://}"
if [ -f "$f.redirect" ]; then wout 301 "$(cat "$f.redirect")"; exit 0; fi
if [ -f "$f" ]; then
  # a reader that stops early (the engine's cut) ends the write: curl then exits 23
  if [ "$out" = - ]; then cat "$f"; else cat "$f" > "$out"; fi || { echo "CUT" >> "$FAKE_DIR/curl.log"; wout 200 ""; exit 23; }
  wout 200 ""; exit 0
fi
wout 404 ""; exit 0
'''


# ------------------------------------------------------------------ the contract

class Contract(unittest.TestCase):
    def test_snapshot_and_address(self):
        self.assertEqual(gc.problems(slurp(SNAPSHOT, "rb")), [])
        self.assertEqual([x for x in slurp(HELP_CONF).splitlines() if x.startswith("url=")], ["url=" + gc.GUIDE_URL])
        self.assertEqual(gc.GUIDE_URL, "https://tahmidgaming700.github.io/lineageos-web-hub/recovery/guide.json")
        pack.check_guide(slurp(SNAPSHOT, "rb"), slurp(HELP_CONF, "rb"))
        g = json.loads(slurp(SNAPSHOT))
        ids = [t["id"] for t in g["topics"]]
        # "Help for this" on the error page opens these (or falls back to wifi, then troubleshooting)
        for tid in ("wifi-problems", "wifi", "usb-network", "troubleshooting"):
            self.assertIn(tid, ids)
        self.assertEqual(pack.branding_problems(slurp(SNAPSHOT)), [])
        self.assertNotRegex(slurp(SNAPSHOT), r"(?i)\bmac ?os\b")

    def test_rules(self):
        self.assertEqual(gc.problems(dump(guide())), [])
        self.assertEqual(gc.problems(dump(guide(24))), [])
        for bad in bad_guides():
            self.assertTrue(gc.problems(bad), bad[:200])
        g = guide(); g["extra"] = {"anything": ["é"]}; g["topics"][0]["more"] = 1
        self.assertEqual(gc.problems(dump(g)), [])      # unknown keys are ignored
        for ok in good_guides():
            self.assertEqual(gc.problems(ok), [], ok[-200:])
        self.assertEqual(gc.web_for(BASE + "#wifi"), BASE + "#wifi")
        self.assertEqual(gc.web_for(BASE + "wifi.html"), BASE + "wifi.html")
        for w in ("https://evil.example/", BASE + "a%20b", BASE + "../x", BASE + "a?b=c", "http://x/", None, BASE + "A"):
            self.assertEqual(gc.web_for(w), BASE, w)


def bad_guides():
    out = []

    def m(fn):
        g = guide()
        fn(g)
        out.append(dump(g))
    m(lambda g: g.update(format=2))
    m(lambda g: g.update(format="1"))
    m(lambda g: g.update(format=True))
    m(lambda g: g.pop("format"))
    m(lambda g: g.update(title=""))
    m(lambda g: g.update(title="x" * 81))
    m(lambda g: g.update(updated="20-12-2026"))
    m(lambda g: g.update(web="https://evil.example/"))
    m(lambda g: g.update(topics=[]))
    m(lambda g: g.update(topics={}))
    m(lambda g: g.update(topics=guide(25)["topics"]))
    m(lambda g: g["topics"].append(copy.deepcopy(g["topics"][0])))           # id twice
    m(lambda g: g["topics"][0].update(id="Wifi"))
    m(lambda g: g["topics"][0].update(id="a" * 33))
    m(lambda g: g["topics"][0].update(id="../x"))
    m(lambda g: g["topics"][0].update(title="x" * 49))
    m(lambda g: g["topics"][0].update(summary="x" * 81))
    m(lambda g: g["topics"][0].update(text=""))
    m(lambda g: g["topics"][0].update(text="x" * 6001))
    m(lambda g: g["topics"][0].update(text="tab\there"))
    m(lambda g: g["topics"][0].update(text="bell\x07"))
    m(lambda g: g["topics"][0].update(title="new\nline"))
    m(lambda g: g["topics"][0].update(title="caf\u00e9"))
    m(lambda g: g["topics"][0].pop("web"))
    m(lambda g: g["topics"][0].update(web=7))
    m(lambda g: g["topics"].__setitem__(0, "not an object"))
    out.append(b"[1, 2]")
    out.append(b"{not json")
    out.append(dump(guide()).replace(b'"Short."', '"Caf\u00e9."'.encode()))  # a raw non-ASCII byte
    out.append(b"\xef\xbb\xbf" + dump(guide()))                                # BOM
    out.append(dump(guide(text_pad="x" * 99000)))                              # larger than 96 KiB
    # several JSON documents in one file (jq would read each one on its own)
    out.append(dump(guide()) + b"{}")
    out.append(dump(guide()) + b"\n" + dump(guide(format=7)))
    out.append(dump(guide()) + b" 5")
    out.append(dump(guide()) + b"\n" + dump(guide()))
    # unknown keys: nested too deep for the phone's jq, numbers jq and Python read differently
    out.append(dump(guide(extra=nested(64))))                                   # 65 levels
    # written as text: json.dumps recurses once per level and Python 3.12 stops near 1000
    out.append(dump(guide(extra=0)).replace(b'"extra": 0', b'"extra": ' + nested_text(1500)))
    for num in (b"NaN", b"nan", b"-NaN", b"Infinity", b"-Infinity", b"1e1000", b"9" * 400):
        out.append(dump(guide(extra=0)).replace(b'"extra": 0', b'"extra": ' + num))
    return out


def nested(levels):
    v = 1
    for _ in range(levels):
        v = {"k": v}
    return v


def nested_text(levels):
    return b'{"k":' * levels + b"1" + b"}" * levels


def good_guides():
    """Valid guides beyond the plain ones: unknown keys at the limits."""
    return [dump(guide(extra=nested(63))),                                    # 64 levels: allowed
            dump(guide(extra=0)).replace(b'"extra": 0', b'"extra": 1e300'),
            dump(guide(extra=[-1e300, 0.5, True, None, "x"])),
            dump(guide()) + b"\n\n"]                                         # white space after it


# ------------------------------------------------------------------ engine

class EngineBase(unittest.TestCase):
    """A fake recovery root, microSD card and web folder; no tests of its own."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="inetrec-help-")
        t = self.tmp
        self.R, self.T, self.SD, self.F = (os.path.join(t, d) for d in ("root", "tmp", "sd", "fake"))
        for d in (self.R + "/bin", self.R + "/etc", self.R + "/lib", self.SD, self.T, self.F + "/web/" + WEBDIR):
            os.makedirs(d)
        os.symlink(BUSYBOX, self.R + "/bin/busybox")
        os.symlink(JQ, self.R + "/bin/jq")
        with open(self.R + "/bin/curl", "w") as f:
            f.write(FAKE_CURL)
        os.chmod(self.R + "/bin/curl", 0o755)
        shutil.copy(GUIDE_JQ, self.R + "/lib/guide.jq")
        shutil.copy(HELP_CONF, self.R + "/etc/help.conf")
        shutil.copy(SNAPSHOT, self.R + "/etc/guide.json")
        for name, body in (("cacert.pem", "x\n"), ("build-epoch", "0\n"), ("version", "test\n")):
            with open(self.R + "/etc/" + name, "w") as f:
                f.write(body)
        self.connect()
        self.builtin_date = json.loads(slurp(SNAPSHOT))["updated"]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def connect(self, lease="192.168.1.5/24"):
        for n, v in (("iface", "wlan0"), ("dns", "192.0.2.53"), ("lease", lease)):
            with open(f"{self.T}/{n}", "w") as f:
                f.write(v + "\n")

    def serve(self, body, path="guide.json"):
        p = os.path.join(self.F, "web", WEBDIR, path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(body if isinstance(body, bytes) else dump(body))

    def redirect(self, to, path="guide.json"):
        with open(os.path.join(self.F, "web", WEBDIR, path + ".redirect"), "w") as f:
            f.write(to)

    def env(self, **extra):
        e = {"PATH": "/usr/bin:/bin", "INETREC_ROOT": self.R, "INETREC_TMP": self.T, "INETREC_SD": self.SD,
             "INETREC_NO_SETTIME": "1", "INETREC_NO_MOUNT": "1", "FAKE_DIR": self.F}
        e.update(extra)
        return e

    def run_engine(self, *args, **extra):
        return subprocess.run([BUSYBOX, "sh", ENGINE] + list(args), env=self.env(**extra), capture_output=True,
                              text=True, timeout=120, cwd=self.tmp)

    def step(self, name="help_get", want=None, **extra):
        if want is not None:
            self.var("tw_inetrec_helpwant", want)
        r = self.run_engine("run", name, **extra)
        return r, r.stdout + r.stderr

    def var(self, name, value):
        os.makedirs(self.T + "/vars", mode=0o700, exist_ok=True)
        with open(f"{self.T}/vars/{name}", "w") as f:
            f.write(value)

    def out(self, name):
        try:
            return slurp(f"{self.T}/vars/{name}.out").rstrip("\n")
        except FileNotFoundError:
            return None

    def curl_log(self):
        p = os.path.join(self.F, "curl.log")
        return slurp(p) if os.path.exists(p) else ""

    def topics(self):
        return sorted(os.listdir(self.T + "/ui/help"))

    def lines(self):
        return [self.out(f"tw_inetrec_hl{i:02d}") for i in range(1, SLOTS + 1)]

    def assert_builtin(self, r, ui, reason):
        self.assertEqual(r.returncode, 0, ui)
        st = self.out("tw_inetrec_hstatus")
        self.assertEqual(st, f"Showing the built-in guide (saved {self.builtin_date}). "
                             f"The online guide could not be read: {reason}.", ui)
        self.assertEqual(slurp(self.T + "/help/guide.json"), slurp(SNAPSHOT))
        self.assertEqual(len(self.topics()), len(json.loads(slurp(SNAPSHOT))["topics"]))
        self.assertFalse(os.path.exists(self.T + "/help/dl.json"))
        self.assertFalse(os.path.exists(self.T + "/help/online.json"))


@unittest.skipUnless(BUSYBOX and JQ, "busybox and jq needed")
class Engine(EngineBase):
    # -- reading the live guide

    def test_online_guide(self):
        self.serve(guide(3))
        r, ui = self.step()
        self.assertEqual(r.returncode, 0, ui)
        self.assertEqual(self.out("tw_inetrec_hstatus"), "Online guide, updated 2026-12-31.")
        self.assertEqual(self.out("tw_inetrec_hsrc"), "Online guide, updated 2026-12-31")
        self.assertEqual(self.topics(), ["01  Topic 1 (wifi)", "02  Topic 2 (troubleshooting)", "03  Topic 3 (about)"])
        log = self.curl_log()
        for want in ("--proto =https --proto-redir =https", "--max-filesize 98304", "--max-redirs 0",
                     "--max-time 20", "--connect-timeout 10", "-K ", "w %{stderr}%{http_code} %{redirect_url}"):
            self.assertIn(want, log)
        for bad in ("URL ON ARGV", "NOT HTTPS ONLY", "FORBIDDEN", "NO GLOBOFF", "guide.json "):
            self.assertNotIn(bad, log)
        self.assertEqual(slurp(self.F + "/urls.log").split(), [gc.GUIDE_URL])
        self.assertFalse(os.path.exists(self.T + "/help/curl.cfg"))          # the config file is removed
        self.assertEqual(os.stat(self.T + "/help").st_mode & 0o777, 0o700)
        # read once per session: the next Help uses the copy; Refresh asks again
        self.step()
        self.assertEqual(len(slurp(self.F + "/urls.log").split()), 1)
        self.serve(guide(2, updated="2027-01-02"))
        r, ui = self.step("help_refresh")
        self.assertEqual(r.returncode, 0, ui)
        self.assertEqual(len(slurp(self.F + "/urls.log").split()), 2)
        self.assertEqual(self.out("tw_inetrec_hstatus"), "Online guide, updated 2027-01-02.")
        self.assertEqual(len(self.topics()), 2)

    def test_not_connected(self):
        for n in ("iface", "dns"):
            os.remove(f"{self.T}/{n}")
        self.serve(guide())
        r, ui = self.step()
        self.assert_builtin(r, ui, "not connected")
        self.assertEqual(self.curl_log(), "")
        self.assertEqual(self.out("tw_inetrec_hsrc"), f"Built-in guide, saved {self.builtin_date}")

    def test_redirects(self):
        # the same host: followed by hand (never curl -L), the address re-checked
        self.serve(guide(), "v2/guide.json")
        self.redirect("https://tahmidgaming700.github.io/lineageos-web-hub/recovery/v2/guide.json")
        r, ui = self.step()
        self.assertEqual(self.out("tw_inetrec_hstatus"), "Online guide, updated 2026-12-31.", ui)
        self.assertEqual(len(slurp(self.F + "/urls.log").split()), 2)
        for to, why in (("https://evil.example/guide.json", "it redirected to another site"),
                        ("http://tahmidgaming700.github.io/lineageos-web-hub/recovery/guide.json",
                         "it redirected to an address that is not https"),
                        ("https://tahmidgaming700.github.io/a?b=\"c\"", "it redirected to an address this recovery does not follow"),
                        ("https://tahmidgaming700.github.io.evil.example/guide.json", "it redirected to another site")):
            shutil.rmtree(self.T + "/help")
            self.redirect(to)
            r, ui = self.step()
            self.assert_builtin(r, ui, why)
        shutil.rmtree(self.T + "/help")
        self.redirect("https://tahmidgaming700.github.io/lineageos-web-hub/recovery/guide.json")  # a loop
        r, ui = self.step()
        self.assert_builtin(r, ui, "too many redirects")
        self.assertEqual(len(slurp(self.F + "/urls.log").split()), 2 + 4 + 4)

    def test_size_cap(self):
        g = guide()
        g["padding"] = "x" * 1200000                 # valid JSON, but too big: the read stops at 96 KiB + 1
        self.serve(g)
        r, ui = self.step()
        self.assert_builtin(r, ui, "the file is larger than 96 KiB")
        self.assertIn("CUT", self.curl_log())
        shutil.rmtree(self.T + "/help")
        r, ui = self.step(FAKE_RC="63")              # curl's own --max-filesize refusal
        self.assert_builtin(r, ui, "the file is larger than 96 KiB")
        # exactly 96 KiB is fine
        g = guide()
        g["padding"] = ""
        g["padding"] = "x" * (98304 - len(dump(g)))
        self.assertEqual(len(dump(g)), 98304)
        self.serve(g)
        shutil.rmtree(self.T + "/help")
        self.step()
        self.assertEqual(self.out("tw_inetrec_hstatus"), "Online guide, updated 2026-12-31.")

    def test_refusals(self):
        cases = [
            (b"{not json", "it is not valid JSON"),
            (dump(guide(format=2)), "it is in another format (not 1); a newer recovery may read it"),
            (dump(guide()).replace(b'"Short."', '"Caf\u00e9."'.encode()), "the file is not plain ASCII text"),
            (dump(guide()).replace(b'"Short."', b'"Caf\\u00e9."'), "it is not a valid guide (topic 1 summary has "
                                                                  "characters other than printable ASCII)"),
            (dump(guide(25)), "it is not a valid guide (topics is not a list of 1..24 topics)"),
            (dump(guide(web="https://evil.example/")), "it is not a valid guide (web is not the guide's address)"),
            (b"", "the file is empty"),
        ]
        for body, why in cases:
            shutil.rmtree(self.T + "/help", ignore_errors=True)
            self.serve(body)
            r, ui = self.step()
            self.assert_builtin(r, ui, why)

    def test_one_document_only(self):
        # a valid guide followed by anything: refused, not cached, Help keeps working
        for tail in (b"{}", b"\n" + dump(guide(format=2)), b" 5", b"\n" + dump(guide(30)), b" {not"):
            shutil.rmtree(self.T + "/help", ignore_errors=True)
            self.serve(dump(guide()) + tail)
            r, ui = self.step()
            self.assert_builtin(r, ui, "it is not valid JSON")
            self.step(FAKE_RC="6")                   # not cached: offline use gets the built-in copy too
            self.assertFalse(os.path.exists(self.T + "/help/online.json"))

    def test_online_copy_that_cannot_be_listed_is_dropped(self):
        # if listing the topics of an accepted online copy fails, Help falls back to the built-in copy
        os.remove(self.R + "/bin/jq")
        with open(self.R + "/bin/jq", "w") as f:
            f.write('#!/bin/sh\nfor a; do last=$a; done\n'
                    'case " $* " in *" mode list "*) grep -q 2026-12-31 "$last" && exit 5 ;; esac\n'
                    f'exec {JQ} "$@"\n')
        os.chmod(self.R + "/bin/jq", 0o755)
        self.serve(guide())
        r, ui = self.step()
        self.assert_builtin(r, ui, "its topics could not be listed")
        self.assertEqual(len(slurp(self.F + "/urls.log").split()), 1)
        self.step()                                  # not tried again on this connection
        self.assertEqual(len(slurp(self.F + "/urls.log").split()), 1)
        self.assertIn("(tap Refresh to try again)", self.out("tw_inetrec_hstatus"))

    def test_refresh_offline_keeps_the_copy_read_earlier(self):
        self.serve(guide())
        r, ui = self.step()
        self.assertEqual(self.out("tw_inetrec_hstatus"), "Online guide, updated 2026-12-31.", ui)
        for n in ("iface", "dns"):
            os.remove(f"{self.T}/{n}")
        r, ui = self.step("help_refresh")
        self.assertEqual(r.returncode, 0, ui)
        self.assertEqual(self.out("tw_inetrec_hstatus"), "Online guide read earlier (updated 2026-12-31); it could not "
                                                         "be read again: not connected.")
        self.assertEqual(json.loads(slurp(self.T + "/help/guide.json"))["updated"], "2026-12-31")
        self.assertEqual(len(slurp(self.F + "/urls.log").split()), 1)

    def test_network_errors_are_named(self):
        for rc, why in (("6", "the website's name could not be found (DNS)"), ("7", "the website could not be reached"),
                        ("28", "the website did not answer in time"),
                        ("60", "the secure connection failed (certificate, or the clock is wrong)")):
            shutil.rmtree(self.T + "/help", ignore_errors=True)
            r, ui = self.step(FAKE_RC=rc)
            self.assert_builtin(r, ui, why)
        shutil.rmtree(self.T + "/help", ignore_errors=True)
        r, ui = self.step()                          # nothing served: 404
        self.assert_builtin(r, ui, "the website answered HTTP 404")

    def test_failure_is_not_retried_on_the_same_connection(self):
        r, ui = self.step(FAKE_RC="6")
        self.assertEqual(len(slurp(self.F + "/urls.log").split()), 1)
        self.serve(guide())
        r, ui = self.step()                          # same connection: no new try
        self.assertEqual(len(slurp(self.F + "/urls.log").split()), 1)
        self.assertIn("(tap Refresh to try again)", self.out("tw_inetrec_hstatus"))
        self.connect(lease="10.0.0.7/8")             # another connection: tried again
        r, ui = self.step()
        self.assertEqual(len(slurp(self.F + "/urls.log").split()), 2)
        self.assertEqual(self.out("tw_inetrec_hstatus"), "Online guide, updated 2026-12-31.")
        # Refresh that fails keeps the copy read before
        r, ui = self.step("help_refresh", FAKE_RC="28")
        self.assertEqual(r.returncode, 0, ui)
        self.assertEqual(self.out("tw_inetrec_hstatus"), "Online guide read earlier (updated 2026-12-31); it could not "
                                                         "be read again: the website did not answer in time.")
        self.assertEqual(json.loads(slurp(self.T + "/help/guide.json"))["updated"], "2026-12-31")

    def test_damaged_builtin_guide_stops(self):
        with open(self.R + "/etc/guide.json", "w") as f:
            f.write('{"format": 1}')
        r, ui = self.step()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("The guide built into this recovery is damaged", self.out("tw_inetrec_err"))
        os.remove(self.R + "/etc/help.conf")
        shutil.copy(SNAPSHOT, self.R + "/etc/guide.json")
        r, ui = self.step()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("help.conf", self.out("tw_inetrec_err"))

    # -- topics

    def pick(self, idx):
        name = next(n for n in self.topics() if n.startswith(f"{idx:02d}  "))
        self.var("tw_inetrec_helpsel", self.T + "/ui/help/" + name)
        r = self.run_engine("help-topic")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.T + "/vars/tw_inetrec_helpsel"))   # consumed

    def test_topic_from_the_list(self):
        self.serve(guide(3))
        self.step()
        self.pick(2)
        self.assertEqual(self.out("tw_inetrec_htitle"), "Topic 2 (troubleshooting)")
        self.assertEqual(self.out("tw_inetrec_hid"), "troubleshooting")
        self.assertEqual(self.out("tw_inetrec_hsize"), "1")
        self.assertEqual(self.lines()[:6], ["First line of troubleshooting.", "Second line.", "", "- item one",
                                             "- item two", ""])
        self.assertEqual(set(self.lines()[5:]), {""})
        # a list entry that is not "NN  ..." loads nothing old
        self.var("tw_inetrec_helpsel", self.T + "/ui/help/whatever")
        self.run_engine("help-topic")
        self.assertEqual(self.out("tw_inetrec_htitle"), "Help")
        self.assertEqual(self.lines()[0], "This guide has no page about this.")
        self.assertEqual(self.out("tw_inetrec_hid"), "")

    def test_wanted_topic(self):
        r, ui = self.step(want="wifi")
        self.assertEqual(r.returncode, 0, ui)
        snap = {t["id"]: t for t in json.loads(slurp(SNAPSHOT))["topics"]}
        self.assertEqual(self.out("tw_inetrec_htitle"), snap["wifi"]["title"])
        self.assertEqual(self.out("tw_inetrec_hid"), "wifi")
        self.assertEqual(self.lines()[0], snap["wifi"]["text"].split("\n")[0])
        self.assertFalse(os.path.exists(self.T + "/vars/tw_inetrec_helpwant"))   # consumed
        # not in the guide: the part before "-", else troubleshooting
        self.serve(guide(3))
        for want, got in (("wifi-problems", "wifi"), ("usb-network", "troubleshooting"), ("nope", "troubleshooting")):
            r, ui = self.step("help_refresh", want=want)
            self.assertEqual(r.returncode, 0, ui)
            self.assertEqual(self.out("tw_inetrec_hid"), got, want)
        # not an id at all: nothing is looked up
        r, ui = self.step(want="about\nwifi")             # the first line only
        self.assertEqual(self.out("tw_inetrec_hid"), "about")
        for want in ("../../etc", "wifi;reboot", "#01", "wifi about"):
            r, ui = self.step(want=want)
            self.assertEqual(r.returncode, 0, ui)
            self.assertEqual(self.out("tw_inetrec_htitle"), "Help", want)
            self.assertEqual(self.out("tw_inetrec_hid"), "", want)
            self.assertEqual(self.lines()[0], "This guide has no page about this.")
        # a guide without troubleshooting
        g = guide(3)
        del g["topics"][1]
        self.serve(g)
        r, ui = self.step("help_refresh", want="nope")
        self.assertEqual(self.out("tw_inetrec_htitle"), "Help")
        r, ui = self.step(want="")
        self.assertEqual(r.returncode, 0, ui)

    def test_text_for_twrp_is_clean(self):
        # whatever reaches the engine's copy, the GUI variables get printable ASCII without "%"
        g = guide(2)
        g["topics"][0]["title"] = "100% \x1b[31mred\x07"
        g["topics"][0]["text"] = "a %tw_inetrec_psk% b\tc\x00d\x7f\n{@reboot}\n$(touch PWNED) `touch PWNED2`"
        os.makedirs(self.T + "/help", exist_ok=True)
        with open(self.T + "/help/guide.json", "w") as f:
            json.dump(g, f)
        self.var("tw_inetrec_helpsel", self.T + "/ui/help/01  x")
        self.run_engine("help-topic")
        for v in ["tw_inetrec_htitle"] + [f"tw_inetrec_hl{i:02d}" for i in range(1, SLOTS + 1)]:
            val = self.out(v)
            self.assertNotIn("%", val, v)
            self.assertRegex(val, r"^[ -~]*$", v)
            self.assertNotIn("{@", val, v)
        self.assertEqual(self.out("tw_inetrec_htitle").rstrip(), "100 percent  [31mred")
        self.assertEqual([x.rstrip() for x in self.lines()[:3]],
                         ["a  percenttw_inetrec_psk percent b c d", "{ @reboot}", "$(touch PWNED) `touch PWNED2`"])
        for p in ("PWNED", "PWNED2"):
            self.assertFalse(os.path.exists(os.path.join(self.tmp, p)))
            self.assertFalse(os.path.exists(os.path.join(REPO, p)))

    def test_layout_of_long_topics(self):
        g = guide(3)
        # 80 short sentence lines in 8 paragraphs: too many lines -> sentences of a paragraph joined
        g["topics"][0]["text"] = "\n\n".join("\n".join(f"Sentence {p}.{i}." for i in range(10)) for p in range(8))
        # 70 list items, no blank lines -> joined into 60 lines at most
        g["topics"][1]["text"] = "\n".join(f"- item {i}" for i in range(70))
        # one paragraph of 6000 characters -> split below 3900 at a space
        g["topics"][2]["text"] = ("word " * 1200).strip()
        self.serve(g)
        self.step()
        self.pick(1)
        ls = [x for x in self.lines()]
        self.assertEqual(ls[0], " ".join(f"Sentence 0.{i}." for i in range(10)))
        self.assertEqual(ls[1], "")
        self.assertEqual(self.out("tw_inetrec_hsize"), "2")          # 15 lines -> the 24-line box
        self.pick(2)
        self.assertEqual(self.out("tw_inetrec_hsize"), "5")
        self.assertEqual(self.lines()[0], "- item 0")
        self.assertEqual(self.lines()[57], "- item 57")
        self.assertEqual(self.lines()[58], " ".join(f"- item {i}" for i in range(58, 70)))
        self.assertEqual(self.lines()[59], "")
        self.pick(3)
        parts = [x for x in self.lines() if x]
        self.assertEqual(len(parts), 2)
        self.assertLessEqual(max(map(len, parts)), 3900)
        self.assertEqual(" ".join(parts), ("word " * 1200).strip())
        self.assertEqual(self.out("tw_inetrec_hsize"), "1")

    def test_error_page_topic_per_step(self):
        # "Help for this" opens tw_inetrec_errtopic: the Wi-Fi topic after a network step
        os.makedirs(self.tmp + "/sys/sys/class/net")
        self.assertIn("usb_connect) setout tw_inetrec_errtopic usb-network ;;", slurp(ENGINE))
        # every step names the guide's topic for it; a Wi-Fi start that fails during Connect is
        # "wifi-problems" (wifi_start sets it), the rest of Connect is "wifi"
        self.assertIn("setout tw_inetrec_errtopic wifi-problems\n  wifi_prepare", slurp(ENGINE))
        ids = {t["id"] for t in json.loads(slurp(SNAPSHOT))["topics"]}
        named = set(re.findall(r"setout tw_inetrec_errtopic ([a-z-]+)", slurp(ENGINE)))
        self.assertEqual(named - ids, set())
        self.assertGreaterEqual(named, {"wifi-problems", "wifi", "usb-network", "reinstall", "download-checks",
                                        "repair", "disk-tools", "browser", "videos", "troubleshooting"})
        for step, topic in (("wifi_scan", "wifi-problems"), ("net_down", "wifi"), ("disk_info", "disk-tools"),
                            ("help_get", "troubleshooting"), ("wifi_connect", "wifi"),   # no network picked
                            ("fetch", "reinstall"), ("verify", "download-checks"), ("diag", "repair"),
                            ("video_get", "videos"), ("apps_get", "browser"),
                            ("wifi_connect", "wifi-problems")):                         # Wi-Fi does not start
            if topic == "wifi-problems" and step == "wifi_connect":
                for n, v in (("tw_inetrec_hidden", "1"), ("tw_inetrec_hssid", "net"), ("tw_inetrec_hsec", "open")):
                    self.var(n, v)
            path = os.path.join(self.tmp, "outfd.txt")
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            os.dup2(fd, 43)
            os.close(fd)
            try:
                subprocess.run([BUSYBOX, "sh", ENGINE, "zip", step, "43", "/inetrec/engine/x.zip"],
                               env=self.env(INETREC_SYSROOT=self.tmp + "/sys", INETREC_WIFI_WAIT="0",
                                            INETREC_BYNAME=self.tmp + "/byname"),
                               capture_output=True, text=True, timeout=120, pass_fds=(43,), cwd=self.tmp)
            finally:
                os.close(43)
            self.assertEqual(self.out("tw_inetrec_errtopic"), topic, step)


# ------------------------------------------------------------------ contract: Python and the engine agree

@unittest.skipUnless(BUSYBOX and JQ, "busybox and jq needed")
class ContractAgreement(EngineBase):
    def test_python_and_engine_agree(self):
        cases = [dump(guide()), dump(guide(24)), slurp(SNAPSHOT, "rb")] + good_guides() + bad_guides()
        self.assertTrue(all(gc.problems(b) for b in bad_guides()))
        for body in cases:
            shutil.rmtree(self.T + "/help", ignore_errors=True)
            self.serve(body)
            r, ui = self.step()
            online = (self.out("tw_inetrec_hstatus") or "").startswith("Online guide")
            self.assertEqual(online, gc.problems(body) == [], (body[:120], self.out("tw_inetrec_hstatus")))

    def test_web_address_rule_agrees(self):
        webs = [BASE + "#wifi", BASE + "wifi.html", BASE, BASE + "a_b.c-d#x", "https://evil.example/", BASE + "a%20b",
                BASE + "../x", BASE + "a?b", "http://x/", BASE + "A", BASE + "x" * 81, BASE + "x" * 80]
        g = guide(1)
        for w in webs:
            g["topics"][0]["web"] = w
            with open(self.tmp + "/g.json", "w") as f:
                json.dump(g, f)
            r = subprocess.run([JQ, "-r", "-f", GUIDE_JQ, "--arg", "base", BASE, "--arg", "mode", "topic", "--arg",
                                "sel", "wifi", "--argjson", "slots", "60", self.tmp + "/g.json"],
                               capture_output=True, text=True, check=True)
            self.assertEqual(r.stdout.splitlines()[2], gc.web_for(w), w)


# ------------------------------------------------------------------ theme

class Theme(unittest.TestCase):
    def setUp(self):
        self.xml = slurp(THEME, "rb")
        self.root = ET.fromstring(self.xml)
        self.pages = {p.get("name"): p for p in self.root.iter("page")}

    @staticmethod
    def acts(el):
        return [(a.get("function"), (a.text or "").strip()) for a in el.iter("action") if a.get("function")]

    def test_pages_and_entry_points(self):
        for p in ("inetrec_help", "inetrec_help_topic"):
            self.assertIn(p, self.pages)
        for s in ("help_get", "help_refresh"):
            self.assertIn(s, pack.STEPS)
            self.assertIn(f"    {s}) cmd_help_get", slurp(ENGINE))
        self.assertIn("    help-topic) cmd_help_topic ;;", slurp(ENGINE))
        home = [self.acts(b) for b in self.pages["main2"].findall("button")
                if ("set", "tw_filename=/inetrec/engine/help_get.zip") in self.acts(b)]
        self.assertEqual(len(home), 1)
        self.assertEqual(home[0], [("set", "tw_inetrec_helpwant="), ("exportvar", "tw_inetrec_helpwant"),
                                   ("set", "tw_inetrec_running=Opening the guide..."),
                                   ("set", "tw_inetrec_next=inetrec_help"),
                                   ("set", "tw_filename=/inetrec/engine/help_get.zip"), ("page", "inetrec_step")])
        # the error page: "Help for this" opens the topic the engine named for the failed step
        err = [self.acts(b) for b in self.pages["inetrec_error"].findall("button") if b.findtext("text") == "Help for this"]
        self.assertEqual(err, [[("set", "tw_inetrec_helpwant=%tw_inetrec_errtopic%"),
                                ("exportvar", "tw_inetrec_helpwant"), ("set", "tw_inetrec_running=Opening the guide..."),
                                ("set", "tw_inetrec_next=inetrec_help_topic"),
                                ("set", "tw_filename=/inetrec/engine/help_get.zip"), ("page", "inetrec_step")]])
        run = self.pages["inetrec_run"]
        fail = [self.acts(a) for a in run.findall("action")
                if any(c.get("var1") == "tw_operation_status" and c.get("op") == "!=" for c in a.iter("condition"))]
        self.assertIn(("importvar", "tw_inetrec_errtopic"), fail[0])
        self.assertIn("setout tw_inetrec_errtopic wifi-problems", slurp(ENGINE))
        # back on the list page
        lst = self.pages["inetrec_help"]
        fs = lst.find("fileselector")
        self.assertEqual(fs.find("path").get("name"), "tw_inetrec_helpdir")
        self.assertEqual(fs.find("data").get("name"), "tw_inetrec_helpsel")
        mod = [a for a in lst.findall("action") if any(c.get("op") == "modified" for c in a.iter("condition"))]
        self.assertEqual(self.acts(mod[0]), [("exportvar", "tw_inetrec_helpsel"),
                                             ("cmd", "/inetrec/bin/busybox sh /inetrec/bin/inetrec help-topic"),
                                             ("page", "inetrec_help_topic")])
        refresh = [self.acts(b) for b in lst.findall("button") if b.findtext("text") == "Refresh"]
        self.assertIn(("set", "tw_filename=/inetrec/engine/help_refresh.zip"), refresh[0])
        self.assertEqual(pack.thread_check(self.xml), [])

    def test_list_selection_cleared_before_the_list(self):
        checked = 0
        for el in self.root.iter():
            if el.tag == "action" and el.get("function"):
                continue
            acts = el.findall("action[@function]") + el.findall("actions/action[@function]")
            for i, a in enumerate(acts):
                target = (a.text or "").strip()
                if a.get("function") == "page" and target in ("inetrec_help", "%tw_inetrec_next%"):
                    before = [(x.text or "").strip() for x in acts[:i] if x.get("function") == "set"]
                    if target == "inetrec_help" or "tw_inetrec_buildsel=" in before:
                        checked += 1
                        self.assertIn("tw_inetrec_helpsel=", before, ET.tostring(el)[:200])
        self.assertGreaterEqual(checked, 3)

    def test_topic_page(self):
        tp = self.pages["inetrec_help_topic"]
        boxes = [b for b in tp.findall("textbox") if b.find("condition") is not None]
        self.assertEqual(len(boxes), SLOTS // BUCKET)
        for k, b in enumerate(boxes, 1):
            self.assertEqual(b.find("condition").attrib, {"var1": "tw_inetrec_hsize", "var2": str(k)})
            self.assertEqual([t.text for t in b.findall("text")],
                             [f"%tw_inetrec_hl{i:02d}%" for i in range(1, k * BUCKET + 1)])
        load = [a for a in tp.findall("action") if a.find("touch") is None and not list(a.iter("condition"))]
        imported = [arg for f, arg in self.acts(load[0]) if f == "importvar"]
        self.assertEqual(imported[-1], "tw_inetrec_hsize")      # the box is chosen after the lines are in
        for i in range(1, SLOTS + 1):
            self.assertIn(f"tw_inetrec_hl{i:02d}", imported)
        for v in ("tw_inetrec_htitle", "tw_inetrec_hid", "tw_inetrec_apps"):
            self.assertIn(v, imported)
        engine = slurp(ENGINE)
        self.assertIn(f"HELP_SLOTS={SLOTS} ", engine)
        self.assertIn(f"HELP_BUCKET={BUCKET} ", engine)
        # "Open on the website": the browser with tw_inetrec_helpopen=<id> (the engine makes the address), only
        # when it is downloaded; otherwise the Web browser page, which explains and downloads it
        btn = {(b.find("condition").get("op"), b.find("condition").get("var2")): self.acts(b)
               for b in tp.findall("button") if b.find("condition") is not None}
        # (the topic id goes in its own variable: typed words are never taken as a Help link)
        self.assertEqual(btn[(None, "ready")], [("set", "tw_inetrec_query="), ("exportvar", "tw_inetrec_query"),
                                                ("set", "tw_inetrec_helpopen=%tw_inetrec_hid%"),
                                                ("exportvar", "tw_inetrec_helpopen"), ("set", "tw_inetrec_helpopen="),
                                                ("set", "tw_inetrec_app_rc="), ("runapp", "browser"),
                                                ("importvar", "tw_inetrec_err"), ("page", "inetrec_app_done")])
        self.assertEqual(btn[("!=", "ready")][-1], ("page", "inetrec_web"))
        self.assertIn('url=$(help_web_url "$hopen")', engine)
        self.assertNotIn("help:*", engine)

    def test_every_textbox_has_a_visible_colour(self):
        # TWRP's scroll lists take the text colour from <font color> only; without it the colour is
        # COLOR(0,0,0,0) (gui/scrolllist.cpp), so the text would be invisible on the phone
        n = 0
        for tb in self.root.iter("textbox"):
            n += 1
            self.assertTrue((tb.find("font").get("color") or "").strip(), ET.tostring(tb)[:200])
        self.assertGreater(n, 10)

    def test_home_row_fits(self):
        home = self.pages["main2"]
        texts = {t.findtext("text"): t for t in home.findall("text")}
        y = lambda t: int(t.find("placement").get("y"))
        self.assertLess(y(texts["Videos"]), y(texts["Help and guide"]))
        self.assertLessEqual(y(texts["Help and guide"]) - 26 + 140, y(texts["Downloads go to the microSD card (InternetRecovery/)."]))
        # the footnotes stay inside the window card (theme y 120..1770)
        self.assertLessEqual(y(texts["Unofficial. Not tested on a phone."]) + 30, 1770)
        self.assertIn(b'<image name="inetrec_ic_help" filename="inetrec_ic_help" retainaspect="1"/>', self.xml)

    def test_validator(self):
        self.assertIn("inetrec_help", tv.INETREC_PROMISED)
        self.assertIn("inetrec_help_topic", tv.INETREC_APP_PAGES)
        stub = ("<recovery><pages>" + "".join(
            f'<page name="{n}"><action function="key">back</action></page>'
            for n in ("main", "twrp_main", "restore", "backup", "wipe", "advancedwipe", "formatdata", "mount",
                      "terminalcommand", "copylog", "reboot", "rebootcheck")) + "</pages></recovery>").encode()
        files = {"ui.xml": b'<recovery><include><xmlfile name="portrait.xml"/><xmlfile name="inetrec.xml"/>'
                           b'</include></recovery>', "splash.xml": b"<recovery/>", "portrait.xml": stub,
                 "inetrec.xml": self.xml}
        theme = tv.Theme(files)
        tv.inetrec_contract(theme, tv.set_values(theme))
        self.assertEqual(theme.errors, [])
        # a Help page without a way back is caught
        bad = self.xml.replace(b'\t\t\t<action>\n\t\t\t\t<touch key="back"/>\n\t\t\t\t<actions>\n'
                               b'\t\t\t\t\t<action function="set">tw_inetrec_helpsel=</action>', b'\t\t\t<action>\n'
                               b'\t\t\t\t<actions>\n\t\t\t\t\t<action function="set">tw_inetrec_helpsel=</action>', 1)
        self.assertNotEqual(bad, self.xml)
        theme = tv.Theme(dict(files, **{"inetrec.xml": bad}))
        tv.inetrec_contract(theme, tv.set_values(theme))
        self.assertTrue(any("inetrec_help_topic: no Back" in e for e in theme.errors), theme.errors)


# ------------------------------------------------------------------ packing

ti = load(os.path.join(HERE, "test_inetrec.py"), "test_inetrec_for_help")


class Packing(unittest.TestCase):
    setUp = ti.Packing.setUp
    tearDown = ti.Packing.tearDown

    def test_guide_is_packed_and_checked(self):
        out = os.path.join(self.d, "out.img")
        pack.main(["pack", self.base, out, "--tools", self.tools, "--build-epoch", "1800000000"])
        rep = pack.check_image(out, self.tools, default_logo=True)
        self.assertEqual(rep["guide_updated"], json.loads(slurp(SNAPSHOT))["updated"])
        self.assertGreaterEqual(rep["spare_bytes"], pack.MIN_SPARE_BYTES)
        _o, _h, _rd, ents = pack.ss.read_image(out)
        by = {e[1].decode(): e for e in ents}
        for rel, src in (("etc/guide.json", SNAPSHOT), ("etc/help.conf", HELP_CONF), ("lib/guide.jq", GUIDE_JQ)):
            self.assertEqual(by["inetrec/" + rel][2], slurp(src, "rb"))
            self.assertEqual(by["inetrec/" + rel][0][1], 0o100644)
        for s in ("help_get", "help_refresh"):
            self.assertEqual(by[f"inetrec/engine/{s}.zip"][2], pack.step_zip(s))

        def patched(name, fn):
            _o, _h, _rd, ents = pack.ss.read_image(out)
            for e in ents:
                if e[1] == name.encode():
                    e[2] = fn(e[2])
            p = os.path.join(self.d, "bad.img")
            with open(p, "wb") as f:
                f.write(pack.bootimg.build(slurp(out, "rb"), ti.gzip.compress(pack.ss.write_cpio(ents), mtime=0)))
            return p
        for name, fn, words in (("inetrec/etc/guide.json", lambda b: b.replace(b'"format": 1', b'"format": 2'), "guide.json"),
                                ("inetrec/etc/help.conf", lambda b: b.replace(b"github.io", b"github.io.evil"), "help.conf"),
                                ("inetrec/lib/guide.jq", lambda b: b + b"\n", "guide.jq")):
            with self.assertRaises(SystemExit) as cm:
                pack.check_image(patched(name, fn), self.tools)
            self.assertIn(words, str(cm.exception))

    def test_check_guide(self):
        conf = slurp(HELP_CONF, "rb")
        pack.check_guide(slurp(SNAPSHOT, "rb"), conf)
        for g, c in ((dump(guide(title="Get it on " + "Goo" + "gle")), conf), (dump(guide(format=2)), conf),
                     (dump(guide()), conf + b"url=https://evil.example/guide.json\n"),
                     (dump(guide()), b"url=" + gc.GUIDE_URL.replace("https", "http").encode() + b"\n")):
            with self.assertRaises(SystemExit):
                pack.check_guide(g, c)


if __name__ == "__main__":
    unittest.main()
