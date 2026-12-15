#!/usr/bin/env python3
"""Add phh's superuser (phh-su) to an Experience UI 2.0 (Pixel Experience 12.1, SDK 32) system image.

ponces' Pixel Experience 12.1 GSI is built as treble_arm64_bvN ("N": no su). Experience
Settings (update/Root.kt, OpenRecovery.kt) needs a root shell to write TWRP's
OpenRecoveryScript, and on the JKM-LX2 that root is phh-su, as in Experience UI 1.x. This
copies phh-su exactly as phh's own build of the same base ships it: phhusson/
treble_experimentations release v416, system-squeak-arm64-ab-vanilla (treble_arm64_bvS),
pinned by URL and SHA-256 in phh-su/manifest.json. The files are the ones phh's own
phh-securize.sh deletes to remove su:

  /system/bin/phh-su                     su daemon + client (phhsu_exec, 0755 root:shell)
  /system/xbin/su                        AOSP debug su (su_exec, 04750 root:shell; /system/xbin 0750 root:shell)
  /system/etc/init/su.rc                 "service sudaemon /system/bin/phh-su --daemon" (init -> phhsu_daemon)
  /system/app/me.phh.superuser/*.apk     the Superuser app that asks the user to grant requests

The phh image's prebuilt odex/vdex for the app are not copied (they are compiled against
phh's boot image, not PE's; the APK carries its classes.dex). phh-securize.sh is not copied.

SELinux: phh's su policy (the phhsu_daemon/phhsu_exec types, their rules, the init type
transition and the /system/bin/phh-su file context) is part of phh's treble system_ext
sepolicy, which PE 12.1 already ships unchanged; the AOSP su domain is in PE's userdebug
plat_sepolicy.cil. The script checks every statement of phh-su/policy/phhsu.cil against the
image (plat_sepolicy.cil + system_ext_sepolicy.cil) and every file label against the image's
file_contexts. Only statements that are missing are appended to system_ext_sepolicy.cil (and
file_contexts lines to system_ext_file_contexts), after which
system_ext_sepolicy_and_mapping.sha256 is rewritten as AOSP builds it:
sha256(system_ext_sepolicy.cil || system_ext/etc/selinux/mapping/<platform version>.cil).
On PE 12.1 v416 nothing is missing, so no policy file changes.

Run it on the raw image repack-gsi.py --profile pe12 produced (shared blocks already
removed, filesystem with its reserve), before verify-system-image.py and before
fit-device-image.py deduplicates and fits it:

  add-phh-su.py apply --image OUT/image/system.img [--repack-manifest OUT/image/repack-manifest.json]

Other commands:
  add-phh-su.py verify  --image system.img          check an image already carries the pinned phh-su
  add-phh-su.py extract --phh-image IMG[.xz] --out DIR   re-extract the payload from phh's image and
                                                     check it against the pins
  add-phh-su.py fetch   --out DIR [--work DIR]      download the pinned phh image, check it, extract,
                                                     delete the image (for CI without the committed payload)
"""
import argparse
import hashlib
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "phh-su")
MANIFEST = os.path.join(DATA, "manifest.json")
FIXED_TIME = "@1230768000"  # 2009-01-01, as repack-gsi.py

PLAT_SELINUX = "/system/etc/selinux"
SYSEXT_SELINUX = "/system/system_ext/etc/selinux"
CIL_MARK = ";; phh-su policy added by scripts/gsi/add-phh-su.py (from phh v416 system_ext_sepolicy.cil)"
PHHSU_ATOM = re.compile(r"phhsu_\w+")


def log(msg):
    print(f"[phh-su] {msg}", flush=True)


def fail(msg):
    raise SystemExit(f"add-phh-su: {msg}")


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest(path=MANIFEST):
    with open(path) as f:
        return json.load(f)


# ---------------------------------------------------------------------------------------------
# CIL
# ---------------------------------------------------------------------------------------------

