"""Tests for scripts/gsi/add-phh-su.py (phh-su for the Experience UI 2.0 / Pixel Experience 12.1 GSI):
CIL statement parsing, phhsu fragment extraction and merge, the *_sepolicy_and_mapping.sha256
computation, file_contexts lookup, the pinned payload, and apply/refusal on miniature ext4 images.
Run: python3 -m unittest discover -s tests/rom
"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
GSI = os.path.join(REPO, "scripts", "gsi")
DATA = os.path.join(GSI, "phh-su")
HAVE_E2FS = all(shutil.which(t) for t in ("mke2fs", "debugfs", "e2fsck", "dumpe2fs"))

spec = importlib.util.spec_from_file_location("add_phh_su", os.path.join(GSI, "add-phh-su.py"))
su = importlib.util.module_from_spec(spec)
spec.loader.exec_module(su)

MAN = su.load_manifest()
SX = "system/system_ext/etc/selinux"
PLAT = "system/etc/selinux"


def sha(b):
    return hashlib.sha256(b).hexdigest()


class CilParseTest(unittest.TestCase):
    def test_statements_strip_comments_and_normalise(self):
        text = ';; header\n(type a)\n(allow  a\n   b (file (read ;c\n open)))\n(typetransition a b file "x y")\n'
        self.assertEqual(su.cil_statements(text),
                         ["(type a)", "(allow a b (file (read open)))", '(typetransition a b file "x y")'])

    def test_unbalanced(self):
        for bad in ("(type a", "(type a))", "type a"):
            with self.assertRaises(ValueError):
                su.cil_statements(bad)

    def test_parse_render_roundtrip(self):
        s = "(allow appdomain phhsu_daemon (unix_stream_socket (read write connectto)))"
        t = su.parse_sexpr(s)
        self.assertEqual(t, ["allow", "appdomain", "phhsu_daemon", ["unix_stream_socket", ["read", "write", "connectto"]]])
        self.assertEqual(su.render(t), s)


class FragmentTest(unittest.TestCase):
    POLICY = """
