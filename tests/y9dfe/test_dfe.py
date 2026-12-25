"""Tests for the optional "data not encrypted" (DFE) material for the Huawei Y9 2019 (JKM).

docs/y9-dfe/README.md explains why there is no recovery zip: both JKM GSI system images are
read-only by construction, and vendor/odm must never be written. What exists is a system-image
overlay for a possible future PixelOS 14 build (mobile/y9-dfe/system-overlay), a read-only vendor
check for that build's installer (mobile/y9-dfe/dfe-precheck.sh) and the checks in
scripts/y9-dfe. Nothing here touches a device; nothing was tried on a phone.

Run: python3 -m unittest discover -s tests/y9dfe -v
"""
import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DFE_PY = os.path.join(ROOT, "scripts", "y9-dfe", "dfe.py")
CHECK = os.path.join(ROOT, "scripts", "y9-dfe", "check-dfe.sh")
PRECHECK = os.path.join(ROOT, "mobile", "y9-dfe", "dfe-precheck.sh")
OVERLAY = os.path.join(ROOT, "mobile", "y9-dfe", "system-overlay")
RC = os.path.join(OVERLAY, "payload", "system", "etc", "init", "altura-dfe.rc")
FSTAB = os.path.join(OVERLAY, "payload", "system", "etc", "altura-dfe", "fstab.kirin710")
DOC = os.path.join(ROOT, "docs", "y9-dfe", "README.md")
USER_README = os.path.join(ROOT, "mobile", "y9-dfe", "README.txt")
OWN_DIRS = ["mobile/y9-dfe", "scripts/y9-dfe", "tests/y9dfe", "docs/y9-dfe"]


def rb(p):
    with open(p, "rb") as f:
        return f.read()


def rt(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def wb(p, data):
    with open(p, "wb") as f:
        f.write(data)


def wt(p, text):
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)