def cil_statements(text):
    """Top-level CIL statements of text, whitespace-normalised, comments removed."""
    out, buf, depth, i, n = [], [], 0, 0, len(text)
    while i < n:
        c = text[i]
        if c == ";":
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if c == '"':
            j = text.find('"', i + 1)
            if j < 0:
                raise ValueError("unterminated string in CIL")
            if depth:
                buf.append(text[i:j + 1])
            i = j + 1
            continue
        if c == "(":
            depth += 1
            buf.append(c)
        elif c == ")":
            if depth == 0:
                raise ValueError("unbalanced ')' in CIL")
            depth -= 1
            buf.append(c)
            if depth == 0:
                out.append(normalise("".join(buf)))
                buf = []
        elif depth:
            buf.append(" " if c.isspace() else c)
        elif not c.isspace():
            raise ValueError(f"text outside a CIL statement: {text[i:i + 40]!r}")
        i += 1
    if depth:
        raise ValueError("unbalanced '(' in CIL")
    return out


def normalise(stmt):
    s = re.sub(r"\s+", " ", stmt.strip())
    s = re.sub(r"\(\s+", "(", s)
    return re.sub(r"\s+\)", ")", s)


def parse_sexpr(stmt):
    """'(a b (c d))' -> ['a', 'b', ['c', 'd']]."""
    tokens = re.findall(r'"[^"]*"|\(|\)|[^\s()]+', stmt)
    stack = [[]]
    for t in tokens:
        if t == "(":
            stack.append([])
        elif t == ")":
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(t)
    if len(stack) != 1 or len(stack[0]) != 1:
        raise ValueError(f"bad statement: {stmt[:80]}")
    return stack[0][0]


def render(tree):
    return "(" + " ".join(render(t) if isinstance(t, list) else t for t in tree) + ")"


def atoms(tree):
    for t in tree:
        if isinstance(t, list):
            yield from atoms(t)
        else:
            yield t


def _flat(x):
    return isinstance(x, list) and all(isinstance(a, str) for a in x) and \
        not (x and x[0] in ("and", "or", "not", "xor", "all", "range"))


def extract_fragment(cil_text, match=PHHSU_ATOM):
    """The statements of a policy that exist for the types matching `match`.

    typeattributeset lists are reduced to the matching members, so the fragment can be merged
    into a policy whose attributes have other members. Raises on attribute expressions
    (and/or/not), which cannot be reduced safely."""
    frag, seen = [], set()
    for s in cil_statements(cil_text):
        t = parse_sexpr(s)
        if not any(match.fullmatch(a) for a in atoms(t)):
            continue
        if t[0] == "typeattributeset":
            if not _flat(t[2]):
                raise ValueError(f"attribute expression mentions phhsu types: {s[:120]}")
            t = [t[0], t[1], [m for m in t[2] if match.fullmatch(m)]]
            s = render(t)
        if s not in seen:
            seen.add(s)
            frag.append(s)
    return frag


AV_RULES = ("allow", "auditallow", "dontaudit", "neverallow")


def missing_statements(fragment, policy_texts):
    """Statements of fragment not already in effect in the given CIL policies.

    typeattributeset members are compared as sets (union of every typeattributeset of that
    attribute); av rules as (rule, source, target, class) -> permission sets; everything else
    by normalised text."""
    texts, attrs, av = set(), {}, {}
    for text in policy_texts:
        for s in cil_statements(text):
            texts.add(s)
            if not s.startswith(("(typeattributeset ",) + tuple(f"({r} " for r in AV_RULES)):
                continue
            t = parse_sexpr(s)
            if t[0] == "typeattributeset" and len(t) == 3 and _flat(t[2]):
                attrs.setdefault(t[1], set()).update(t[2])
            elif t[0] in AV_RULES and len(t) == 4 and isinstance(t[3], list) and len(t[3]) == 2 \
                    and isinstance(t[3][0], str) and _flat(t[3][1]):
                av.setdefault((t[0], t[1], t[2], t[3][0]), set()).update(t[3][1])
    out = []
    for s in fragment:
        s = normalise(s)
        t = parse_sexpr(s)
        if t[0] == "typeattributeset" and len(t) == 3 and _flat(t[2]):
            need = [m for m in t[2] if m not in attrs.get(t[1], ())]
            if need:
                out.append(render([t[0], t[1], need]))
        elif t[0] in AV_RULES and len(t) == 4 and isinstance(t[3], list) and len(t[3]) == 2 \
                and isinstance(t[3][0], str) and _flat(t[3][1]):
            if not set(t[3][1]) <= av.get((t[0], t[1], t[2], t[3][0]), set()):
                out.append(s)
        elif s not in texts:
            out.append(s)
    return out


