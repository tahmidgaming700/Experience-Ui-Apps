"""Tests for the su variant of the JKM-LX2 personal PixelOS 14 build (workflow input su):

  * make-erofs-system.py build/compare --add-manifest scripts/gsi/phh-su/manifest.json on a small
    tree: the phh su files go in with their content, mode, owner and SELinux label (security.selinux
    xattr), the parent directories keep the base's attributes, ro.system.build.date.utc is raised
    by one second (the only other change), and compare expects exactly those changes; refusals (su already there, policy or label missing, a tampered
    payload, a parent directory that is neither in the base nor added);
  * pe-pure-base-manifest.py --profile pixelos14-su (PX14S.<id>);
  * the workflow: the su input, the separate tag families (the tag check run for both), the
    channels logic of the manifest step run against a fake live manifest (su needs explicit
    channels and replaces the plain build only there; a plain run leaves an su build in beta alone;
    the two never share a system date), no "!"-negated checks (set -e ignores them), the release
    notes step for both, the README for the zip;
  * the su release doc.

Run: python3 -m unittest discover -s tests/rom -p 'test_pixelos14_su.py'
The build/compare tests need root (overlay mount, owners, security.* xattrs) and erofs-utils; the
compare test also needs erofsfuse (never the kernel driver, as in the workflow).
"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("pixelos14_helpers", os.path.join(HERE, "test_pixelos14.py"))
_px = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_px)

REPO = _px.REPO
GSI = _px.GSI
EROFS = _px.EROFS
WORKFLOW = _px.WORKFLOW
PHH = os.path.join(GSI, "phh-su")
PHH_MANIFEST = os.path.join(PHH, "manifest.json")
DEV = _px.DEV
SU_DOC = os.path.join(REPO, "docs", "releases", "jkm-lx2-personal-pixelos14-su.md")
PLAIN_DOC = _px.DOC
SU_README = os.path.join(DEV, "README-pixelos14-su.txt")
SU_FIRST_LINE = "PixelOS 14 (Android 14) with phh su (root). Keeps your data - back up first."
HAVE_EROFS = _px.HAVE_EROFS
IS_ROOT = _px.IS_ROOT
touch = _px.touch

try:
    import yaml
except ImportError:
    yaml = None


def read_text(p):
    with open(p) as f:
        return f.read()


def file_sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def su_base(tree, label=IS_ROOT, fragment=None, sx_fc=None):
    """A small PixelOS-like tree whose policy carries phh su's statements and labels (as PixelOS's)."""
    with open(os.path.join(PHH, "policy", "phhsu.cil")) as f:
        frag = f.read() if fragment is None else fragment
    touch(tree, "/system/etc/selinux/plat_sepolicy.cil", "(type su)\n(type su_exec)\n(type system_file)\n")
    touch(tree, "/system/system_ext/etc/selinux/system_ext_sepolicy.cil", frag)
    touch(tree, "/system/etc/selinux/plat_file_contexts",
          "/system(/.*)?\t\tu:object_r:system_file:s0\n/system/xbin/su\t\tu:object_r:su_exec:s0\n")
    touch(tree, "/system/system_ext/etc/selinux/system_ext_file_contexts",
          "/system/bin/phh-su                   u:object_r:phhsu_exec:s0\n" if sx_fc is None else sx_fc)
    touch(tree, "/system/etc/init/logd.rc", "service logd /system/bin/logd\n")
    touch(tree, "/system/app/Calculator/Calculator.apk", b"PK calc")
    _px.px_tree(tree, label=label)   # labels everything (as root)
    if label:
        os.chown(os.path.join(tree, "system/bin"), 0, 2000)
        os.chmod(os.path.join(tree, "system/bin"), 0o751)
        os.setxattr(os.path.join(tree, "system/bin"), "user.test", b"kept")


def excludes():
    return [x for p in _px.removal_list() for x in ("--exclude", p)]


class AdditionsUnitTest(unittest.TestCase):
    """The pieces that need neither root nor erofs-utils."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("make_erofs_system", EROFS)
        cls.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.m)

    def test_load_the_phh_su_manifest(self):
        man, adds, payload = self.m.load_additions(PHH_MANIFEST)
        self.assertEqual(payload, PHH)
        got = {a["path"]: (a["kind"], "%04o" % a["mode"], a["uid"], a["gid"], a["selinux"]) for a in adds}
        self.assertEqual(got, {
            "/system/xbin": ("d", "0750", 0, 2000, "u:object_r:system_file:s0"),
            "/system/app/me.phh.superuser": ("d", "0755", 0, 0, "u:object_r:system_file:s0"),
            "/system/bin/phh-su": ("f", "0755", 0, 2000, "u:object_r:phhsu_exec:s0"),
            "/system/xbin/su": ("f", "4750", 0, 2000, "u:object_r:su_exec:s0"),
            "/system/etc/init/su.rc": ("f", "0644", 0, 0, "u:object_r:system_file:s0"),
            "/system/app/me.phh.superuser/me.phh.superuser.apk": ("f", "0644", 0, 0, "u:object_r:system_file:s0"),
        })
        su = [a for a in adds if a["path"] == "/system/xbin/su"][0]
        # What compare reads back from the image for it: set-user-ID file, label with its NUL.
        self.assertEqual(self.m.addition_entry(su), ("f", "104750", 0, 2000, su["sha256"],
                                                     (("security.selinux", b"u:object_r:su_exec:s0\0".hex()),)))
        self.assertEqual(self.m.addition_entry(adds[0])[:4], ("d", "040750", 0, 2000))

    def test_tampered_payload_is_refused(self):
        tmp = tempfile.mkdtemp()
        try:
            payload = os.path.join(tmp, "phh-su")
            shutil.copytree(PHH, payload)
            with open(os.path.join(payload, "payload", "system", "etc", "init", "su.rc"), "a") as f:
                f.write("# changed\n")
            with self.assertRaises(SystemExit) as cm:
                self.m.load_additions(os.path.join(payload, "manifest.json"))
            self.assertIn("pinned", str(cm.exception))
        finally:
            shutil.rmtree(tmp)

    def test_base_checks(self):
        tmp = tempfile.mkdtemp()
        try:
            man, adds, payload = self.m.load_additions(PHH_MANIFEST)
            cases = {
                "su already there": (dict(), lambda t: touch(t, "/system/bin/phh-su", b"x"), "already has"),
                "statement missing": (dict(fragment=read_text(os.path.join(PHH, "policy", "phhsu.cil"))
                                           .replace("(typepermissive phhsu_daemon)", "")),
                                      None, "lacks 1 of the 188 statements"),
                "label missing": (dict(sx_fc=""), None, "label /system/bin/phh-su u:object_r:system_file:s0"),
                "no init dir": (dict(), lambda t: shutil.rmtree(os.path.join(t, "system/etc/init")),
                                "is neither in the base nor an added directory"),
            }
            report = None
            for what, (kw, change, want) in list(cases.items()) + [("good", (dict(), None, None))]:
                with self.subTest(what):
                    tree = os.path.join(tmp, what.replace(" ", "-"))
                    su_base(tree, label=False, **kw)
                    if change:
                        change(tree)
                    if want is None:
                        report = self.m.check_base_for_additions(tree, man, adds, payload)
                    else:
                        with self.assertRaises(SystemExit) as cm:
                            self.m.check_base_for_additions(tree, man, adds, payload)
                        self.assertIn(want, str(cm.exception))
            self.assertEqual((report["policy_checked"], report["fragment_statements"], report["missing_statements"]),
                             (True, 188, 0))
            self.assertIn("phhsu_exec", report["file_contexts"]["/system/bin/phh-su"])
        finally:
            shutil.rmtree(tmp)