(type phhsu_daemon)
(type other)
(typeattributeset domain (other phhsu_daemon init))
(typeattributeset exec_type (other_exec))
(allow phhsu_daemon self (capability (setuid)))
(allow other self (capability (setuid)))
(typetransition init phhsu_exec process phhsu_daemon)
"""

    def test_extract_reduces_attributes(self):
        frag = su.extract_fragment(self.POLICY)
        self.assertEqual(frag, ["(type phhsu_daemon)", "(typeattributeset domain (phhsu_daemon))",
                                "(allow phhsu_daemon self (capability (setuid)))",
                                "(typetransition init phhsu_exec process phhsu_daemon)"])

    def test_extract_refuses_attribute_expressions(self):
        with self.assertRaises(ValueError):
            su.extract_fragment("(typeattributeset base_typeattr_1 (and (domain) (not (phhsu_daemon))))")

    def test_missing_uses_sets(self):
        frag = ["(type phhsu_daemon)", "(typeattributeset domain (phhsu_daemon))",
                "(typeattributeset coredomain (phhsu_daemon))",
                "(allow phhsu_daemon self (capability (setuid setgid)))",
                "(allow phhsu_daemon self (process (fork)))",
                "(typetransition init phhsu_exec process phhsu_daemon)"]
        plat = "(typeattributeset domain (init))\n(typeattributeset coredomain (init))\n"
        sx = ("(type phhsu_daemon)\n(typeattributeset domain (phhsu_daemon other))\n"
              "(allow phhsu_daemon self (capability (setuid)))\n(allow phhsu_daemon self (capability (setgid kill)))\n")
        miss = su.missing_statements(frag, [plat, sx])
        self.assertEqual(miss, ["(typeattributeset coredomain (phhsu_daemon))",
                                "(allow phhsu_daemon self (process (fork)))",
                                "(typetransition init phhsu_exec process phhsu_daemon)"])
        self.assertEqual(su.missing_statements(frag, [plat, sx + "\n".join(miss)]), [])

    def test_merge(self):
        self.assertEqual(su.merge_cil("(type a)\n", []), "(type a)\n")
        merged = su.merge_cil("(type a)", ["(type phhsu_daemon)"])
        self.assertEqual(merged, "(type a)\n" + su.CIL_MARK + "\n(type phhsu_daemon)\n")
        self.assertEqual(su.cil_statements(merged), ["(type a)", "(type phhsu_daemon)"])
        with self.assertRaises(ValueError):
            su.merge_cil(merged, ["(type phhsu_exec)"])


class HashTest(unittest.TestCase):
    def test_policy_and_mapping_is_cat_sha256(self):
        # AOSP: cat <x>_sepolicy.cil <mapping> | sha256sum
        self.assertEqual(su.policy_and_mapping_sha256(b"(type a)\n", b"(typeattribute a_32_0)\n"),
                         sha(b"(type a)\n(typeattribute a_32_0)\n"))
        self.assertEqual(su.policy_and_mapping_sha256(b"x"), sha(b"x"))

    def test_find_hash_mapping(self):
        cil = b"(type a)\n"
        maps = {"31.0.cil": b"31", "32.0.cil": b"32"}
        self.assertEqual(su.find_hash_mapping(cil, maps, sha(cil + b"32") + "\n"), "32.0.cil")
        self.assertEqual(su.find_hash_mapping(cil, maps, sha(cil + b"31")), "31.0.cil")
        self.assertIsNone(su.find_hash_mapping(cil, maps, sha(cil)))
        self.assertIs(su.find_hash_mapping(cil, maps, "0" * 64), False)


class FileContextsTest(unittest.TestCase):
    FC = ("/system(/.*)?\t\tu:object_r:system_file:s0\n"
          "/system/bin/.*-su\tu:object_r:wrong:s0\n"
          "/system/xbin/su\t\tu:object_r:su_exec:s0\n"
          "/system/bin/phh-su                   u:object_r:phhsu_exec:s0\n"
          "/system/xbin(/.*)?\t-d\tu:object_r:dir_only:s0\n")

    def test_lookup(self):
        e = su.parse_file_contexts(self.FC)
        self.assertEqual(su.fc_lookup(e, "/system/bin/phh-su", "file")[0], "u:object_r:phhsu_exec:s0")  # exact wins
        self.assertEqual(su.fc_lookup(e, "/system/bin/x-su", "file")[0], "u:object_r:wrong:s0")  # later regex wins
        self.assertEqual(su.fc_lookup(e, "/system/xbin/su", "file")[0], "u:object_r:su_exec:s0")
        self.assertEqual(su.fc_lookup(e, "/system/xbin", "dir")[0], "u:object_r:dir_only:s0")
        self.assertEqual(su.fc_lookup(e, "/system/xbin", "file")[0], "u:object_r:system_file:s0")  # -d only for dirs
        self.assertEqual(su.fc_lookup(e, "/vendor/x", "file"), (None, None))

    def test_pinned_lines_label_payload_like_phh(self):
        with open(os.path.join(DATA, MAN["policy"]["file_contexts"])) as f:
            e = su.parse_file_contexts(f.read())
        for d in MAN["dirs"]:
            self.assertEqual(su.fc_lookup(e, d["path"], "dir")[0], d["selinux"])
        for x in MAN["files"]:
            self.assertEqual(su.fc_lookup(e, x["path"], "file")[0], x["selinux"])


class PinnedPayloadTest(unittest.TestCase):
    def test_payload_matches_pins_and_is_small(self):
        su.check_payload(DATA, MAN)
        self.assertLess(sum(x["size"] for x in MAN["files"]), 2 << 20)
        for x in MAN["files"]:
            self.assertEqual(os.path.getsize(os.path.join(DATA, x["payload"])), x["size"])
        self.assertRegex(MAN["source"]["url"], r"^https://github\.com/phhusson/treble_experimentations/releases/download/v416/")
        self.assertTrue(re.fullmatch(r"[0-9a-f]{64}", MAN["source"]["xz_sha256"]))
        self.assertEqual(MAN["target"]["sdk"], "32")

    def test_what_phh_ships(self):
        files = {x["path"]: x for x in MAN["files"]}
        self.assertEqual((files["/system/bin/phh-su"]["mode"], files["/system/bin/phh-su"]["selinux"]),
                         ("0755", "u:object_r:phhsu_exec:s0"))
        self.assertEqual((files["/system/xbin/su"]["mode"], files["/system/xbin/su"]["gid"]), ("4750", 2000))
        with open(os.path.join(DATA, files["/system/etc/init/su.rc"]["payload"])) as f:
            self.assertEqual(f.read(), "service sudaemon /system/bin/phh-su --daemon\n    class main\n")
        self.assertIn("/system/app/me.phh.superuser/me.phh.superuser.apk", files)
        # Experience Settings runs the first su it finds; apps cannot search /system/xbin (0750
        # root:shell), so /system/bin/phh-su is the one it uses.
        root_kt = os.path.join(REPO, "apps/experience-suite/settings/src/main/java/com/experience/settings/update/Root.kt")
        if os.path.exists(root_kt):
            with open(root_kt) as f:
                self.assertIn('"/system/bin/phh-su"', f.read())

    def test_fragment(self):
        frag = su.read_fragment(DATA, MAN)
        self.assertEqual(len(frag), 188)
        for s in ("(type phhsu_daemon)", "(type phhsu_exec)", "(typeattributeset exec_type (phhsu_exec))",
                  "(typetransition init phhsu_exec process phhsu_daemon)",
                  "(allow appdomain phhsu_daemon (unix_stream_socket (read write connectto)))",
                  "(allow appdomain phhsu_exec (file (read getattr execute open execute_no_trans)))"):
            self.assertIn(s, frag)
        for s in frag:
            if s.startswith("(typeattributeset "):
                self.assertTrue(all(su.PHHSU_ATOM.fullmatch(m) for m in su.parse_sexpr(s)[2]), s)


PLAT_CIL = "(type su)\n(type su_exec)\n(type init)\n(typeattributeset domain (init su))\n"
SX_CIL_NO_PHHSU = "(type vndk_detect)\n(typeattributeset domain (vndk_detect))\n"
MAP32 = b"(typeattribute x_32_0)\n"
PLAT_FC = "/system(/.*)?\t\tu:object_r:system_file:s0\n/system/xbin/su\t\tu:object_r:su_exec:s0\n"


def touch(root, rel, content):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(content if isinstance(content, bytes) else content.encode())


@unittest.skipUnless(HAVE_E2FS, "e2fsprogs missing")
class ApplyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def image(self, sdk="32", sx_cil=SX_CIL_NO_PHHSU, sx_fc="", extra=None, plat_cil=PLAT_CIL, sx_sha=None):
        tree = os.path.join(self.tmp, "tree")
        shutil.rmtree(tree, ignore_errors=True)
        touch(tree, "system/build.prop", f"ro.build.version.sdk={sdk}\nro.build.version.release=12\n")
        for d in ("system/bin", "system/etc/init", "system/app"):
            os.makedirs(os.path.join(tree, d), exist_ok=True)
        touch(tree, f"{PLAT}/plat_sepolicy.cil", plat_cil)
        touch(tree, f"{PLAT}/mapping/32.0.cil", MAP32)
        touch(tree, f"{PLAT}/plat_sepolicy_and_mapping.sha256", sha(plat_cil.encode() + MAP32) + "\n")
        touch(tree, f"{PLAT}/plat_file_contexts", PLAT_FC)
        touch(tree, f"{SX}/system_ext_sepolicy.cil", sx_cil)
        touch(tree, f"{SX}/mapping/32.0.cil", MAP32)
        touch(tree, f"{SX}/mapping/28.0.compat.cil", b"")
        touch(tree, f"{SX}/system_ext_sepolicy_and_mapping.sha256",
              sx_sha if sx_sha is not None else sha(sx_cil.encode() + MAP32) + "\n")
        touch(tree, f"{SX}/system_ext_file_contexts", sx_fc)
        for rel, content in (extra or {}).items():
            touch(tree, rel, content)
        img = os.path.join(self.tmp, "system.img")
        if os.path.exists(img):
            os.remove(img)
        subprocess.run(["mke2fs", "-q", "-t", "ext4", "-b", "4096", "-O", "^metadata_csum,^64bit",
                        "-d", tree, img, "24M"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return img

    def run_apply(self, img, *extra):
        su.main(["--work", self.tmp, "apply", "--image", img, *extra])

    def refused(self, img, pattern, *extra):
        with self.assertRaises(SystemExit) as cm:
            self.run_apply(img, *extra)
        self.assertRegex(str(cm.exception.code), pattern)

    def dump(self, img, path):
        return su.Image(img, self.tmp).read(path)

    def test_apply_merges_missing_policy(self):
        img = self.image()
        rm = os.path.join(self.tmp, "repack-manifest.json")
        with open(rm, "w") as f:
            json.dump({"profile": "pe12"}, f)
        report = os.path.join(self.tmp, "report.json")
        self.run_apply(img, "--repack-manifest", rm, "--report", report)
        fs = su.Image(img, self.tmp)
        self.assertEqual(su.verify_image(fs, MAN), [])
        self.assertEqual(fs.stat("/system/xbin/su")["mode"], "4750")
        self.assertEqual(fs.label("/system/bin/phh-su"), "u:object_r:phhsu_exec:s0")
        self.assertIn("crtime: 0x495c0780", fs.query('stat "/system/bin/phh-su"'))
        cil = self.dump(img, f"/{SX}/system_ext_sepolicy.cil")
        self.assertTrue(cil.startswith(SX_CIL_NO_PHHSU.encode()))
        self.assertEqual(su.missing_statements(su.read_fragment(DATA, MAN), [PLAT_CIL, cil.decode()]), [])
        self.assertEqual(self.dump(img, f"/{SX}/system_ext_sepolicy_and_mapping.sha256"),
                         (sha(cil + MAP32) + "\n").encode())
        # the plat policy is never touched
        self.assertEqual(self.dump(img, f"/{PLAT}/plat_sepolicy.cil"), PLAT_CIL.encode())
        fc = self.dump(img, f"/{SX}/system_ext_file_contexts").decode()
        self.assertIn("/system/bin/phh-su", fc)
        self.assertNotIn("/system/xbin/su", fc)  # plat_file_contexts already labels it
        with open(rm) as f:
            self.assertEqual(json.load(f)["phh_su"]["policy_statements_added"], 188)
        with open(report) as f:
            self.assertEqual(json.load(f)["record"]["system_ext_sha256"]["mapping"], "32.0.cil")
        self.assertEqual(subprocess.run(["e2fsck", "-fn", img], capture_output=True).returncode, 0)
        su.main(["--work", self.tmp, "verify", "--image", img])
        # a second run refuses: su is already there
        self.refused(img, r"already has su: /system/bin/phh-su")

    def test_apply_policy_already_present(self):
        frag = "\n".join(su.read_fragment(DATA, MAN)) + "\n"
        sx_cil = SX_CIL_NO_PHHSU + frag
        img = self.image(sx_cil=sx_cil, sx_fc="/system/bin/phh-su                   u:object_r:phhsu_exec:s0\n")
        old_sha = self.dump(img, f"/{SX}/system_ext_sepolicy_and_mapping.sha256")
        self.run_apply(img)
        self.assertEqual(self.dump(img, f"/{SX}/system_ext_sepolicy.cil"), sx_cil.encode())
        self.assertEqual(self.dump(img, f"/{SX}/system_ext_sepolicy_and_mapping.sha256"), old_sha)
        self.assertEqual(su.verify_image(su.Image(img, self.tmp), MAN), [])

    def test_refuses_wrong_sdk(self):
        self.refused(self.image(sdk="31"), r"not SDK 32")

    def test_refuses_other_su(self):
        self.refused(self.image(extra={"system/bin/su": "x"}), r"already has su: /system/bin/su")

    def test_refuses_shared_blocks(self):
        img = self.image()
        subprocess.run(["debugfs", "-w", "-R", "feature shared_blocks", img], capture_output=True, check=True)
        self.refused(img, r"shared_blocks")

    def test_refuses_tampered_payload(self):
        payload = os.path.join(self.tmp, "payload-copy")
        shutil.copytree(DATA, payload)
        with open(os.path.join(payload, "payload/system/etc/init/su.rc"), "a") as f:
            f.write("    seclabel u:r:su:s0\n")
        self.refused(self.image(), r"su\.rc has SHA-256 [0-9a-f]{64}, pinned", "--payload", payload)

    def test_refuses_user_policy_without_su_domain(self):
        self.refused(self.image(plat_cil="(type init)\n"), r"does not declare type su")

    def test_refuses_unreproducible_hash(self):
        self.refused(self.image(sx_sha="0" * 64 + "\n"), r"refusing to edit the policy")

    def test_refuses_mismatched_existing_xbin(self):
        img = self.image(extra={"system/xbin/bash": "x"})  # /system/xbin exists, 0755 root:root, unlabeled
        self.refused(img, r"/system/xbin exists with other attributes")

    def test_no_space(self):
        img = self.image()
        fs = su.Image(img, self.tmp)
        _, free, _ = fs.features()
        filler = os.path.join(self.tmp, "filler")
        with open(filler, "wb") as f:
            f.write(b"\xff" * (free - (512 << 10)))  # not zeros: debugfs write skips zero blocks
        subprocess.run(["debugfs", "-w", "-R", f'write "{filler}" /filler', img], capture_output=True, check=True)
        self.refused(img, r"not enough free space")


if __name__ == "__main__":
    unittest.main()