def merge_cil(text, additions):
    """text with additions appended (one statement per line) under a marker comment."""
    if not additions:
        return text
    if CIL_MARK in text:
        raise ValueError("phh-su statements were already appended to this policy")
    sep = "" if text.endswith("\n") or not text else "\n"
    return text + sep + CIL_MARK + "\n" + "\n".join(additions) + "\n"


# ---------------------------------------------------------------------------------------------
# *_sepolicy_and_mapping.sha256
# ---------------------------------------------------------------------------------------------

def policy_and_mapping_sha256(cil, mapping=None):
    """AOSP system/sepolicy Android.bp: `cat <x>_sepolicy.cil <x>_mapping_file | sha256sum`.

    The mapping file is the partition's own mapping/<PLATFORM_SEPOLICY_VERSION>.cil (32.0 on
    12L); init (system/core/init/selinux.cpp FindPrecompiledSplitPolicy) compares the first line
    of the file with the vendor's precompiled_sepolicy.<x>_sepolicy_and_mapping.sha256 and
    compiles the policy on the device whenever any of them differ or the vendor lacks one."""
    return sha256_bytes(cil + (mapping or b""))


def find_hash_mapping(cil, mappings, recorded):
    """Which mapping/<v>.cil (None = no mapping file) reproduces the recorded hash, or False."""
    recorded = recorded.strip()
    for name in sorted(mappings, key=lambda n: [int(x) for x in re.findall(r"\d+", n)], reverse=True):
        if policy_and_mapping_sha256(cil, mappings[name]) == recorded:
            return name
    if policy_and_mapping_sha256(cil) == recorded:
        return None
    return False


# ---------------------------------------------------------------------------------------------
# file_contexts (libselinux label_file semantics, enough for plain paths)
# ---------------------------------------------------------------------------------------------

FC_TYPES = {"--": "file", "-d": "dir", "-l": "lnk", "-c": "chr", "-b": "blk", "-s": "sock", "-p": "fifo"}


def parse_file_contexts(text):
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        f = line.split()
        if len(f) == 2:
            out.append((f[0], None, f[1], line))
        elif len(f) == 3 and f[1] in FC_TYPES:
            out.append((f[0], FC_TYPES[f[1]], f[2], line))
    return out


def _has_meta(spec):
    return re.search(r"[.^$?*+|\[({\\]", spec) is not None


def fc_lookup(entries, path, ftype):
    """Context libselinux gives path: specs without regex metacharacters win over regex specs;
    within each group the last matching spec wins (files are read in order plat, system_ext...)."""
    exact = [e for e in entries if not _has_meta(e[0])]
    regex = [e for e in entries if _has_meta(e[0])]
    for group in (exact, regex):
        for spec, t, ctx, line in reversed(group):
            if t is not None and t != ftype:
                continue
            if re.fullmatch(spec, path):
                return ctx, line
    return None, None


# ---------------------------------------------------------------------------------------------
# ext4 image (debugfs)
# ---------------------------------------------------------------------------------------------

