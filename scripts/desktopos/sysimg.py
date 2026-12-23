#!/usr/bin/env python3
"""Edit and verify an Android ext4 system image without mounting it (Experience Desktop OS).

Everything goes through debugfs, so it runs unprivileged (CI and tests) and never touches the host:

  sysimg.py edit   --image system.img --plan plan.json
  sysimg.py verify --image system.img --plan plan.json --report report.json

plan.json (written by remaster.sh through `sysimg.py plan`):
  {"epoch": 1700000000, "label": "u:object_r:system_file:s0",
   "remove": ["/system/app/Foo", ...],                      # files or whole trees, must exist
   "dirs":   ["/system/priv-app/ExperienceDesktop", ...],   # created 0755 root:root, labelled
   "files":  [{"src": "/host/path.apk", "dst": "/system/priv-app/X/X.apk"}, ...],  # 0644 root:root
   "replace": [{"src": "/host/bootanimation.zip", "dst": "/system/media/bootanimation.zip"}],
               # an existing file's content is replaced; its mode, owner and label are kept
   "prop_append": {"file": "/system/build.prop", "lines": ["ro.experience.desktop.version=1.0.1"]},
               # new ro.experience.* properties only
   "prop_set": {"files": ["/system/build.prop", "/system/vendor/build.prop", ...],
                "set": {"ro.adb.secure": "1"}},
               # every line of these files that defines the key gets the new value (a key no file
               # defines is appended to /system/build.prop); only the keys in PROP_OVERRIDES may be set
   "keep": ["/system/system_ext/priv-app/Launcher3QuickStep"]}   # must still exist afterwards

The image itself is untrusted input: names read back from it are only used when they are plain
(no whitespace, quotes or control characters), anything else stops the run.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

SAFE = re.compile(r"^[A-Za-z0-9._+@,=:~-]+$")
# The only base property Experience Desktop OS changes: adb needs authorization (ro.adb.secure=1). The base
# ships ro.adb.secure=0, and on this debuggable build init always turns adb on (persist.sys.usb.config gets
# "adb" whatever the prop files say), so without a USB gadget adbd listens on TCP port 5555 and, with
# ro.adb.secure=0, gives anyone on the network a shell without asking. With ro.adb.secure=1 a computer
# gets nothing until the user approves its key on screen. ro.build.*, fingerprints, the security patch
# and every other property stay as the base has them.
PROP_OVERRIDES = {"ro.adb.secure": "1"}
ERR = re.compile(r"(not found|File exists|Could not|could not|[Ee]rror|Usage:|Invalid|invalid|"
                 r"No such|Operation not permitted|is not a directory|Ext2 directory|short read)")


def die(msg):
    print(f"sysimg: ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def check_path(p):
    if not p.startswith("/") or p != os.path.normpath(p):
        die(f"not a normalised absolute image path: {p!r}")
    for part in p.strip("/").split("/"):
        if not SAFE.match(part):
            die(f"unsafe path component {part!r} in {p!r}")
    return p


def debugfs(image, request, write=False, env=None):
    args = ["debugfs"] + (["-w"] if write else []) + ["-R", request, image]
    r = subprocess.run(args, capture_output=True, text=True, env=env)
    return r.stdout, r.stderr


def run_script(image, lines, epoch):
    """Run debugfs -w -f with the given commands; fail on any error message."""
    with tempfile.NamedTemporaryFile("w", suffix=".debugfs", delete=False) as f:
        f.write("\n".join(lines) + "\n")
        script = f.name
    env = dict(os.environ, E2FSPROGS_FAKE_TIME=str(epoch), TZ="UTC")
    try:
        r = subprocess.run(["debugfs", "-w", "-f", script, image], capture_output=True, text=True, env=env)
    finally:
        os.unlink(script)
    out = r.stdout + r.stderr
    bad = [ln for ln in out.splitlines() if ERR.search(ln) and not ln.startswith("debugfs")]
    if r.returncode != 0 or bad:
        die("debugfs reported errors:\n  " + "\n  ".join(bad or out.splitlines()[-20:]))
    return out


def stat(image, path):
    """Return dict(type, mode, uid, gid, size) or None if the path does not exist."""
    out, err = debugfs(image, f"stat {path}")
    if "File not found" in err or "File not found" in out or not out.strip():
        return None
    m = re.search(r"Type:\s+(\S+)\s+Mode:\s+(\d+)", out)
    u = re.search(r"User:\s+(\d+)\s+Group:\s+(\d+)", out)
    s = re.search(r"Size:\s+(\d+)", out)
    if not (m and u and s):
        die(f"cannot parse debugfs stat of {path}:\n{out}\n{err}")
    return {"type": m.group(1), "mode": int(m.group(2), 8), "uid": int(u.group(1)),
            "gid": int(u.group(2)), "size": int(s.group(1))}


def get_label(image, path):
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "v")
        debugfs(image, f"ea_get -f {out} {path} security.selinux")
        if not os.path.exists(out):
            return None
        return open(out, "rb").read().rstrip(b"\0").decode("ascii", "replace")


def dump(image, path, dest):
    debugfs(image, f"dump {path} {dest}")
    if not os.path.exists(dest):
        die(f"could not read {path} from the image")


def listdir(image, path):
    """[(name, mode)] of a directory (without . and ..)."""
    out, err = debugfs(image, f"ls -p {path}")
    entries = []
    for ln in out.splitlines():
        if not ln.startswith("/"):
            continue
        f = ln.split("/")
        # /inode/mode/uid/gid/name/size/
        if len(f) < 7:
            die(f"unexpected ls -p line {ln!r} in {path}")
        name, mode = f[5], int(f[2], 8)
        if name in (".", ".."):
            continue
        if not SAFE.match(name):
            die(f"refusing to handle unsafe name {name!r} in {path}")
        entries.append((name, mode))
    return entries


def tree(image, path):
    """Post-order list of (path, is_dir) below and including path."""
    st = stat(image, path)
    if st is None:
        die(f"path to remove does not exist in the base: {path}")
    if st["type"] != "directory":
        return [(path, False)]
    out = []
    for name, mode in listdir(image, path):
        child = f"{path}/{name}"
        if (mode & 0o170000) == 0o040000:
            out += tree(image, child)
        else:
            out.append((child, False))
    out.append((path, True))
    return out


def set_attrs(lines, path, mode, epoch, label_file, uid=0, gid=0):
    """mode must include the file type bits (0o040000 directory, 0o100000 regular file)."""
    if not mode & 0o170000:
        die(f"internal: mode {mode:o} for {path} lacks the file type")
    lines += [f"set_inode_field {path} mode 0{mode:o}",
              f"set_inode_field {path} uid {uid}",
              f"set_inode_field {path} gid {gid}"]
    for t in ("atime", "ctime", "mtime", "crtime"):
        lines.append(f"set_inode_field {path} {t} @{epoch}")
    lines.append(f"ea_set -f {label_file} {path} security.selinux")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load_plan(p):
    plan = json.load(open(p))
    for k in ("remove", "dirs", "keep"):
        plan[k] = [check_path(x) for x in plan.get(k, [])]
    for k in ("files", "replace"):
        plan[k] = plan.get(k, [])
        for e in plan[k]:
            check_path(e["dst"])
            if not os.path.isfile(e["src"]):
                die(f"missing source file {e['src']}")
    if plan.get("prop_append"):
        check_path(plan["prop_append"]["file"])
    ps = plan.get("prop_set")
    if ps:
        for f in ps["files"]:
            check_path(f)
        for k, v in ps["set"].items():
            if PROP_OVERRIDES.get(k) != v:
                die(f"refusing to set {k}={v} (allowed overrides: {PROP_OVERRIDES})")
    return plan


def prop_keys(text):
    return {ln.split("=", 1)[0].strip() for ln in text.splitlines() if "=" in ln and not ln.lstrip().startswith("#")}


def apply_prop_set(text, sets):
    """Return text with every definition of a key in sets given the new value, and the keys it defined."""
    found, out = set(), []
    for ln in text.splitlines(keepends=True):
        s = ln.lstrip()
        if "=" in s and not s.startswith("#"):
            k = s.split("=", 1)[0].strip()
            if k in sets:
                found.add(k)
                ln = f"{k}={sets[k]}" + ("\n" if ln.endswith("\n") else "")
        out.append(ln)
    return "".join(out), found


def cmd_edit(a):
    plan = load_plan(a.plan)
    img, epoch = a.image, int(plan["epoch"])
    work = tempfile.mkdtemp(prefix="sysimg-")
    label_file = os.path.join(work, "label")
    with open(label_file, "wb") as f:
        f.write(plan["label"].encode() + b"\0")   # same NUL-terminated form the base uses

    # 1. removals (post-order: files, then their now empty directories)
    lines = []
    for root in plan["remove"]:
        for p, is_dir in tree(img, root):
            lines.append(f"rmdir {p}" if is_dir else f"rm {p}")
    if lines:
        run_script(img, lines, epoch)
        print(f"sysimg: removed {len(plan['remove'])} base paths ({len(lines)} inodes)")

    # 2. new directories and files
    lines = []
    for d in plan["dirs"]:
        st = stat(img, d)
        if st is None:
            parent = os.path.dirname(d)
            if stat(img, parent) is None and parent not in plan["dirs"]:
                die(f"parent of {d} does not exist and is not in the plan")
            lines.append(f"mkdir {d}")
            set_attrs(lines, d, 0o040755, epoch, label_file)
        elif st["type"] != "directory":
            die(f"{d} exists in the base and is not a directory")
    if lines:
        run_script(img, lines, epoch)   # directories first, so files can be written into them
    lines = []
    for e in plan["files"]:
        dst = e["dst"]
        st = stat(img, dst)
        if st is not None:
            if st["type"] != "regular":
                die(f"{dst} exists in the base and is not a regular file")
            lines.append(f"rm {dst}")
        lines += [f"cd {os.path.dirname(dst)}", f"write {e['src']} {os.path.basename(dst)}", "cd /"]
        set_attrs(lines, dst, 0o100644, epoch, label_file)

    # 3. replaced files keep their base mode/owner/label
    for e in plan["replace"]:
        dst = e["dst"]
        st = stat(img, dst)
        if st is None or st["type"] != "regular":
            die(f"file to replace does not exist in the base: {dst}")
        lab = get_label(img, dst) or plan["label"]
        lf = os.path.join(work, f"label{len(lines)}")
        open(lf, "wb").write(lab.encode() + b"\0")
        lines += [f"rm {dst}", f"cd {os.path.dirname(dst)}", f"write {e['src']} {os.path.basename(dst)}", "cd /"]
        set_attrs(lines, dst, 0o100000 | (st["mode"] & 0o7777), epoch, lf, st["uid"], st["gid"])

    # 4. properties: the allowed overrides (PROP_OVERRIDES) in every prop file that defines them, and new
    #    ro.experience.* lines appended to /system/build.prop (no other line is changed)
    pa, ps = plan.get("prop_append"), plan.get("prop_set") or {"files": [], "set": {}}
    edits = {}   # image path -> (stat, original text, new text)

    def load(dst):
        if dst not in edits:
            st = stat(img, dst)
            if st is None or st["type"] != "regular":
                return None
            cur = os.path.join(work, f"prop{len(edits)}.orig")
            dump(img, dst, cur)
            text = open(cur, "rb").read().decode("utf-8")
            edits[dst] = [st, text, text]
        return edits[dst]
    defined = set()
    for dst in ps["files"]:
        e = load(dst)
        if e is None:
            continue
        e[2], found = apply_prop_set(e[2], ps["set"])
        defined |= found
    if pa or set(ps["set"]) - defined:
        dst = pa["file"] if pa else "/system/build.prop"
        e = load(dst)
        if e is None:
            die(f"{dst} does not exist")
        add = []
        for k in sorted(set(ps["set"]) - defined):
            add.append(f"{k}={ps['set'][k]}")
        if pa:
            keys = prop_keys(e[1])
            for ln in pa["lines"]:
                k = ln.split("=", 1)[0]
                if not k.startswith("ro.experience.") or k in keys:
                    die(f"refusing to set {k} (only new ro.experience.* properties may be added)")
            add += pa["lines"]
        e[2] = e[2] + ("" if e[2].endswith("\n") else "\n") + "\n# Experience Desktop OS\n" + "\n".join(add) + "\n"
    for n, (dst, (st, old, new)) in enumerate(sorted(edits.items())):
        if new == old:
            continue
        newf = os.path.join(work, f"prop{n}.new")
        open(newf, "w").write(new)
        lab = get_label(img, dst) or plan["label"]
        lf = os.path.join(work, f"label.prop{n}")
        open(lf, "wb").write(lab.encode() + b"\0")
        lines += [f"rm {dst}", f"cd {os.path.dirname(dst)}", f"write {newf} {os.path.basename(dst)}", "cd /"]
        set_attrs(lines, dst, 0o100000 | (st["mode"] & 0o7777), epoch, lf, st["uid"], st["gid"])
    if lines:
        run_script(img, lines, epoch)
    shutil.rmtree(work, ignore_errors=True)
    print(f"sysimg: created {len(plan['dirs'])} directories, wrote {len(plan['files'])} files, "
          f"replaced {len(plan['replace'])}, appended {len(pa['lines']) if pa else 0} properties, "
          f"changed {sum(1 for e in edits.values() if e[1] != e[2])} prop files")


def cmd_verify(a):
    plan = load_plan(a.plan)
    img, want_label = a.image, plan["label"]
    problems, report = [], {"removed": [], "dirs": [], "files": [], "replaced": [], "props": [], "kept": []}
    for p in plan["remove"]:
        gone = stat(img, p) is None
        report["removed"].append({"path": p, "absent": gone})
        if not gone:
            problems.append(f"still present: {p}")
    for d in plan["dirs"]:
        st, lab = stat(img, d), get_label(img, d)
        report["dirs"].append({"path": d, "stat": st, "label": lab})
        if not st or st["type"] != "directory" or st["mode"] & 0o7777 != 0o755 or st["uid"] or st["gid"]:
            problems.append(f"bad directory {d}: {st}")
        if lab != want_label:
            problems.append(f"bad label on {d}: {lab}")
    with tempfile.TemporaryDirectory() as t:
        for kind, entries in (("files", plan["files"]), ("replaced", plan["replace"])):
            for e in entries:
                dst = e["dst"]
                st, lab = stat(img, dst), get_label(img, dst)
                out = os.path.join(t, "f")
                if os.path.exists(out):
                    os.unlink(out)
                if st:
                    dump(img, dst, out)
                same = st is not None and sha256(out) == sha256(e["src"])
                report[kind].append({"path": dst, "stat": st, "label": lab, "sha256": sha256(e["src"]),
                                     "content_matches": same})
                if not same:
                    problems.append(f"content of {dst} does not match {e['src']}")
                if kind == "files" and (not st or st["mode"] & 0o7777 != 0o644 or st["uid"] or st["gid"]):
                    problems.append(f"bad file {dst}: {st}")
                if kind == "files" and lab != want_label:
                    problems.append(f"bad label on {dst}: {lab}")
                if kind == "replaced" and not lab:
                    problems.append(f"replaced file {dst} lost its label")
        pa = plan.get("prop_append")
        if pa:
            out = os.path.join(t, "prop")
            dump(img, pa["file"], out)
            text = open(out).read().splitlines()
            for ln in pa["lines"]:
                ok = ln in text
                report["props"].append({"line": ln, "present": ok})
                if not ok:
                    problems.append(f"{pa['file']} lacks {ln}")
            report["prop_file_stat"] = stat(img, pa["file"])
            report["prop_file_label"] = get_label(img, pa["file"])
        ps = plan.get("prop_set")
        if ps:
            seen = {k: 0 for k in ps["set"]}
            report["prop_overrides"] = []
            for f in ps["files"]:
                st = stat(img, f)
                if st is None:
                    continue
                out = os.path.join(t, "pf")
                if os.path.exists(out):
                    os.unlink(out)
                dump(img, f, out)
                for ln in open(out, encoding="utf-8").read().splitlines():
                    s = ln.strip()
                    if "=" in s and not s.startswith("#"):
                        k, v = s.split("=", 1)
                        k = k.strip()
                        if k in ps["set"]:
                            seen[k] += 1
                            ok = v.strip() == ps["set"][k]
                            report["prop_overrides"].append({"file": f, "line": s, "ok": ok,
                                                             "label": get_label(img, f), "stat": st})
                            if not ok:
                                problems.append(f"{f} still has {s}")
            for k, n in seen.items():
                if not n:
                    problems.append(f"no prop file sets {k}")
    for p in plan["keep"]:
        ok = stat(img, p) is not None
        report["kept"].append({"path": p, "present": ok})
        if not ok:
            problems.append(f"kept path missing: {p}")
    report["problems"] = problems
    if a.report:
        json.dump(report, open(a.report, "w"), indent=2, sort_keys=True)
    if problems:
        die("verification failed:\n  " + "\n  ".join(problems))
    print(f"sysimg: verified {len(plan['remove'])} removals, {len(plan['dirs'])} directories, "
          f"{len(plan['files'])} files, {len(plan['replace'])} replacements, props, {len(plan['keep'])} kept paths")


def read_list(path, ncols=None):
    rows = []
    for ln in open(path):
        ln = ln.split("#", 1)[0].strip()
        if ln:
            cols = ln.split()
            if ncols and len(cols) != ncols:
                die(f"{path}: expected {ncols} columns: {ln!r}")
            rows.append(cols)
    return rows


def cmd_plan(a):
    """Build plan.json from desktop-os/ (apps.txt, remove.txt, overlay/) and the inputs."""
    plan = {"epoch": int(a.epoch), "label": a.label, "remove": [], "dirs": [], "files": [], "replace": [],
            "keep": a.keep or []}
    plan["remove"] = [r[0] for r in read_list(os.path.join(a.config, "remove.txt"), 1)]
    dirs = []

    def add_dir(d):
        # every missing ancestor below an existing base directory is created; remaster checks parents exist
        if d not in dirs:
            dirs.append(d)

    for module, part, name in read_list(os.path.join(a.config, "apps.txt"), 3):
        if part not in ("system/app", "system/priv-app", "system/product/app", "system/product/priv-app",
                        "system/system_ext/app", "system/system_ext/priv-app"):
            die(f"apps.txt: unsupported partition dir {part}")
        if not SAFE.match(name):
            die(f"apps.txt: bad name {name}")
        apk = os.path.join(a.apks, f"{name}.apk")
        if not os.path.isfile(apk):
            die(f"missing APK for {module}: {apk}")
        with open(apk, "rb") as f:
            if f.read(4) != b"PK\x03\x04":
                die(f"not an APK (zip): {apk}")
        d = f"/{part}/{name}"
        add_dir(d)
        plan["files"].append({"src": os.path.abspath(apk), "dst": f"{d}/{name}.apk", "module": module})
    ov = os.path.join(a.config, "overlay")
    if os.path.isdir(ov):
        for root, ds, fs in os.walk(ov):
            ds.sort()
            rel = os.path.relpath(root, ov)
            if rel != ".":
                add_dir("/" + rel.replace(os.sep, "/"))
            for f in sorted(fs):
                if f in (".gitkeep", "README.md"):
                    continue
                src = os.path.join(root, f)
                if os.path.islink(src):
                    die(f"overlay symlinks are not supported: {src}")
                dst = "/" + os.path.relpath(src, ov).replace(os.sep, "/")
                plan["files"].append({"src": os.path.abspath(src), "dst": dst, "module": "overlay"})
    plan["dirs"] = dirs
    for b in a.bootanimation_dst or []:
        plan["replace"].append({"src": os.path.abspath(a.bootanimation), "dst": b})
    if a.prop:
        plan["prop_append"] = {"file": "/system/build.prop", "lines": a.prop}
    for r in a.replace or []:
        src, _, dst = r.partition("=")
        plan["replace"].append({"src": os.path.abspath(src), "dst": check_path(dst)})
    if a.prop_override:
        sets = {}
        for kv in a.prop_override:
            k, _, v = kv.partition("=")
            if PROP_OVERRIDES.get(k) != v:
                die(f"refusing --prop-override {kv} (allowed: {PROP_OVERRIDES})")
            sets[k] = v
        files = [check_path(f) for f in (a.prop_file or ["/system/build.prop"])]
        if "/system/build.prop" not in files:
            files.insert(0, "/system/build.prop")
        plan["prop_set"] = {"files": files, "set": sets}
    json.dump(plan, open(a.out, "w"), indent=2)
    print(f"sysimg: plan with {len(plan['remove'])} removals, {len(plan['files'])} files -> {a.out}")


def cmd_existing_dirs(a):
    """Drop plan dirs that already exist in the image (their attributes are left as the base has them)."""
    plan = json.load(open(a.plan))
    keep = []
    for d in plan["dirs"]:
        st = stat(a.image, d)
        if st is None:
            keep.append(d)
        elif st["type"] != "directory":
            die(f"{d} exists in the base and is not a directory")
    plan["dirs"] = keep
    json.dump(plan, open(a.plan, "w"), indent=2)


def cmd_find(a):
    """Print image paths of files called NAME below the given directories."""
    found = []
    for d in a.dirs:
        if stat(a.image, d) is None:
            continue
        for name, mode in listdir(a.image, d):
            if name == a.name and (mode & 0o170000) == 0o100000:
                found.append(f"{d}/{name}")
    print("\n".join(found))


def cmd_ls(a):
    """Print the names of the regular files in an image directory."""
    print("\n".join(n for n, mode in listdir(a.image, check_path(a.path)) if (mode & 0o170000) == 0o100000))


def cmd_get(a):
    dump(a.image, check_path(a.path), a.dest)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("plan")
    p.add_argument("--config", required=True)
    p.add_argument("--apks", required=True)
    p.add_argument("--epoch", required=True)
    p.add_argument("--label", default="u:object_r:system_file:s0")
    p.add_argument("--bootanimation")
    p.add_argument("--bootanimation-dst", action="append")
    p.add_argument("--prop", action="append")
    p.add_argument("--prop-file", action="append", help="prop file the --prop-override keys are set in")
    p.add_argument("--prop-override", action="append", help="KEY=VALUE, one of PROP_OVERRIDES")
    p.add_argument("--replace", action="append", help="SRC=IMAGE_PATH: replace an existing file's content")
    p.add_argument("--keep", action="append")
    p.add_argument("--out", required=True)
    for name in ("edit", "verify", "prune-dirs"):
        p = sp.add_parser(name)
        p.add_argument("--image", required=True)
        p.add_argument("--plan", required=True)
        p.add_argument("--report")
    p = sp.add_parser("find")
    p.add_argument("--image", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("dirs", nargs="+")
    p = sp.add_parser("ls")
    p.add_argument("--image", required=True)
    p.add_argument("path")
    p = sp.add_parser("get")
    p.add_argument("--image", required=True)
    p.add_argument("path")
    p.add_argument("dest")
    a = ap.parse_args()
    {"plan": cmd_plan, "edit": cmd_edit, "verify": cmd_verify, "prune-dirs": cmd_existing_dirs,
     "find": cmd_find, "get": cmd_get, "ls": cmd_ls}[a.cmd](a)


if __name__ == "__main__":
    main()