@unittest.skipUnless(HAVE_EROFS and IS_ROOT, "needs erofs-utils and root (overlay mount, owners, security xattrs)")
class SuBuildTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.tree = os.path.join(self.tmp, "tree")
        su_base(self.tree)
        self.out = os.path.join(self.tmp, "out")
        os.mkdir(self.out)
        self.img = os.path.join(self.out, "system.img")
        self.man = os.path.join(self.out, "m.json")
        self.mnt = os.path.join(self.tmp, "mnt")
        os.mkdir(self.mnt)

    def tearDown(self):
        if os.path.ismount(self.mnt):
            subprocess.run(["umount", self.mnt])
        shutil.rmtree(self.tmp)

    def build(self, *extra, date_plus=True):
        return subprocess.run([sys.executable, "-I", EROFS, "build", "--src", self.tree, "--out", self.img,
                               "--partition-bytes", str(24 << 20), "--manifest-out", self.man, *excludes(),
                               "--add-manifest", PHH_MANIFEST, *(["--system-date-utc-plus", "1"] if date_plus else []),
                               *extra], capture_output=True, text=True)

    def mount(self):
        # erofsfuse, as in the workflow: Linux 7.0+ kernels mount the legacy LZ4 layout but every
        # read fails (EUCLEAN), so the kernel driver is never used for the comparison.
        if not shutil.which("erofsfuse") or subprocess.run(["erofsfuse", self.img, self.mnt],
                                                           capture_output=True).returncode or not os.path.ismount(self.mnt):
            self.skipTest("cannot mount EROFS with erofsfuse here")

    def compare(self, *extra):
        rep = os.path.join(self.tmp, "c.json")
        r = subprocess.run([sys.executable, "-I", EROFS, "compare", "--base", self.tree, "--image-dir", self.mnt,
                            *excludes(), "--expect-release", "14", "--expect-sdk", "34", *extra, "--report", rep],
                           capture_output=True, text=True)
        with open(rep) as f:
            return r, json.load(f)

    def test_build_adds_phh_su_and_compare_expects_exactly_it(self):
        tree_state = {p: (os.lstat(p).st_mode, sorted(os.listxattr(p, follow_symlinks=False)))
                      for d, ds, fs in os.walk(self.tree) for p in [os.path.join(d, n) for n in ds + fs]}
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # The staging tree and the overlay are gone; the base is unchanged.
        self.assertEqual(sorted(os.listdir(self.out)), ["m.json", "system.img"])
        self.assertFalse(os.path.lexists(os.path.join(self.tree, "system/bin/phh-su")))
        self.assertEqual({p: (os.lstat(p).st_mode, sorted(os.listxattr(p, follow_symlinks=False)))
                          for d, ds, fs in os.walk(self.tree) for p in [os.path.join(d, n) for n in ds + fs]}, tree_state)
        with open(self.man) as f:
            m = json.load(f)
        self.assertEqual([p["path"] for p in m["added"]["paths"]],
                         ["/system/xbin", "/system/app/me.phh.superuser", "/system/bin/phh-su", "/system/xbin/su",
                          "/system/etc/init/su.rc", "/system/app/me.phh.superuser/me.phh.superuser.apk"])
        self.assertEqual(m["added"]["bytes"], 476204 + 11088 + 60 + 1007563)
        self.assertEqual(m["added"]["policy"]["fragment_statements"], 188)
        self.assertEqual(m["pure_base"]["added_files"], 4)
        # The one property changed: the updater tells the su build from the plain one by this date.
        self.assertEqual(m["pure_base"]["changed_properties"], [{"file": "/system/build.prop", "property":
                         "ro.system.build.date.utc", "base": 1724494044, "image": 1724494045}])
        self.assertFalse(m["pure_base"]["properties_unchanged"])
        self.assertEqual((m["erofs"]["feature_compat"] & ~0x3, m["erofs"]["feature_incompat"]), (0, 0))
        first = m["image_sha256"]
        self.assertEqual(self.build().returncode, 0)      # reproducible
        self.assertEqual(file_sha(self.img), first)

        self.mount()
        su = os.path.join(self.mnt, "system/xbin/su")
        st = os.lstat(su)
        self.assertEqual((oct(st.st_mode), st.st_uid, st.st_gid), (oct(0o104750), 0, 2000))
        self.assertEqual(os.getxattr(su, "security.selinux"), b"u:object_r:su_exec:s0\0")
        self.assertEqual(file_sha(su), "d45afbf42392b900f63fc7c4914d5115f68d09eacb4f878a57d444b1355bc6df")
        self.assertEqual(os.getxattr(os.path.join(self.mnt, "system/bin/phh-su"), "security.selinux"),
                         b"u:object_r:phhsu_exec:s0\0")
        # The directories the files went into keep the base's attributes, every xattr included.
        b = os.path.join(self.mnt, "system/bin")
        self.assertEqual((oct(os.lstat(b).st_mode), os.lstat(b).st_gid), (oct(0o40751), 2000))
        self.assertEqual(os.getxattr(b, "user.test"), b"kept")
        self.assertEqual(os.getxattr(b, "security.selinux"), b"u:object_r:system_file:s0\0")
        # build.prop: only the date line differs from the base's; mode, owner and label are the base's.
        with open(os.path.join(self.tree, "system/build.prop"), "rb") as f:
            base_bp = f.read()
        bp = os.path.join(self.mnt, "system/build.prop")
        with open(bp, "rb") as f:
            self.assertEqual(f.read(), base_bp.replace(b"ro.system.build.date.utc=1724494044\n",
                                                       b"ro.system.build.date.utc=1724494045\n"))
        src_st = os.lstat(os.path.join(self.tree, "system/build.prop"))
        self.assertEqual((os.lstat(bp).st_mode, os.lstat(bp).st_uid), (src_st.st_mode, src_st.st_uid))
        self.assertEqual(os.getxattr(bp, "security.selinux"),
                         os.getxattr(os.path.join(self.tree, "system/build.prop"), "security.selinux"))

        su_args = ("--add-manifest", PHH_MANIFEST, "--system-date-utc-plus", "1")
        r, rep = self.compare(*su_args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(rep["ok"])
        self.assertIn("ok   every addition as pinned", r.stdout)
        self.assertIn("ok   no su other than the additions", r.stdout)
        self.assertIn("ok   ro.system.build.date.utc raised from 1724494044 to 1724494045", r.stdout)
        self.assertEqual(len(rep["info"]["added"]), 6)
        r, _ = self.compare()                               # the plain build's comparison refuses it
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FAIL no path added to the base", r.stdout)
        self.assertIn("FAIL no su", r.stdout)
        self.assertIn("FAIL every kept path identical to the base", r.stdout)   # build.prop
        r, _ = self.compare("--add-manifest", PHH_MANIFEST)   # the date change is not silently accepted
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FAIL every kept path identical to the base", r.stdout)
        # A label that differs from the pin is caught.
        tmp_man = os.path.join(self.tmp, "phh-su")
        shutil.copytree(PHH, tmp_man)
        with open(os.path.join(tmp_man, "manifest.json")) as f:
            pins = json.load(f)
        pins["files"][1]["selinux"] = "u:object_r:system_file:s0"
        with open(os.path.join(tmp_man, "manifest.json"), "w") as f:
            json.dump(pins, f)
        r, _ = self.compare("--add-manifest", os.path.join(tmp_man, "manifest.json"), "--system-date-utc-plus", "1")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FAIL every addition as pinned", r.stdout)

    def test_extract_with_fsck(self):
        self.assertEqual(self.build().returncode, 0)
        x = os.path.join(self.tmp, "x")
        r = subprocess.run(["fsck.erofs", f"--extract={x}", self.img], capture_output=True, text=True)
        if r.returncode:
            self.skipTest("fsck.erofs --extract=DIR unsupported here: " + r.stderr[-200:])
        self.assertEqual(file_sha(os.path.join(x, "system/bin/phh-su")),
                         "5d808872b697428d4bff8cfe6d581f8b4943e29233f00e372b80d6162bb4a0b3")
        with open(os.path.join(x, "system/etc/init/su.rc")) as f:
            self.assertIn("service sudaemon /system/bin/phh-su --daemon", f.read())

    def test_refusals(self):
        touch(self.tree, "/system/xbin/su", b"su")
        r = self.build()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("the base already has", r.stderr)
        self.assertFalse(os.path.exists(self.img))
        os.remove(os.path.join(self.tree, "system/xbin/su"))
        os.rmdir(os.path.join(self.tree, "system/xbin"))
        # su.rc is added under /system/etc/init; excluding that whole directory is refused (an
        # addition under an excluded directory, distinct from exclude+add of the same file = replace).
        r = self.build("--exclude", "/system/etc/init")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("added under the excluded /system/etc/init", r.stderr)
        # The date change only comes with additions.
        r = subprocess.run([sys.executable, "-I", EROFS, "build", "--src", self.tree, "--out", self.img,
                            "--partition-bytes", str(24 << 20), "--system-date-utc-plus", "1"],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("only for a build with --add-manifest", r.stderr)

    def test_exclude_plus_add_replaces_a_base_file(self):
        # A path that is BOTH --exclude'd and added by a manifest is a replacement: the base's file
        # at that path is dropped and the addition takes its place (this is how the EarthOS boot
        # animation overrides the base GSI's /system/product/media/bootanimation.zip). Verified end
        # to end: the built image carries OUR bytes at the path, not the base's.
        rel = "system/product/media/bootanimation.zip"
        touch(self.tree, "/" + rel, "THE-BASE-ANIMATION")  # the base already ships one here
        pay = os.path.join(self.tmp, "pay")
        os.makedirs(os.path.join(pay, "payload", os.path.dirname(rel)))
        ours = b"OUR-EARTHOS-ORBIT-ANIMATION"
        with open(os.path.join(pay, "payload", rel), "wb") as f:
            f.write(ours)
        man_path = os.path.join(pay, "add.json")
        with open(man_path, "w") as f:
            json.dump({"files": [{"path": "/" + rel, "payload": "payload/" + rel,
                                  "sha256": hashlib.sha256(ours).hexdigest(), "size": len(ours),
                                  "mode": "0644", "uid": 0, "gid": 0,
                                  "selinux": "u:object_r:system_file:s0"}]}, f)

        def build_replace(*extra):
            return subprocess.run(
                [sys.executable, "-I", EROFS, "build", "--src", self.tree, "--out", self.img,
                 "--partition-bytes", str(24 << 20), "--manifest-out", self.man, *excludes(),
                 "--add-manifest", PHH_MANIFEST, "--add-manifest", man_path,
                 "--system-date-utc-plus", "1", *extra], capture_output=True, text=True)

        # Without the matching --exclude, adding over an existing base path is refused.
        r = build_replace()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("the base already has", r.stderr)
        # With --exclude of the SAME path, it is a replacement and builds.
        r = build_replace("--exclude", "/" + rel)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # OUR bytes win at the path (not the base's), proven by extracting the real image.
        ex = os.path.join(self.tmp, "ex")
        x = subprocess.run(["fsck.erofs", "--extract=" + ex, "--no-preserve", self.img],
                           capture_output=True, text=True)
        self.assertEqual(x.returncode, 0, x.stdout + x.stderr)
        with open(os.path.join(ex, rel), "rb") as f:
            self.assertEqual(f.read(), ours)
        # A replaced path is recorded as replaced, not "removed_for_device".
        m = json.load(open(self.man))
        self.assertNotIn("/" + rel, [e["path"] for e in m.get("removed_for_device", [])])


@unittest.skipUnless(_px.HAVE_E2FS, "needs e2fsprogs")
class SuBaseManifestTest(unittest.TestCase):
    def test_pixelos14_su_profile(self):
        tmp = tempfile.mkdtemp()
        try:
            tree = os.path.join(tmp, "tree")
            _px.px_tree(tree)
            img = os.path.join(tmp, "px.img")
            _px.mkimg(tree, img)
            out = os.path.join(tmp, "b.json")
            r = subprocess.run([sys.executable, "-I", os.path.join(GSI, "pe-pure-base-manifest.py"), "--image", img,
                                "--base-file", "PixelOS.img.xz", "--base-sha256", "a" * 64, "--profile",
                                "pixelos14-su", "--build-id", "202612151400", "--out", out],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(out) as f:
                m = json.load(f)
            self.assertEqual((m["build_number"], m["sdk"], m["edition"], m["profile"]),
                             ("PX14S.202612151400", 34, "PixelOS (phh su)", "pixelos14-su"))
            self.assertIn("phh su", m["experience_components"])
            # PX14S.* sorts above every PX14.* (the manifest writer then never puts a plain build over it).
            self.assertGreater("PX14S.202601010000", "PX14.209912312359")
        finally:
            shutil.rmtree(tmp)


# --- the workflow ---------------------------------------------------------------------------------

def load_workflow():
    with open(WORKFLOW) as f:
        text = f.read()
    return text, (yaml.safe_load(text) if yaml else None)


def step(wf, job, name_start):
    steps = [s for s in wf["jobs"][job]["steps"] if s.get("name", "").startswith(name_start)]
    assert len(steps) == 1, (job, name_start, len(steps))
    return steps[0]


def run_bash(script, env, cwd):
    p = os.path.join(cwd, "step.sh")
    with open(p, "w") as f:
        f.write(script)
    e = dict(os.environ)
    e.update(env)
    return subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", p], cwd=cwd, env=e,
                          capture_output=True, text=True)


@unittest.skipUnless(yaml, "needs PyYAML")
class SuWorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text, cls.wf = load_workflow()

    def test_input_env_and_names(self):
        on = self.wf.get("on", self.wf.get(True))
        inputs = on["workflow_dispatch"]["inputs"]
        self.assertEqual((inputs["su"]["type"], inputs["su"]["default"]), ("boolean", False))
        self.assertEqual(inputs["tag"]["default"], "jkm-lx2-personal-pixelos14")
        env = self.wf["env"]
        self.assertEqual(env["SU"], "${{ inputs.su && 'true' || 'false' }}")
        self.assertEqual(env["TAG"], "${{ inputs.su && inputs.tag == 'jkm-lx2-personal-pixelos14' && "
                                     "'jkm-lx2-personal-pixelos14-su' || inputs.tag }}")
        self.assertEqual(env["NAME"], "${{ inputs.su && 'ExperienceUpdate-jkm-lx2-pixelos14-su-personal' || "
                                      "'ExperienceUpdate-jkm-lx2-pixelos14-personal' }}")
        self.assertEqual(env["DOC"], "${{ inputs.su && 'docs/releases/jkm-lx2-personal-pixelos14-su.md' || "
                                     "'docs/releases/jkm-lx2-personal-pixelos14.md' }}")
        self.assertEqual(env["BN_PREFIX"], "${{ inputs.su && 'PX14S' || 'PX14' }}")
        self.assertIn("57882c654af38baf6727bfeec7bd38310347e01345df95aecf997c8820a3660c", env["EXPECTED_IMAGE_SHA256"])
        self.assertEqual(self.wf["concurrency"]["group"], "jkm-lx2-personal-pixelos14${{ inputs.su && '-su' || '' }}")
        self.assertEqual(self.wf["jobs"]["release"]["concurrency"]["group"], "ota-pixel-experience-jkm-lx2")
        self.assertNotIn("TAG", self.wf["jobs"]["release"].get("env", {}))   # the workflow's TAG, not inputs.tag
        art = "jkm-lx2-personal-pixelos14${{ inputs.su && '-su' || '' }}-${{ github.run_id }}"
        names = [s["with"]["name"] for j in ("build", "release") for s in self.wf["jobs"][j]["steps"]
                 if s.get("uses", "").startswith(("actions/upload-artifact", "actions/download-artifact"))]
        self.assertEqual(names, [art, art])
        build = step(self.wf, "build", "Build the EROFS system image")["run"]
        for want in ("profile=pixelos14-su", "add=(--add-manifest scripts/gsi/phh-su/manifest.json --system-date-utc-plus 1)",
                     '"${excl[@]}" "${add[@]}" --partition-bytes'):
            self.assertIn(want, build)
        static = step(self.wf, "build", "Static image checks")["run"]
        self.assertIn('read -r -a add <<< "$ADD"', static)
        self.assertEqual(static.count('"${excl[@]}" "${add[@]}" --expect-release 14'), static.count("make-erofs-system.py compare"))
        self.assertIn('[[ "$(get build_number)" =~ ^${BN_PREFIX}\\.[0-9]{12}$ ]]', static)
        # set -e ignores a command negated with "!": the checks must be explicit ifs.
        for job in ("build", "release"):
            for st in self.wf["jobs"][job]["steps"]:
                for line in st.get("run", "").splitlines():
                    self.assertIsNone(re.match(r"\s*!\s", line), f"{st.get('name')}: {line.strip()}")
                    self.assertNotIn("; else ! ", line)

    def test_tag_families(self):
        a = step(self.wf, "build", "Release tag is this build's own personal tag")["run"]
        b = step(self.wf, "release", "Release tag is this build's own personal tag")["run"]
        self.assertEqual(a, b)
        tmp = tempfile.mkdtemp()
        try:
            cases = [("false", "jkm-lx2-personal-pixelos14", 0), ("false", "jkm-lx2-personal-pixelos14.2", 0),
                     ("false", "jkm-lx2-personal-pixelos14-test", 0), ("false", "jkm-lx2-personal-pixelos14-sun", 0),
                     ("false", "jkm-lx2-personal-pixelos14-su", 1), ("false", "jkm-lx2-personal-pixelos14-su.2", 1),
                     ("false", "jkm-lx2-personal-pixelos14-su-x", 1), ("false", "ota", 1),
                     ("false", "experience-ui-2.0-jkm-lx2", 1),
                     ("true", "jkm-lx2-personal-pixelos14-su", 0), ("true", "jkm-lx2-personal-pixelos14-su.2", 0),
                     ("true", "jkm-lx2-personal-pixelos14-su-test", 0), ("true", "jkm-lx2-personal-pixelos14", 1),
                     ("true", "jkm-lx2-personal-pixelos14.2", 1), ("true", "jkm-lx2-personal-pixelos14-sun", 1),
                     ("true", "ota", 1), ("true", "", 1)]
            for su, tag, rc in cases:
                with self.subTest(su=su, tag=tag):
                    r = run_bash(a, {"SU": su, "TAG": tag}, tmp)
                    self.assertEqual(r.returncode != 0, bool(rc), r.stdout + r.stderr)
        finally:
            shutil.rmtree(tmp)

    def test_readme_for_the_zip(self):
        z = step(self.wf, "build", "Build the TWRP zip")["run"]
        m = re.search(r"sed '(s/and no root \(su\)\\\./[^']*)'", z)
        self.assertIsNotNone(m)
        with open(os.path.join(DEV, "README-pixelos14.txt")) as f:
            plain = f.read()
        self.assertEqual(plain.count("and no root (su)."), 1)
        out = subprocess.run(["sed", m.group(1)], input=plain, capture_output=True, text=True, check=True).stdout
        with open(SU_README) as f:
            head = f.read()
        readme = head + out
        self.assertNotIn("and no root (su).", readme)
        self.assertIn("THIS su build adds phh su", readme)
        text = readme.format(name="ExperienceUpdate-jkm-lx2-pixelos14-su-personal.zip")   # as make-flashable-zip.py does
        for want in ("WITH PHH SU (ROOT)", "/system/xbin/su", "PERMISSIVE", "NOT BOOT-TESTED", "fastboot",
                     "ExperienceUpdate-jkm-lx2-pixelos14-su-personal.zip"):
            self.assertIn(want, text)
        self.assertIn('title="PixelOS 14 with phh su + Iceows kernel (keeps data)"', z)

    def _assets(self, cwd, su):
        os.makedirs(os.path.join(cwd, "assets"))
        os.makedirs(os.path.join(cwd, "scripts", "gsi", "devices", "jkm-lx2"))
        shutil.copy(os.path.join(DEV, "remove-pixelos14.txt"), os.path.join(cwd, "scripts", "gsi", "devices", "jkm-lx2"))
        bn = "PX14S.202612151400" if su else "PX14.202612151400"
        rm = {"build_number": bn, "base_image": "PixelOS.img.xz", "base_image_sha256": "a" * 64,
              "base_fingerprint": _px.FP14, "security_patch": "2024-08-05", "image_bytes": 1967661056,
              "free_bytes": 20606083072, "partition_bytes": 22573744128, "image_sha256": "b" * 64,
              "erofs": {"mkfs": "mkfs.erofs -zlz4hc,12", "erofs_utils": "1.7.1"},
              "removed_for_device": [{"path": p, "bytes": 1 << 20} for p in _px.removal_list()]}
        if su:
            with open(PHH_MANIFEST) as f:
                pins = json.load(f)
            rm["added"] = {"source": pins["source"]["url"], "bytes": 1494915,
                           "paths": [{"path": e["path"], "type": "dir", "mode": e["mode"], "uid": e["uid"], "gid": e["gid"],
                                      "selinux": e["selinux"]} for e in pins["dirs"]] +
                                    [{"path": e["path"], "type": "file", "mode": e["mode"], "uid": e["uid"], "gid": e["gid"],
                                      "selinux": e["selinux"], "bytes": e["size"], "sha256": e["sha256"]} for e in pins["files"]],
                           "policy": {"policy_checked": True, "fragment_statements": 188, "missing_statements": 0}}
            rm["pure_base"] = {"properties_unchanged": False, "changed_properties": [
                {"file": "/system/build.prop", "property": "ro.system.build.date.utc", "base": 1724494044, "image": 1724494045}]}
        files = {"repack-manifest.json": rm,
                 "verification.json": {"checks": [{"check": "x", "ok": True}]},
                 "kernel-check.json": {"checks": [{"ok": True}], "info": {
                     "bytes": 13094912, "sha256": "c" * 64, "kernel": {"banner": "Linux version 4.9.148+"},
                     "selinux_cmdline": "permissive", "os_patch_level": {"image": "2019-05", "stock": "2020-10"}}}}
        for n, v in files.items():
            with open(os.path.join(cwd, "assets", n), "w") as f:
                json.dump(v, f)
        with open(os.path.join(cwd, "assets", "SHA256SUMS"), "w") as f:
            f.write("d" * 64 + "  x.zip\n")
        return bn

    def test_release_notes_step(self):
        script = step(self.wf, "release", "Release notes and changelog")["run"]
        for su, doc in (("true", SU_DOC), ("false", PLAIN_DOC)):
            with self.subTest(su=su):
                tmp = tempfile.mkdtemp()
                try:
                    self._assets(tmp, su == "true")
                    r = run_bash(script, {"SU": su, "DOC": doc}, tmp)
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                    with open(os.path.join(tmp, "release-notes.md")) as f:
                        notes = f.read()
                    with open(os.path.join(tmp, "changelog.txt")) as f:
                        log = f.read()
                    if su == "true":
                        self.assertTrue(log.startswith(SU_FIRST_LINE), log[:100])
                        for want in ("`/system/xbin/su` file 4750 0:2000 `u:object_r:su_exec:s0`",
                                     "`/system/bin/phh-su` file 0755 0:2000 `u:object_r:phhsu_exec:s0`",
                                     "all 188 phh su policy statements", "and the phh su files added below",
                                     "exactly the phh su paths added",
                                     "`ro.system.build.date.utc` in `/system/build.prop` 1724494044 -> 1724494045"):
                            self.assertIn(want, notes)
                    else:
                        self.assertTrue(log.startswith(_px.FIRST_LINE), log[:100])
                        self.assertNotIn("phh su", notes)
                    self.assertIn("**Not boot-tested. Not tried on a phone.**", notes)
                finally:
                    shutil.rmtree(tmp)
        # A plain doc with su (or the su doc without) is refused by the step.
        tmp = tempfile.mkdtemp()
        try:
            self._assets(tmp, True)
            r = run_bash(script, {"SU": "true", "DOC": PLAIN_DOC}, tmp)
            self.assertNotEqual(r.returncode, 0)
        finally:
            shutil.rmtree(tmp)


@unittest.skipUnless(yaml, "needs PyYAML")
class ManifestChannelsTest(unittest.TestCase):
    """The "Write pixel-experience-jkm-lx2.json" step, run against a fake live manifest with the real
    make-pe-manifest.py (nothing is uploaded: that is the next step)."""

    @classmethod
    def setUpClass(cls):
        _, wf = load_workflow()
        cls.script = step(wf, "release", "Write pixel-experience-jkm-lx2.json")["run"]

    def build_entry(self, bn, version, sdk=34, av="14", date=1724494044):
        return {"version": version, "android_version": av, "sdk": sdk, "build_number": bn, "date": "2026-12-14",
                "url": f"https://github.com/o/r/releases/download/t-{bn}/x.zip", "size": 10, "sha256": "e" * 64,
                "changelog": "x", "boot_tested": False, "data": "keep",
                "requires": {"from_sdk": [33, 34] if sdk == 34 else [32, 33], "experience_ui": False},
                "system_build_date_utc": date}

    def run_step(self, su, channels, live, date=None):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        name = "ExperienceUpdate-jkm-lx2-pixelos14-su-personal" if su else "ExperienceUpdate-jkm-lx2-pixelos14-personal"
        bn = ("PX14S." if su else "PX14.") + "202612151400"
        os.makedirs(os.path.join(tmp, "assets"))
        with open(os.path.join(tmp, "assets", name + ".zip"), "wb") as f:
            f.write(b"PK zip")
        with open(os.path.join(tmp, "assets", "repack-manifest.json"), "w") as f:
            json.dump({"build_number": bn}, f)
        with open(os.path.join(tmp, "assets", "system-build.prop"), "w") as f:
            # The su image's date is the base's + 1 (--system-date-utc-plus 1).
            f.write(f"ro.build.version.sdk=34\nro.system.build.date.utc={date or (1724494045 if su else 1724494044)}\n")
        first = SU_FIRST_LINE if su else _px.FIRST_LINE
        with open(os.path.join(tmp, "changelog.txt"), "w") as f:
            f.write(first + " fastboot flash kernel ...\n")
        os.makedirs(os.path.join(tmp, "scripts", "ci"))
        os.makedirs(os.path.join(tmp, "scripts", "rom"))
        os.makedirs(os.path.join(tmp, "fixture"))
        with open(os.path.join(tmp, "fixture", "pixel-experience-jkm-lx2.json"), "w") as f:
            json.dump(live, f)
        with open(os.path.join(tmp, "scripts", "ci", "pe-manifest-base.sh"), "w") as f:
            f.write('mkdir -p "$2"; cp "fixture/$1" "$2/$1"; echo "base: the live $1"\n')
        shutil.copy(os.path.join(REPO, "scripts", "rom", "make-pe-manifest.py"), os.path.join(tmp, "scripts", "rom"))
        genv = os.path.join(tmp, "github.env")
        env = {"SU": "true" if su else "false", "NAME": name, "TAG": "jkm-lx2-personal-pixelos14" + ("-su" if su else ""),
               "BN_PREFIX": "PX14S" if su else "PX14", "OFFER_CHANNELS": channels,
               "OTA_MANIFEST": "pixel-experience-jkm-lx2.json", "GITHUB_REPOSITORY": "o/r", "GITHUB_ENV": genv}
        r = run_bash(self.script, env, tmp)
        out = None
        if r.returncode == 0:
            with open(os.path.join(tmp, "pixel-experience-jkm-lx2.json")) as f:
                out = json.load(f)
        return r, out

    def live(self, beta_su=False):
        pe13 = self.build_entry("PE13.202612141200", "Pixel Experience 13", 33, "13")
        plain = self.build_entry("PX14.202612150800", "PixelOS 14")
        beta = self.build_entry("PX14S.202612150900", "PixelOS 14 (phh su)", date=1724494045) if beta_su else plain
        return {"schema_version": 2, "product": "Pixel Experience", "device": "jkm-lx2",
                "device_label": "Huawei Y9 2019 (JKM-LX2)", "channels": {"stable": [pe13, plain], "beta": [pe13, beta]}}

    def bns(self, m, ch):
        return [b["build_number"] for b in m["channels"][ch]]

    def test_su_needs_explicit_channels(self):
        r, _ = self.run_step(True, "default", self.live())
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("the su build needs explicit channels", r.stdout + r.stderr)

    def test_su_beta_replaces_the_plain_build_there_only(self):
        live = self.live()
        r, m = self.run_step(True, "beta", live)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(m["channels"]["stable"], live["channels"]["stable"])        # plain stays in stable
        self.assertEqual(self.bns(m, "beta"), ["PE13.202612141200", "PX14S.202612151400"])
        su = m["channels"]["beta"][1]
        self.assertEqual((su["version"], su["requires"]), ("PixelOS 14 (phh su)", {"from_sdk": [33, 34], "experience_ui": False}))
        self.assertIn("/jkm-lx2-personal-pixelos14-su/ExperienceUpdate-jkm-lx2-pixelos14-su-personal.zip", su["url"])
        self.assertTrue(su["changelog"].startswith(SU_FIRST_LINE))
        self.assertEqual(su["system_build_date_utc"], 1724494045)
        self.assertIn("the su build replaces any plain PixelOS 14 build in beta", r.stdout)

    def test_su_and_plain_never_share_the_system_date(self):
        # An su image with the plain build's date (no --system-date-utc-plus) is refused, and so
        # is a plain build with the su build's date.
        r, _ = self.run_step(True, "beta", self.live(), date=1724494044)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("is also the other PixelOS 14 build's", r.stdout + r.stderr)
        r, _ = self.run_step(False, "stable", self.live(beta_su=True), date=1724494045)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("is also the other PixelOS 14 build's", r.stdout + r.stderr)

    def test_plain_default_leaves_an_su_build_in_beta_alone(self):
        live = self.live(beta_su=True)
        r, m = self.run_step(False, "default", live)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(m["channels"]["beta"], live["channels"]["beta"])
        self.assertEqual(self.bns(m, "stable"), ["PE13.202612141200", "PX14.202612151400"])
        self.assertIn("this plain build goes to stable only", r.stdout)
        # Without an su build in beta, "default" is stable and beta, as before.
        r, m = self.run_step(False, "default", self.live())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.bns(m, "beta"), ["PE13.202612141200", "PX14.202612151400"])
        self.assertEqual(self.bns(m, "stable"), ["PE13.202612141200", "PX14.202612151400"])

    def test_plain_never_replaces_the_su_build_in_its_channel(self):
        for ch in ("beta", "stable and beta"):
            with self.subTest(ch):
                r, _ = self.run_step(False, ch, self.live(beta_su=True))
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("offers the PixelOS 14 su build; a plain build does not replace it", r.stdout + r.stderr)

    def test_su_republish_and_explicit_stable(self):
        r, m = self.run_step(True, "beta", self.live(beta_su=True))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.bns(m, "beta"), ["PE13.202612141200", "PX14S.202612151400"])
        r, m = self.run_step(True, "stable", self.live())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.bns(m, "stable"), ["PE13.202612141200", "PX14S.202612151400"])
        self.assertEqual(self.bns(m, "beta"), ["PE13.202612141200", "PX14.202612150800"])