class Image:
    def __init__(self, path, work):
        self.path = path
        self.work = work
        self.cmds = []
        self.labels = {}

    def query(self, cmd):
        return subprocess.run(["debugfs", "-R", cmd, self.path], capture_output=True, text=True).stdout

    def exists(self, path):
        return "Inode:" in self.query(f'stat "{path}"')

    def stat(self, path):
        out = self.query(f'stat "{path}"')
        if "Inode:" not in out:
            return None
        kind = re.search(r"Type:\s+(\w+)", out).group(1)
        mode = re.search(r"Mode:\s+(\d+)", out).group(1)
        uid, gid = re.search(r"User:\s+(\d+)\s+Group:\s+(\d+)", out).groups()
        size = int(re.search(r"Size:\s+(\d+)", out).group(1))
        return {"type": kind, "mode": "%04o" % int(mode, 8), "uid": int(uid), "gid": int(gid), "size": size}

    def label(self, path):
        m = re.search(r'= "(.*)\\000"', self.query(f'ea_get "{path}" security.selinux'))
        return m.group(1) if m else None

    def read(self, path):
        local = os.path.join(self.work, "dump-" + sha256_bytes(path.encode())[:12])
        subprocess.run(["debugfs", "-R", f'dump "{path}" "{local}"', self.path], capture_output=True)
        if not os.path.exists(local):
            return None
        with open(local, "rb") as f:
            data = f.read()
        os.remove(local)
        return data

    def listdir(self, path):
        names = []
        for l in self.query(f'ls -p "{path}"').splitlines():
            e = l.split("/")
            if l.startswith("/") and len(e) >= 6 and e[5] not in (".", ".."):
                names.append(e[5])
        return names

    def features(self):
        out = subprocess.run(["dumpe2fs", "-h", self.path], capture_output=True, text=True).stdout
        m = re.search(r"Filesystem features:\s+(.*)", out)
        free = int(re.search(r"Free blocks:\s+(\d+)", out).group(1))
        bs = int(re.search(r"Block size:\s+(\d+)", out).group(1))
        free_inodes = int(re.search(r"Free inodes:\s+(\d+)", out).group(1))
        return (m.group(1).split() if m else []), free * bs, free_inodes

    def _label_file(self, label):
        lf = self.labels.get(label)
        if lf is None:
            lf = os.path.join(self.work, f"label{len(self.labels)}")
            with open(lf, "wb") as f:
                f.write(label.encode() + b"\0")
            self.labels[label] = lf
        return lf

    def set_attrs(self, path, is_dir, mode, uid, gid, label):
        kind = 0o040000 if is_dir else 0o100000
        self.cmds += [
            f'sif "{path}" mode 0{kind | int(mode, 8):o}',
            f'sif "{path}" uid {uid}',
            f'sif "{path}" gid {gid}',
            f'sif "{path}" mtime {FIXED_TIME}',
            f'sif "{path}" atime {FIXED_TIME}',
            f'sif "{path}" ctime {FIXED_TIME}',
            f'sif "{path}" crtime {FIXED_TIME}',
        ]
        if label is not None:  # (only replace() passes None: for a file that had no label)
            self.cmds.append(f'ea_set -f "{self._label_file(label)}" "{path}" security.selinux')

    def mkdir(self, path, mode, uid, gid, label):
        self.cmds.append(f'mkdir "{path}"')
        self.set_attrs(path, True, mode, uid, gid, label)

    def write(self, local, path, mode, uid, gid, label):
        self.cmds.append(f'write "{local}" "{path}"')
        self.set_attrs(path, False, mode, uid, gid, label)

    def replace(self, path, data):
        """Replace a file's content, keeping its inode attributes (label, owner, mode)."""
        st, lab = self.stat(path), self.label(path)
        local = os.path.join(self.work, "new-" + sha256_bytes(path.encode())[:12])
        with open(local, "wb") as f:
            f.write(data)
        tmp = path + ".phh-su-new"
        self.write(local, tmp, st["mode"], st["uid"], st["gid"], lab)
        self.cmds += [f'rm "{path}"', f'ln "{tmp}" "{path}"', f'unlink "{tmp}"']

    def commit(self):
        if not self.cmds:
            return
        script = os.path.join(self.work, "debugfs.cmd")
        with open(script, "w") as f:
            f.write("\n".join(self.cmds) + "\n")
        r = subprocess.run(["debugfs", "-w", "-f", script, self.path], capture_output=True, text=True)
        echoed = {f"debugfs: {c}" for c in self.cmds}
        bad = [l for l in (r.stdout + r.stderr).splitlines()
               if re.search(r"error|not found|could not|cannot|No such|already exists|Bad|Usage|No free space", l, re.I)
               and not l.startswith("debugfs ") and l not in echoed]
        if r.returncode != 0 or bad:
            fail("debugfs reported problems:\n" + "\n".join(bad[:40]))
        log(f"applied {len(self.cmds)} filesystem operations")
        self.cmds = []


def parse_props(text):
    props = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            props[k] = v
    return props


# ---------------------------------------------------------------------------------------------
# payload
# ---------------------------------------------------------------------------------------------

def check_payload(payload, man):
    """Every payload file and policy fragment matches its pinned SHA-256 (else SystemExit)."""
    for e in man["files"]:
        p = os.path.join(payload, e["payload"])
        if not os.path.isfile(p):
            fail(f"payload file missing: {p}")
        got = sha256_file(p)
        if got != e["sha256"]:
            fail(f"payload file {e['payload']} has SHA-256 {got}, pinned {e['sha256']}")
    for key in ("fragment", "file_contexts"):
        p = os.path.join(payload, man["policy"][key])
        if not os.path.isfile(p) or sha256_file(p) != man["policy"][key + "_sha256"]:
            fail(f"policy file {man['policy'][key]} is missing or differs from its pinned SHA-256")