def load_dfe():
    spec = importlib.util.spec_from_file_location("dfe", DFE_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


DFE = load_dfe()


def run(cmd, env=None, cwd=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(cmd, capture_output=True, text=True, env=e, cwd=cwd)


def own_files():
    out = []
    for d in OWN_DIRS:
        for base, subdirs, names in os.walk(os.path.join(ROOT, d)):
            subdirs[:] = [s for s in subdirs if s != "__pycache__"]
            out += [os.path.join(base, n) for n in names]
    return out


def tree_digest(path):
    h = hashlib.sha256()
    for base, subdirs, names in sorted(os.walk(path)):
        subdirs.sort()
        for n in sorted(names):
            p = os.path.join(base, n)
            st = os.lstat(p)
            h.update(os.path.relpath(p, path).encode() + b"\0" + str(st.st_mode).encode())
            h.update(rb(p))
    return h.hexdigest()


class OverlayTest(unittest.TestCase):
    def test_verify_passes(self):
        r = run([sys.executable, "-I", DFE_PY, "verify"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_fstab_is_stock_minus_one_token(self):
        dfe = rb(FSTAB)
        stock = DFE.restore_bytes(dfe)
        self.assertEqual(hashlib.sha256(stock).hexdigest(), DFE.STOCK_SHA256)
        self.assertEqual(len(stock), DFE.STOCK_SIZE)
        self.assertEqual(DFE.derive_bytes(stock), dfe)
        a, b = stock.split(b"\n"), dfe.split(b"\n")
        self.assertEqual(len(a), len(b))
        changed = [i for i in range(len(a)) if a[i] != b[i]]
        self.assertEqual(len(changed), 1)
        self.assertTrue(b[changed[0]].startswith(b"/dev/block/by-name/userdata"))
        self.assertEqual(a[changed[0]].replace(DFE.TOKEN, b""), b[changed[0]])
        self.assertTrue(b[changed[0]].split()[-1] == b"wait,check,reservedsize=20M")
        self.assertNotIn(b"fileencryption", dfe)
        self.assertNotIn(b"encryptable", dfe)

    def test_derive_refuses_other_fstabs(self):
        stock = DFE.restore_bytes(rb(FSTAB))
        for bad in (stock + b"\n", stock.replace(b"reservedsize=20M", b"reservedsize=30M"), b""):
            with tempfile.TemporaryDirectory() as t:
                src = os.path.join(t, "fstab")
                wb(src, bad)
                r = run([sys.executable, "-I", DFE_PY, "derive", src, os.path.join(t, "out")])
                self.assertNotEqual(r.returncode, 0)
                self.assertFalse(os.path.exists(os.path.join(t, "out")))

    def test_derive_round_trip(self):
        stock = DFE.restore_bytes(rb(FSTAB))
        with tempfile.TemporaryDirectory() as t:
            src, out = os.path.join(t, "stock"), os.path.join(t, "out")
            wb(src, stock)
            r = run([sys.executable, "-I", DFE_PY, "derive", src, out])
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(rb(out), rb(FSTAB))

    def test_rc_is_one_guarded_bind_mount(self):
        text = rt(RC)
        body = [line for line in text.split("\n") if line.strip() and not line.lstrip().startswith("#")]
        self.assertEqual(body, DFE.RC_LINES)
        self.assertIn("property:ro.hardware=kirin710", body[0])
        self.assertIn("property:ro.vendor.build.fingerprint=" + DFE.VENDOR_FINGERPRINT, body[0])
        self.assertTrue(body[0].startswith("on init && "))
        self.assertTrue(body[1].split() == ["mount", "none", "/system/etc/altura-dfe/fstab.kirin710",
                                            "/vendor/etc/fstab.kirin710", "bind"])
        self.assertTrue(text.endswith("\n"))

    def test_manifest_labels_and_make_erofs_accepts_it(self):
        spec = importlib.util.spec_from_file_location(
            "mes", os.path.join(ROOT, "scripts", "gsi", "make-erofs-system.py"))
        mes = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mes)
        _man, adds, _p = mes.load_additions(os.path.join(OVERLAY, "manifest.json"))
        got = {a["path"]: (a["kind"], a["mode"], a["uid"], a["gid"], a["selinux"]) for a in adds}
        self.assertEqual(got, {
            "/system/etc/altura-dfe": ("d", 0o755, 0, 0, "u:object_r:system_file:s0"),
            "/system/etc/init/altura-dfe.rc": ("f", 0o644, 0, 0, "u:object_r:system_file:s0"),
            # the stock /vendor/etc/fstab.kirin710 label, so every reader sees what it saw before
            "/system/etc/altura-dfe/fstab.kirin710": ("f", 0o644, 0, 0, "u:object_r:vendor_configs_file:s0"),
        })


class MutationTest(unittest.TestCase):
    """The checks must fail on a broken copy of the material."""

    def copy_tree(self, t):
        for rel in ("mobile/y9-dfe", "scripts/y9-dfe"):
            shutil.copytree(os.path.join(ROOT, rel), os.path.join(t, rel),
                            ignore=shutil.ignore_patterns("__pycache__"))
        os.makedirs(os.path.join(t, "scripts", "gsi"))
        for n in ("make-erofs-system.py", "add-phh-su.py"):
            shutil.copy2(os.path.join(ROOT, "scripts", "gsi", n), os.path.join(t, "scripts", "gsi", n))
        return t

    def check(self, t):
        return run(["sh", os.path.join(t, "scripts", "y9-dfe", "check-dfe.sh")])

    def test_copy_passes(self):
        with tempfile.TemporaryDirectory() as t:
            r = self.check(self.copy_tree(t))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def mutate(self, rel, fn):
        with tempfile.TemporaryDirectory() as t:
            self.copy_tree(t)
            p = os.path.join(t, rel)
            if fn is None:
                os.makedirs(os.path.dirname(p), exist_ok=True)
                wt(p, "#!/sbin/sh\n")
            else:
                data = rb(p)
                wb(p, fn(data))
            r = self.check(t)
            self.assertNotEqual(r.returncode, 0, f"{rel}: check passed on a broken copy\n{r.stdout}")
            return r.stdout

    def test_extra_rc_command_fails(self):
        self.mutate("mobile/y9-dfe/system-overlay/payload/system/etc/init/altura-dfe.rc",
                    lambda d: d + b"    exec - root -- /system/bin/sh -c true\n")

    def test_unguarded_rc_fails(self):
        self.mutate("mobile/y9-dfe/system-overlay/payload/system/etc/init/altura-dfe.rc",
                    lambda d: re.sub(rb"on init && [^\n]*", b"on init", d))

    def test_encryption_back_in_fstab_fails(self):
        self.mutate("mobile/y9-dfe/system-overlay/payload/system/etc/altura-dfe/fstab.kirin710",
                    lambda d: d.replace(b"wait,check,reservedsize", b"wait,check,encryptable=footer,reservedsize"))

    def test_other_fstab_change_fails(self):
        self.mutate("mobile/y9-dfe/system-overlay/payload/system/etc/altura-dfe/fstab.kirin710",
                    lambda d: d.replace(b"/cache                ext4", b"/cache                f2fs"))

    def test_stale_manifest_fails(self):
        self.mutate("mobile/y9-dfe/system-overlay/manifest.json",
                    lambda d: d.replace(b'"0644"', b'"0666"', 1))

    def test_zip_payload_fails(self):
        self.mutate("mobile/y9-dfe/META-INF/com/google/android/update-binary", None)

    def test_precheck_writer_fails(self):
        self.mutate("mobile/y9-dfe/dfe-precheck.sh",
                    lambda d: d.replace(b"exit 0\n", b"echo x > /data/altura-dfe\nexit 0\n"))

    def test_precheck_format_fails(self):
        self.mutate("mobile/y9-dfe/dfe-precheck.sh",
                    lambda d: d.replace(b"exit 0\n", b"mkfs.f2fs /tmp/x\nexit 0\n"))

    def test_precheck_block_device_fails(self):
        self.mutate("mobile/y9-dfe/dfe-precheck.sh",
                    lambda d: d.replace(b"exit 0\n", b"cat /dev/block/by-name/vendor\nexit 0\n"))


class PrecheckTest(unittest.TestCase):
    """dfe-precheck.sh against fake vendor trees (EXP_TEST_VENDOR_DIR); it must not write."""

    def vendor(self, t, fstab=True, prop=True, fp=None, fstab_bytes=None):
        v = os.path.join(t, "vendor")
        os.makedirs(os.path.join(v, "etc"))
        if fstab:
            data = fstab_bytes if fstab_bytes is not None else DFE.restore_bytes(rb(FSTAB))
            wb(os.path.join(v, "etc", "fstab.kirin710"), data)
        if prop:
            wt(os.path.join(v, "build.prop"), 
                "ro.vendor.build.date=Fri Dec 10 10:12:43 CST 2021\n"
                f"ro.vendor.build.fingerprint={fp or DFE.VENDOR_FINGERPRINT}\n"
                "ro.board.platform=kirin710\n")
        return v

    def precheck(self, v, args=()):
        before = tree_digest(os.path.dirname(v))
        r = run(["sh", PRECHECK, *args], env={"EXP_TEST_VENDOR_DIR": v})
        self.assertEqual(tree_digest(os.path.dirname(v)), before, "precheck changed the fake tree")
        return r

    def test_match(self):
        with tempfile.TemporaryDirectory() as t:
            r = self.precheck(self.vendor(t))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("OK", r.stdout)

    def test_overlay_fstab_on_vendor_refused(self):
        with tempfile.TemporaryDirectory() as t:
            r = self.precheck(self.vendor(t, fstab_bytes=rb(FSTAB)))
            self.assertEqual(r.returncode, 1)
            self.assertIn("REFUSE", r.stdout)

    def test_other_vendor_refused(self):
        with tempfile.TemporaryDirectory() as t:
            r = self.precheck(self.vendor(t, fp="kirin710/kirin710/kirin710:9/PPR1.180610.011/root201907011200:user/release-keys"))
            self.assertEqual(r.returncode, 1)

    def test_missing_refused(self):
        for kw in ({"fstab": False}, {"prop": False}):
            with tempfile.TemporaryDirectory() as t:
                r = self.precheck(self.vendor(t, **kw))
                self.assertEqual(r.returncode, 1, kw)

    def test_usage(self):
        with tempfile.TemporaryDirectory() as t:
            r = self.precheck(self.vendor(t), args=("--force",))
            self.assertEqual(r.returncode, 2)


class CheckBaseTest(unittest.TestCase):
    """dfe.py check-base against fake GSI trees."""

    def base(self, t, rule=True, upstream=False, init_ok=True, existing=False):
        b = os.path.join(t, "base")
        os.makedirs(os.path.join(b, "system", "bin"))
        os.makedirs(os.path.join(b, "system", "system_ext", "etc", "selinux"))
        os.makedirs(os.path.join(b, "system", "etc", "init"))
        cil = "(typeattributeset domain (init vold))\n"
        if rule:
            cil += "(allow init\n   vendor_configs_file (file (getattr mounton)))\n"
        wt(os.path.join(b, "system", "system_ext", "etc", "selinux", "system_ext_sepolicy.cil"), cil)
        blob = b"\x7fELF...fileencryption=\0forcefdeorfbe=\0" if init_ok else b"\x7fELF..."
        if upstream:
            blob += b"flag no longer supported: \0"
        wb(os.path.join(b, "system", "bin", "init"), blob)
        if existing:
            wt(os.path.join(b, "system", "etc", "init", "altura-dfe.rc"), "on init\n")
        return b

    def cb(self, b):
        return run([sys.executable, "-I", DFE_PY, "check-base", b])

    def test_good(self):
        with tempfile.TemporaryDirectory() as t:
            r = self.cb(self.base(t))
            self.assertEqual(r.returncode, 0, r.stdout)

    def test_refusals(self):
        for kw in ({"rule": False}, {"upstream": True}, {"init_ok": False}, {"existing": True}):
            with tempfile.TemporaryDirectory() as t:
                r = self.cb(self.base(t, **kw))
                self.assertEqual(r.returncode, 1, kw)


class TextRulesTest(unittest.TestCase):
    def test_no_ai_or_forbidden_os_names(self):
        words = ["cla" + "ude", "anthr" + "opic", "chat" + "gpt", "open" + "ai", "gp" + "t-[0-9]"]
        ai = re.compile(r"\b(" + "|".join(words) + r")\b", re.IGNORECASE)
        osn = re.compile("m" + "ac" + r"[\s_-]*" + "o" + "s", re.IGNORECASE)
        bad = []
        for p in own_files():
            text = rb(p).decode("utf-8", "replace")
            if ai.search(text) or osn.search(text) or ("scratch" + "pad") in text:
                bad.append(os.path.relpath(p, ROOT))
        self.assertEqual(bad, [])

    def test_shell_scripts_lint(self):
        for p in (PRECHECK, CHECK):
            self.assertEqual(run(["sh", "-n", p]).returncode, 0, p)
            text = rt(p)
            self.assertNotRegex(text, r"&&[^\n|]*\|\|", f"{p}: A && B || C")
        if shutil.which("shellcheck"):
            r = run(["shellcheck", "-s", "sh", "-S", "style", PRECHECK, CHECK])
            self.assertEqual(r.returncode, 0, r.stdout)

    def test_docs_say_what_matters(self):
        doc = " ".join(rt(DOC).split())
        for s in ("no recovery zip", "Format Data", "microSD", "never been tested on a phone",
                  "read-only", "shared_blocks", "EROFS", "vendor_configs_file", "back up"):
            self.assertIn(s.lower(), doc.lower(), s)
        txt = " ".join(rt(USER_README).split())
        for s in ("BACK UP", "Format Data", "microSD", "not been tested on a phone", "anyone"):
            self.assertIn(s.lower(), txt.lower(), s)


if __name__ == "__main__":
    unittest.main()