class SuDocTest(unittest.TestCase):
    def test_doc(self):
        with open(SU_DOC) as f:
            doc = f.read()
        log = doc[doc.index("<!-- changelog -->") + len("<!-- changelog -->"):doc.index("<!-- /changelog -->")]
        lines = [l.strip() for l in log.splitlines() if l.strip()]
        self.assertTrue(lines[0].startswith(SU_FIRST_LINE), lines[0])
        joined = " ".join(lines).lower()
        for want in ("propimitationhooks", "not boot-tested", "permissive", "fastboot flash kernel", "factory reset",
                     "phh su", "superuser", "any app you grant root"):
            self.assertIn(want, joined)
        flat = " ".join(doc.split())
        for want in ("Not boot-tested. Not tried on a phone.", "jkm-lx2-personal-pixelos14.md", "/system/xbin/su",
                     "u:object_r:phhsu_exec:s0", "u:object_r:su_exec:s0", "04750 root:shell", "188 statements",
                     "PX14S.", "PixelOS 14 (phh su)", "beta", "stable keeps the plain build",
                     "ExperienceUpdate-jkm-lx2-pixelos14-su-personal.zip", "CONFIG_COMPAT=y", "permissive"):
            self.assertIn(want, flat)
        self.assertNotRegex(flat.lower(), r"\b(tested on|booted on|boots on) (a|the|this|my) (phone|device)")
        with open(SU_README) as f:
            readme = f.read()
        self.assertNotIn("{", readme)
        self.assertNotIn("}", readme)


if __name__ == "__main__":
    unittest.main()