def read_fragment(payload, man):
    with open(os.path.join(payload, man["policy"]["fragment"])) as f:
        return cil_statements(f.read())


def read_fc_lines(payload, man):
    with open(os.path.join(payload, man["policy"]["file_contexts"])) as f:
        return [l.strip() for l in f if l.strip() and not l.startswith("#")]


# ---------------------------------------------------------------------------------------------
# policy on an image
# ---------------------------------------------------------------------------------------------

def plan_policy(img, payload, man):
    """(changes dict path -> new bytes, report dict). Raises SystemExit when the image's policy
    cannot carry phh-su."""
    plat_cil = img.read(f"{PLAT_SELINUX}/plat_sepolicy.cil")
    sx_cil = img.read(f"{SYSEXT_SELINUX}/system_ext_sepolicy.cil")
    if plat_cil is None:
        fail(f"{PLAT_SELINUX}/plat_sepolicy.cil missing: not a split-policy (Treble) system image")
    if sx_cil is None:
        fail(f"{SYSEXT_SELINUX}/system_ext_sepolicy.cil missing: phh's treble policy (phhsu types) lives there")
    plat_stmts = set(cil_statements(plat_cil.decode()))
    for t in man["policy"]["plat_types_required"]:
        if f"(type {t})" not in plat_stmts:
            fail(f"plat_sepolicy.cil does not declare type {t} (the AOSP userdebug su domain /system/xbin/su runs in)")
    fragment = read_fragment(payload, man)
    missing = missing_statements(fragment, [plat_cil.decode(), sx_cil.decode()])
    report = {"fragment_statements": len(fragment), "missing_statements": missing, "file_contexts_added": []}

    # labels the image's own file_contexts give the payload paths
    fc_text = ""
    for p in (f"{PLAT_SELINUX}/plat_file_contexts", f"{SYSEXT_SELINUX}/system_ext_file_contexts"):
        d = img.read(p)
        fc_text += (d.decode() if d else "") + "\n"
    entries = parse_file_contexts(fc_text)
    fc_add = []
    phh_entries = parse_file_contexts("\n".join(read_fc_lines(payload, man)))
    for e in man["dirs"] + man["files"]:
        kind = "dir" if e in man["dirs"] else "file"
        ctx, _ = fc_lookup(entries, e["path"], kind)
        if ctx == e["selinux"]:
            continue
        phh_ctx, line = fc_lookup(phh_entries, e["path"], kind)
        if phh_ctx != e["selinux"]:
            fail(f"image file_contexts label {e['path']} as {ctx}, phh labels it {e['selinux']}, "
                 "and phh-su/policy/file_contexts has no line for it")
        if line not in fc_add:
            fc_add.append(line)
    report["file_contexts_added"] = fc_add

    changes = {}
    if missing or fc_add:
        names = img.listdir(f"{SYSEXT_SELINUX}/mapping")
        mappings = {n: img.read(f"{SYSEXT_SELINUX}/mapping/{n}") for n in names
                    if re.fullmatch(r"\d+\.\d+\.cil", n)}
        sha_path = f"{SYSEXT_SELINUX}/system_ext_sepolicy_and_mapping.sha256"
        recorded = img.read(sha_path)
        if recorded is None:
            fail(f"{sha_path} missing")
        which = find_hash_mapping(sx_cil, mappings, recorded.decode())
        if which is False:
            fail(f"{sha_path} is not sha256(system_ext_sepolicy.cil [+ mapping]): refusing to edit the policy")
        if missing:
            if CIL_MARK in sx_cil.decode():
                fail("system_ext_sepolicy.cil already carries statements added by this script, yet some are missing")
            new_cil = merge_cil(sx_cil.decode(), missing).encode()
            changes[f"{SYSEXT_SELINUX}/system_ext_sepolicy.cil"] = new_cil
            sha = policy_and_mapping_sha256(new_cil, mappings.get(which) if which else None)
            changes[sha_path] = (sha + "\n").encode()
            report["system_ext_sha256"] = {"mapping": which, "old": recorded.decode().strip(), "new": sha}
        if fc_add:
            fc_path = f"{SYSEXT_SELINUX}/system_ext_file_contexts"
            old = img.read(fc_path) or b""
            sep = b"" if old.endswith(b"\n") or not old else b"\n"
            changes[fc_path] = old + sep + ("\n".join(fc_add) + "\n").encode()
    return changes, report


# ---------------------------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------------------------

def require_tools(*tools):
    for t in tools:
        if shutil.which(t) is None:
            fail(f"{t} is required (e2fsprogs)")


def verify_image(img, man):
    """List of problems with the phh-su files in img (empty = all present as pinned)."""
    problems = []
    for e in man["dirs"]:
        st = img.stat(e["path"])
        if st is None or st["type"] != "directory":
            problems.append(f"{e['path']}: missing directory")
            continue
        if (st["mode"], st["uid"], st["gid"]) != (e["mode"], e["uid"], e["gid"]):
            problems.append(f"{e['path']}: {st['mode']} {st['uid']}:{st['gid']} != {e['mode']} {e['uid']}:{e['gid']}")
        if img.label(e["path"]) != e["selinux"]:
            problems.append(f"{e['path']}: label {img.label(e['path'])} != {e['selinux']}")
    for e in man["files"]:
        st = img.stat(e["path"])
        if st is None or st["type"] != "regular":
            problems.append(f"{e['path']}: missing file")
            continue
        if (st["mode"], st["uid"], st["gid"]) != (e["mode"], e["uid"], e["gid"]):
            problems.append(f"{e['path']}: {st['mode']} {st['uid']}:{st['gid']} != {e['mode']} {e['uid']}:{e['gid']}")
        if img.label(e["path"]) != e["selinux"]:
            problems.append(f"{e['path']}: label {img.label(e['path'])} != {e['selinux']}")
        data = img.read(e["path"])
        if data is None or sha256_bytes(data) != e["sha256"]:
            problems.append(f"{e['path']}: content differs from the pinned SHA-256")
    return problems


def cmd_apply(a):
    require_tools("debugfs", "dumpe2fs", "e2fsck")
    man = load_manifest(a.manifest)
    payload = a.payload or DATA
    check_payload(payload, man)
    if not os.path.isfile(a.image):
        fail(f"no image at {a.image}")
    work = tempfile.mkdtemp(prefix="phh-su-", dir=a.work)
    try:
        img = Image(a.image, work)
        feats, free_bytes, free_inodes = img.features()
        if "shared_blocks" in feats:
            fail("the image still has read-only shared blocks (shared_blocks): run this on the image "
                 "repack-gsi.py produced (it unshares them), or run e2fsck -E unshare_blocks first")
        props = parse_props(img.query('cat "/system/build.prop"'))
        if props.get("ro.build.version.sdk") != man["target"]["sdk"]:
            fail(f"image is not SDK {man['target']['sdk']} (ro.build.version.sdk={props.get('ro.build.version.sdk')!r}); "
                 "the payload is phh's Android 12L (v416) build")
        present = [p for p in man["refuse_if_present"] if img.exists(p)]
        if present:
            fail("image already has su: " + ", ".join(present))
        need = sum(-(-e["size"] // 4096) * 4096 for e in man["files"]) + 4096 * (len(man["dirs"]) + 8)
        if free_bytes < need + (1 << 20):
            fail(f"not enough free space in the filesystem: {free_bytes} bytes free, {need} needed (+1 MiB)")
        if free_inodes < len(man["files"]) + len(man["dirs"]) + 4:
            fail("not enough free inodes")

        new_dirs = []
        for e in man["dirs"]:  # checked before anything is written
            st = img.stat(e["path"])
            if st is None:
                new_dirs.append(e)
            elif (st["type"], st["mode"], st["uid"], st["gid"], img.label(e["path"])) != \
                    ("directory", e["mode"], e["uid"], e["gid"], e["selinux"]):
                fail(f"{e['path']} exists with other attributes than phh's ({st}, {img.label(e['path'])})")
        changes, report = plan_policy(img, payload, man)

        for e in new_dirs:
            img.mkdir(e["path"], e["mode"], e["uid"], e["gid"], e["selinux"])
            img.commit()
        for e in man["files"]:
            img.write(os.path.join(payload, e["payload"]), e["path"], e["mode"], e["uid"], e["gid"], e["selinux"])
        img.commit()
        for path, data in changes.items():
            img.replace(path, data)
        img.commit()

        problems = verify_image(img, man)
        for path, data in changes.items():
            if img.read(path) != data:
                problems.append(f"{path}: policy file content not written")
        if problems:
            fail("verification after writing failed:\n  " + "\n  ".join(problems))
        r = subprocess.run(["e2fsck", "-fn", a.image], capture_output=True, text=True)
        if r.returncode != 0:
            fail("e2fsck -fn is not clean after adding phh-su:\n" + r.stdout[-3000:])

        if report["missing_statements"] or report["file_contexts_added"]:
            log(f"policy: appended {len(report['missing_statements'])} statements to system_ext_sepolicy.cil and "
                f"{len(report['file_contexts_added'])} lines to system_ext_file_contexts"
                + ("; system_ext_sepolicy_and_mapping.sha256 rewritten" if report["missing_statements"] else ""))
        else:
            log(f"policy: all {report['fragment_statements']} phh-su statements and every file label are "
                "already in the image's policy; no policy file changed")
        added = sum(e["size"] for e in man["files"])
        log(f"added {len(man['files'])} files ({added} bytes) and {sum(1 for _ in man['dirs'])} directories; e2fsck clean")
        record = {
            "source": man["source"]["url"],
            "source_sha256": man["source"]["xz_sha256"],
            "files": {e["path"]: e["sha256"] for e in man["files"]},
            "policy_statements_added": len(report["missing_statements"]),
            "file_contexts_added": report["file_contexts_added"],
            "system_ext_sha256": report.get("system_ext_sha256"),
            "bytes_added": added,
        }
        if a.repack_manifest:
            with open(a.repack_manifest) as f:
                rm = json.load(f)
            rm["phh_su"] = record
            rm["image_bytes"] = os.path.getsize(a.image)
            with open(a.repack_manifest, "w") as f:
                json.dump(rm, f, indent=2)
        if a.report:
            with open(a.report, "w") as f:
                json.dump({"record": record, "policy": report}, f, indent=2)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def cmd_verify(a):
    require_tools("debugfs")
    man = load_manifest(a.manifest)
    work = tempfile.mkdtemp(prefix="phh-su-", dir=a.work)
    try:
        problems = verify_image(Image(a.image, work), man)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if problems:
        fail("phh-su is not installed as pinned:\n  " + "\n  ".join(problems))
    log("phh-su files, modes, owners and labels match the pins")


def decompress_to(src, dest):
    if src.endswith(".xz"):
        with lzma.open(src) as s, open(dest, "wb") as d:
            shutil.copyfileobj(s, d, 1 << 22)
    else:
        shutil.copyfile(src, dest)


def extract_from_image(phh_img, out, man, work):
    """Dump the payload and the policy fragment from phh's raw image into out; check the pins."""
    img = Image(phh_img, work)
    for e in man["dirs"] + man["files"]:
        st, lab = img.stat(e["path"]), img.label(e["path"])
        if st is None:
            fail(f"{e['path']} missing from the phh image")
        if (st["mode"], st["uid"], st["gid"], lab) != (e["mode"], e["uid"], e["gid"], e["selinux"]):
            fail(f"{e['path']}: phh image has {st['mode']} {st['uid']}:{st['gid']} {lab}, manifest pins "
                 f"{e['mode']} {e['uid']}:{e['gid']} {e['selinux']}")
    for e in man["files"]:
        data = img.read(e["path"])
        if sha256_bytes(data) != e["sha256"]:
            fail(f"{e['path']} in the phh image has SHA-256 {sha256_bytes(data)}, pinned {e['sha256']}")
        dest = os.path.join(out, e["payload"])
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as f:
            f.write(data)
    sx = img.read(f"{SYSEXT_SELINUX}/system_ext_sepolicy.cil")
    if sha256_bytes(sx) != man["policy"]["source_cil_sha256"]:
        fail("phh's system_ext_sepolicy.cil differs from the pinned one")
    frag = extract_fragment(sx.decode())
    fc = parse_file_contexts((img.read(f"{PLAT_SELINUX}/plat_file_contexts") or b"").decode() + "\n" +
                             (img.read(f"{SYSEXT_SELINUX}/system_ext_file_contexts") or b"").decode())
    lines = []
    for e in man["dirs"] + man["files"]:
        ctx, line = fc_lookup(fc, e["path"], "dir" if e in man["dirs"] else "file")
        if ctx != e["selinux"]:
            fail(f"phh's file_contexts give {e['path']} {ctx}, its xattr is {e['selinux']}")
        if line not in lines:
            lines.append(line)
    os.makedirs(os.path.join(out, "policy"), exist_ok=True)
    with open(os.path.join(out, "policy", "phhsu.cil"), "w") as f:
        f.write(";; phh-su SELinux statements of phhusson/treble_experimentations v416\n"
                ";; (system-squeak-arm64-ab-vanilla.img, /system/system_ext/etc/selinux/system_ext_sepolicy.cil),\n"
                ";; extracted by scripts/gsi/add-phh-su.py extract. typeattributeset lists are reduced to the\n"
                ";; phhsu_* members.\n" + "\n".join(frag) + "\n")
    with open(os.path.join(out, "policy", "file_contexts"), "w") as f:
        f.write("# file_contexts lines of phh v416 that label the phh-su files (plat_file_contexts and\n"
                "# system_ext_file_contexts); extracted by scripts/gsi/add-phh-su.py extract.\n" + "\n".join(lines) + "\n")
    for key in ("fragment", "file_contexts"):
        got = sha256_file(os.path.join(out, man["policy"][key]))
        if got != man["policy"][key + "_sha256"]:
            fail(f"extracted {man['policy'][key]} has SHA-256 {got}, pinned {man['policy'][key + '_sha256']}")
    log(f"extracted {len(man['files'])} files and {len(frag)} policy statements into {out}; all match the pins")


def cmd_extract(a):
    require_tools("debugfs")
    man = load_manifest(a.manifest)
    work = tempfile.mkdtemp(prefix="phh-su-", dir=a.work)
    try:
        src = a.phh_image
        if src.endswith(".xz"):
            if sha256_file(src) != man["source"]["xz_sha256"]:
                fail(f"{src} is not the pinned phh image (SHA-256 {man['source']['xz_sha256']})")
            raw = os.path.join(work, "phh-system.img")
            decompress_to(src, raw)
        else:
            raw = src
        if sha256_file(raw) != man["source"]["img_sha256"]:
            fail(f"raw phh image SHA-256 differs from the pinned {man['source']['img_sha256']}")
        extract_from_image(raw, a.out, man, work)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def cmd_fetch(a):
    require_tools("debugfs")
    man = load_manifest(a.manifest)
    work = tempfile.mkdtemp(prefix="phh-su-", dir=a.work)
    try:
        xz = os.path.join(work, man["source"]["asset"])
        log(f"downloading {man['source']['url']}")
        with urllib.request.urlopen(man["source"]["url"]) as r, open(xz, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 22)
        got = sha256_file(xz)
        if got != man["source"]["xz_sha256"]:
            fail(f"downloaded image SHA-256 {got} != pinned {man['source']['xz_sha256']}")
        raw = os.path.join(work, "phh-system.img")
        decompress_to(xz, raw)
        os.remove(xz)
        if sha256_file(raw) != man["source"]["img_sha256"]:
            fail("decompressed phh image differs from the pinned SHA-256")
        extract_from_image(raw, a.out, man, work)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", default=MANIFEST, help="pins (default scripts/gsi/phh-su/manifest.json)")
    ap.add_argument("--work", help="directory for temporary files (default: system temp)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("apply", help="add phh-su to a raw system image (edited in place)")
    p.add_argument("--image", required=True)
    p.add_argument("--payload", help="payload dir (default scripts/gsi/phh-su; or the output of fetch/extract)")
    p.add_argument("--repack-manifest", help="repack-manifest.json to record phh_su in")
    p.add_argument("--report", help="write a JSON report of what was added")
    p = sub.add_parser("verify", help="check an image carries the pinned phh-su")
    p.add_argument("--image", required=True)
    p = sub.add_parser("extract", help="extract the payload from a local copy of the pinned phh image")
    p.add_argument("--phh-image", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("fetch", help="download the pinned phh image and extract the payload")
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    {"apply": cmd_apply, "verify": cmd_verify, "extract": cmd_extract, "fetch": cmd_fetch}[a.cmd](a)


if __name__ == "__main__":
    main()
