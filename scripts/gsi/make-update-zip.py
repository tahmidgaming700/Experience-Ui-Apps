#!/usr/bin/env python3
"""Build a small TWRP-flashable update zip that turns one exact Experience UI build into
the next, by replacing only the files that changed in the system image.

Why file-based (and not a block incremental): both Experience targets keep /system as
plain ext4 without the read-only "shared_blocks" feature (repack-gsi.py removes it from
the GSI; the chagalllte LineageOS image never had it), so TWRP can mount it read-write.
A block incremental would require every source block of the partition to be bit-identical
to the build it was made from, which a single read-write mount by TWRP (or an addon.d
script) already breaks; a file-based package only requires the files it touches to be the
exact 1.0.x originals, and it checks that.

Inputs are the old and the new system image, each one of:
  * a raw ext4 image, an Android sparse image, or an .img.xz (GSI release asset);
  * a full block-based recovery zip (system.transfer.list + system.new.dat.br, e.g. the
    chagalllte release zip): it is expanded exactly as recovery would write it.
Both must use the system-as-root layout (/system/build.prop inside the image).

The package:
  * refuses to run unless /system/build.prop says ro.experience.build.number=<old build>
    (or the new one: then there is nothing to do), on the allowed device(s);
  * before changing anything, checks the SHA-256 of every file it replaces or deletes
    (old version, or already the new one when an interrupted install is re-run), every
    payload file inside the zip, that each SELinux label can be applied and that there is
    enough free space;
  * writes each file under a temporary name, verifies it, sets owner, group, mode and
    SELinux label from the new image, then renames it into place; /system/build.prop is
    written last, so the build number only changes once everything else is in place;
  * verifies the result again and unmounts.
The zip is signed with the AOSP whole-file signature (sign-ota-wholefile.py), as the
chagalllte full zip is, and must stay below --max-bytes (default 100 MB).

  make-update-zip.py --old OLD --new NEW --target gsi|chagalllte --out update.zip \\
      --key testkey.pk8 --cert testkey.x509.pem \\
      [--from-build EXP1.0.1.….userdebug] [--to-build EXP1.0.2.….userdebug] [--work DIR]
"""
import argparse
import hashlib
import importlib.util
import io
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
BLOCK = 4096
MAX_BYTES = 100 * 1000 * 1000
BUILD_NUMBER = re.compile(r"^EXP\d+\.\d+\.\d+\.\d{12}\.(user|userdebug|eng)$")
SAFE_PATH = re.compile(r"^/[A-Za-z0-9._+,@=~%:#/-]*$")   # nothing the shell or '|' could misread
SKIP = {"/lost+found"}

# Where each target's system partition lives, as TWRP sees it ($SLOT = ro.boot.slot_suffix).
TARGETS = {
    "chagalllte": {
        "title": "Galaxy Tab S 10.5 (chagalllte)",
        "devices": "chagalllte",
        "candidates": "/dev/block/platform/dw_mmc.0/by-name/SYSTEM",
        "full": "ExperienceUI-<version>-chagalllte.zip",
    },
    "gsi": {
        "title": "Android 11 GSI",
        "devices": "",
        "candidates": ("/dev/block/mapper/system$SLOT /dev/block/mapper/system "
                       "/dev/block/bootdevice/by-name/system$SLOT /dev/block/by-name/system$SLOT "
                       "/dev/block/bootdevice/by-name/system /dev/block/by-name/system"),
        "full": "ExperienceUI-<version>-arm64_bgS.img.xz",
    },
}


def log(m):
    print(f"[update-zip] {m}", flush=True)


def die(m):
    raise SystemExit(f"make-update-zip: {m}")


# ---------------------------------------------------------------- image preparation --

def decode_block_ota(zpath, out):
    """Expand system.new.dat.br of a full block OTA into a raw image (as recovery writes it)."""
    import brotli
    with zipfile.ZipFile(zpath) as z:
        names = set(z.namelist())
        if not {"system.transfer.list", "system.new.dat.br"} <= names:
            die(f"{zpath} is not a block-based OTA zip (no system.transfer.list/system.new.dat.br)")
        tl = z.read("system.transfer.list").decode().splitlines()
        version = int(tl[0])
        cmds = tl[4:] if version >= 2 else tl[2:]
        writes, maxblk = [], 0
        for line in cmds:
            if not line.strip():
                continue
            op, rest = line.split(" ", 1)
            nums = [int(x) for x in rest.split(",")]
            if nums[0] != len(nums) - 1 or nums[0] % 2:
                die(f"bad range in transfer list: {line[:60]}")
            ranges = list(zip(nums[1::2], nums[2::2]))
            maxblk = max([maxblk] + [e for _, e in ranges])
            if op == "new":
                writes.append(ranges)
            elif op not in ("erase", "zero"):
                die(f"{zpath}: transfer list command {op!r}: not a full OTA")
        dec = brotli.Decompressor()
        buf = bytearray()
        with z.open("system.new.dat.br") as src, open(out, "wb") as f:
            def take(n):
                while len(buf) < n:
                    chunk = src.read(1 << 20)
                    if not chunk:
                        die("system.new.dat.br ended early")
                    buf.extend(dec.process(chunk))
                data = bytes(buf[:n])
                del buf[:n]
                return data
            for ranges in writes:
                for s, e in ranges:
                    f.seek(s * BLOCK)
                    for blk in range(s, e, 256):
                        f.write(take(min(256, e - blk) * BLOCK))
            f.truncate(maxblk * BLOCK)
    grow_to_fs_size(out)


def grow_to_fs_size(img):
    """Extend a raw image (sparsely) to the size its ext4 superblock declares."""
    r = subprocess.run(["dumpe2fs", "-h", img], capture_output=True, text=True)
    m_count = re.search(r"Block count:\s+(\d+)", r.stdout)
    m_size = re.search(r"Block size:\s+(\d+)", r.stdout)
    if not (m_count and m_size):
        die(f"{img}: not an ext4 image:\n{r.stderr[-500:]}")
    want = int(m_count.group(1)) * int(m_size.group(1))
    if os.path.getsize(img) < want:
        with open(img, "r+b") as f:
            f.truncate(want)


def prepare(src, dest):
    """Raw ext4 image of src at dest (src may be raw, sparse, .xz or a block OTA zip)."""
    if zipfile.is_zipfile(src):
        log(f"expanding block OTA {os.path.basename(src)}")
        decode_block_ota(src, dest)
        return dest
    spec = importlib.util.spec_from_file_location("repack_gsi", os.path.join(HERE, "repack-gsi.py"))
    rg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rg)
    rg.prepare_raw(src, dest)
    grow_to_fs_size(dest)
    return dest


def other_zip_entries(old, new):
    """Entries of two full OTA zips outside the system image that differ (boot.img, ...)."""
    diff = []
    with zipfile.ZipFile(old) as a, zipfile.ZipFile(new) as b:
        na = {n for n in a.namelist() if not n.startswith(("system.", "META-INF/"))}
        nb = {n for n in b.namelist() if not n.startswith(("system.", "META-INF/"))}
        for n in sorted(na | nb):
            if n not in na or n not in nb:
                diff.append(n)
            elif hashlib.sha256(a.read(n)).digest() != hashlib.sha256(b.read(n)).digest():
                diff.append(n)
    return diff


# ------------------------------------------------------------------- ext4 reading --

class Entry:
    __slots__ = ("path", "kind", "inode", "perm", "uid", "gid", "size", "xattrs", "sha", "target")

    def __init__(self, path, kind, inode, perm, uid, gid, size):
        self.path, self.kind, self.inode, self.perm = path, kind, inode, perm
        self.uid, self.gid, self.size = uid, gid, size
        self.xattrs, self.sha, self.target = {}, None, None

    @property
    def label(self):
        return self.xattrs.get("security.selinux")


class Image:
    """Read-only view of an ext4 image through debugfs (no mount, no root needed)."""

    def __init__(self, path):
        self.path = path
        self.entries = {}

    def _run(self, cmds):
        with tempfile.NamedTemporaryFile("w", suffix=".cmd", delete=False) as f:
            f.write("\n".join(cmds) + "\n")
            script = f.name
        try:
            return subprocess.Popen(["debugfs", "-f", script, self.path], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE), script
        except OSError as e:
            os.unlink(script)
            die(f"debugfs: {e}")

    def _text(self, cmds):
        p, script = self._run(cmds)
        out, err = p.communicate()
        os.unlink(script)
        problems = [l for l in err.decode(errors="replace").splitlines() if l and not l.startswith("debugfs ")]
        if p.returncode != 0 or problems:
            die(f"debugfs failed on {self.path}:\n" + "\n".join(problems[:20]))
        sections, cur = {}, None
        for line in out.decode(errors="surrogateescape").split("\n"):
            if line.startswith("debugfs: "):
                cur = line[len("debugfs: "):]
                sections[cur] = []
            elif cur is not None:
                sections[cur].append(line)
        return sections

    def scan(self):
        level = ["/"]
        while level:
            nxt = []
            secs = self._text([f'ls -p "{d}"' for d in level])
            for d in level:
                lines = secs.get(f'ls -p "{d}"')
                if lines is None:
                    die(f"no listing for {d}")
                for line in lines:
                    if not line.startswith("/"):
                        continue
                    parts = line.split("/")
                    # /inode/mode/uid/gid/name/size/
                    if len(parts) != 8:
                        die(f"unexpected debugfs listing line in {d}: {line!r}")
                    _, inode, mode, uid, gid, name, size, _ = parts
                    if name in (".", ".."):
                        continue
                    path = (d.rstrip("/") + "/" + name)
                    if path in SKIP:
                        continue
                    m = int(mode, 8)
                    kind = {0o040000: "dir", 0o100000: "file", 0o120000: "link"}.get(m & 0o170000)
                    if kind is None:
                        die(f"{path}: unsupported inode type {mode}")
                    e = Entry(path, kind, int(inode), m & 0o7777, int(uid), int(gid), int(size or 0))
                    self.entries[path] = e
                    if kind == "dir":
                        nxt.append(path)
            level = nxt
        self._xattrs()
        self._links()
        self._hash()
        return self

    def _xattrs(self):
        paths = sorted(self.entries)
        for i in range(0, len(paths), 2000):
            chunk = paths[i:i + 2000]
            secs = self._text([f'ea_list "{p}"' for p in chunk])
            for p in chunk:
                attrs = {}
                for line in secs.get(f'ea_list "{p}"', []):
                    m = re.match(r'^\s+(\S+) \((\d+)\) = (.*)$', line) or re.match(r'^\s+(\S+) = (.*) \((\d+)\)$', line)
                    if not m:
                        continue
                    name = m.group(1)
                    raw = m.group(3) if m.re.pattern.startswith("^\\s+(\\S+) \\(") else m.group(2)
                    if name == "security.selinux":
                        lm = re.fullmatch(r'"(.*?)(?:\\000)?"', raw)
                        if not lm:
                            die(f"{p}: cannot read SELinux label {raw!r}")
                        raw = lm.group(1)
                    attrs[name] = raw
                self.entries[p].xattrs = attrs

    def _links(self):
        links = [e for e in self.entries.values() if e.kind == "link"]
        if not links:
            return
        secs = self._text([f'stat "{e.path}"' for e in links])
        slow = []
        for e in links:
            text = "\n".join(secs.get(f'stat "{e.path}"', []))
            m = re.search(r'^Fast link dest: "(.*)"$', text, re.M)
            if m:
                e.target = m.group(1)
            else:
                slow.append(e)
        if slow:
            for e, data in self._cat(slow, keep=True):
                e.target = data.decode(errors="surrogateescape")

    def _cat(self, entries, keep=False):
        """Stream file contents (exact sizes) from one debugfs process; yields (entry, sha|bytes)."""
        p, script = self._run([f'cat "{e.path}"' for e in entries])
        out = p.stdout
        try:
            for e in entries:
                hdr = out.readline()
                if hdr != f'debugfs: cat "{e.path}"\n'.encode(errors="surrogateescape"):
                    die(f"debugfs output out of step at {e.path}: {hdr[:80]!r}")
                h, left, keepbuf = hashlib.sha256(), e.size, bytearray()
                while left:
                    chunk = out.read(min(left, 1 << 20))
                    if not chunk:
                        die(f"short read of {e.path}")
                    h.update(chunk)
                    if keep:
                        keepbuf.extend(chunk)
                    left -= len(chunk)
                yield e, (bytes(keepbuf) if keep else h.hexdigest())
            if out.read(1):
                die("unexpected trailing debugfs output")
        finally:
            out.close()
            err = p.stderr.read().decode(errors="replace")
            p.wait()
            os.unlink(script)
        problems = [l for l in err.splitlines() if l and not l.startswith("debugfs ")]
        if p.returncode != 0 or problems:
            die(f"debugfs cat failed on {self.path}:\n" + "\n".join(problems[:20]))

    def _hash(self):
        files = sorted((e for e in self.entries.values() if e.kind == "file"), key=lambda e: e.path)
        for i in range(0, len(files), 4000):
            for e, sha in self._cat(files[i:i + 4000]):
                e.sha = sha

    def dump(self, path, dest):
        r = subprocess.run(["debugfs", "-R", f'dump "{path}" "{dest}"', self.path], capture_output=True, text=True)
        if r.returncode != 0 or not os.path.isfile(dest):
            die(f"cannot dump {path}: {r.stderr[-300:]}")

    def prop(self, name, path="/system/build.prop"):
        e = self.entries.get(path)
        if e is None or e.kind != "file":
            die(f"{self.path}: no {path} (not a system-as-root Experience image?)")
        with tempfile.TemporaryDirectory() as d:
            self.dump(path, os.path.join(d, "p"))
            text = open(os.path.join(d, "p"), encoding="utf-8", errors="replace").read()
        vals = re.findall(rf"^{re.escape(name)}=(.*)$", text, re.M)
        return vals[-1].strip() if vals else ""


# ------------------------------------------------------------------------- diffing --

def plan(old, new):
    """Operations turning old into new, in apply order, plus summary numbers."""
    o, n = old.entries, new.entries
    for p in list(o) + list(n):
        if not SAFE_PATH.match(p):
            die(f"path with characters the installer cannot handle: {p!r}")
    ops = {"DF": [], "DL": [], "DD": [], "MD": [], "WF": [], "WL": [], "AT": []}
    inode_paths = {}
    for e in n.values():
        if e.kind == "file":
            inode_paths.setdefault(e.inode, []).append(e.path)

    def meta(e):
        lab = e.label
        if not lab:
            die(f"{e.path}: no SELinux label in the new image")
        extra = set(e.xattrs) - {"security.selinux"}
        if extra:
            die(f"{e.path}: extended attributes {sorted(extra)} cannot be reproduced by the installer")
        return [f"{e.perm:04o}", str(e.uid), str(e.gid), lab]

    def delete(e):
        if e.kind == "file":
            ops["DF"].append([e.path, e.sha])
        elif e.kind == "link":
            ops["DL"].append([e.path, e.target])
        else:
            ops["DD"].append([e.path])

    def add(e, old_e=None):
        if e.kind == "file" and len(inode_paths[e.inode]) > 1:
            die(f"{e.path}: hard-linked file ({inode_paths[e.inode]}) cannot be reproduced by the installer")
        if e.kind == "dir":
            ops["MD"].append([e.path] + meta(e))
        elif e.kind == "file":
            ops["WF"].append([e.path] + meta(e) + [old_e.sha if old_e else "-", e.sha])
        else:
            if not SAFE_PATH.match("/" + e.target.lstrip("/")) or "|" in e.target:
                die(f"{e.path}: symlink target {e.target!r} cannot be handled")
            m = meta(e)
            ops["WL"].append([e.path, m[1], m[2], m[3], old_e.target if old_e else "-", e.target])

    for p in sorted(set(o) - set(n)):
        delete(o[p])
    for p in sorted(set(n) - set(o)):
        add(n[p])
    for p in sorted(set(o) & set(n)):
        a, b = o[p], n[p]
        if a.kind != b.kind:
            delete(a)
            add(b)
            continue
        same_meta = (a.perm, a.uid, a.gid, a.xattrs) == (b.perm, b.uid, b.gid, b.xattrs)
        if a.kind == "file" and a.sha != b.sha:
            add(b, a)
        elif a.kind == "link" and a.target != b.target:
            add(b, a)
        elif not same_meta:
            if a.kind == "link":
                add(b, a)   # rewrite the symlink with its new owner/label
            else:
                ops["AT"].append([p] + meta(b) + [b.sha if b.kind == "file" else "-"])
    # Children before parents when removing, parents before children when creating.
    ops["DD"].sort(key=lambda r: -r[0].count("/"))
    ops["MD"].sort(key=lambda r: r[0].count("/"))
    if not any(r[0] == "/system/build.prop" for r in ops["WF"]):
        die("/system/build.prop does not change between the images (same build?)")
    ops["WF"].sort(key=lambda r: (r[0] == "/system/build.prop", r[0]))   # build.prop last
    return ops


def required_kb(old, new, ops):
    """Free space the installer needs: running net growth in apply order + slack."""
    def blocks(size):
        return (size + BLOCK - 1) // BLOCK + 1
    cur = peak = 0
    for p, _ in ops["DF"]:
        cur -= blocks(old.entries[p].size)
    for row in ops["WF"]:
        p = row[0]
        nb = blocks(new.entries[p].size)
        peak = max(peak, cur + nb)
        cur += nb - (blocks(old.entries[p].size) if row[5] != "-" else 0)
    peak = max(peak, cur + len(ops["MD"]) + len(ops["WL"]))
    return max(0, peak) * BLOCK // 1024 + 8 * 1024


# ------------------------------------------------------------------------ packaging --

UPDATE_BINARY = r"""#!/sbin/sh
# Experience UI @FROM_VERSION@ -> @TO_VERSION@ small update (@TITLE@), TWRP only.
# Generated by scripts/gsi/make-update-zip.py. Args: $1 API version, $2 output fd, $3 zip.
OUTFD="$2"
ZIP="$3"
FROM_BUILD="@FROM_BUILD@"
TO_BUILD="@TO_BUILD@"
DEVICES="@DEVICES@"
CANDIDATES="@CANDIDATES@"
REQUIRED_KB=@REQUIRED_KB@
D=/tmp/experience-update
MNT=/tmp/experience-update-system
OPS="$D/ops.txt"
DELS="$D/deletes.txt"
MOUNTED=""

ui_print() { echo "ui_print $1" >> "/proc/self/fd/$OUTFD"; echo "ui_print" >> "/proc/self/fd/$OUTFD"; }
cleanup() {
  [ -n "$MOUNTED" ] && { sync; umount "$MNT" 2>/dev/null; }
  rm -rf "$D"
}
abort() {
  ui_print "ERROR: $1"
  ui_print "$2"
  cleanup
  exit 1
}
nochange() { abort "$1" "Nothing was changed. Install the full @TO_VERSION@ package instead."; }
partial() { abort "$1" "The update stopped part-way. Run this package again (it resumes), or install the full @TO_VERSION@ package."; }
sha() { set -- $(sha256sum "$1" 2>/dev/null); echo "$1"; }
set_ctx() { if [ -n "$EXPUPD_TEST_ROOT" ]; then return 0; fi; chcon "$@"; }

ui_print " "
ui_print "Experience UI @FROM_VERSION@ -> @TO_VERSION@ update (@TITLE@)"
ui_print "Only for build $FROM_BUILD"
ui_print " "

for t in sha256sum unzip chown chmod chcon mount umount df mv rm rmdir mkdir ln readlink touch grep sync; do
  command -v "$t" >/dev/null 2>&1 || nochange "this recovery has no '$t' (use TWRP)"
done
rm -rf "$D" && mkdir -p "$D" || nochange "cannot write to /tmp"
unzip -p "$ZIP" experience-update/ops.txt > "$OPS" && unzip -p "$ZIP" experience-update/deletes.txt > "$DELS" \
  || nochange "cannot read the package"
[ "$(sha "$OPS")" = "@OPS_SHA256@" ] && [ "$(sha "$DELS")" = "@DELS_SHA256@" ] || nochange "the package is damaged"

if [ -n "$EXPUPD_TEST_ROOT" ]; then
  ui_print "TEST MODE: using $EXPUPD_TEST_ROOT instead of the system partition"
  MNT="$EXPUPD_TEST_ROOT"
else
  if [ -n "$DEVICES" ]; then
    dev="$(getprop ro.product.device)"; prod="$(getprop ro.build.product)"; ok=""
    for x in $DEVICES; do [ "$dev" = "$x" ] || [ "$prod" = "$x" ] && ok=1; done
    [ -n "$ok" ] || nochange "this package is for $DEVICES, this device is '$dev'"
  fi
  SLOT="$(getprop ro.boot.slot_suffix 2>/dev/null)"
  BLK=""
  for c in $CANDIDATES; do
    eval "c=$c"
    [ -b "$c" ] && { BLK="$c"; break; }
  done
  [ -n "$BLK" ] || nochange "no system partition found"
  for m in /system_root /system /mnt/system "$MNT"; do umount "$m" 2>/dev/null; done
  real="$(readlink -f "$BLK")"
  grep -q "^$real " /proc/mounts && nochange "the system partition is still mounted"
  command -v blockdev >/dev/null 2>&1 && blockdev --setrw "$BLK" 2>/dev/null
  mkdir -p "$MNT" && mount -t ext4 -o rw "$BLK" "$MNT" || nochange "cannot mount $BLK read-write"
  MOUNTED=1
fi

ui_print "Checking the installed build..."
[ -f "$MNT/system/build.prop" ] || nochange "no /system/build.prop on the system partition"
bn="$(grep '^ro.experience.build.number=' "$MNT/system/build.prop" | tail -n 1)"
bn="${bn#ro.experience.build.number=}"
if [ "$bn" = "$TO_BUILD" ]; then
  ui_print "This device already runs $TO_BUILD. Nothing to do."
  cleanup
  exit 0
fi
[ "$bn" = "$FROM_BUILD" ] || nochange "this device runs '${bn:-not Experience UI}', not $FROM_BUILD"

ui_print "Checking every file this update touches..."
bad=0
while IFS='|' read -r op p a b c d e f; do
  t="$MNT$p"
  case "$op" in
    DF) { [ ! -e "$t" ] && [ ! -L "$t" ]; } || { [ -f "$t" ] && [ ! -L "$t" ] && [ "$(sha "$t")" = "$a" ]; } \
          || { ui_print "  modified: $p"; bad=1; } ;;
    DL) { [ ! -e "$t" ] && [ ! -L "$t" ]; } || { [ -L "$t" ] && [ "$(readlink "$t")" = "$a" ]; } \
          || { ui_print "  modified: $p"; bad=1; } ;;
    DD) if [ -d "$t" ] && [ ! -L "$t" ]; then
          for x in "$t"/* "$t"/.[!.]* "$t"/..?*; do
            { [ -e "$x" ] || [ -L "$x" ]; } || continue
            grep -qxF "$p/${x##*/}" "$DELS" || { ui_print "  unexpected file: $p/${x##*/}"; bad=1; }
          done
        elif [ -e "$t" ] || [ -L "$t" ]; then ui_print "  not a directory: $p"; bad=1; fi ;;
    MD) { [ ! -e "$t" ] && [ ! -L "$t" ]; } || { [ -d "$t" ] && [ ! -L "$t" ]; } || { ui_print "  in the way: $p"; bad=1; } ;;
    WF) cur=""
        if [ -f "$t" ] && [ ! -L "$t" ]; then cur="$(sha "$t")"
        elif [ -e "$t" ] || [ -L "$t" ]; then cur="(not a file)"; fi
        if [ "$e" = "-" ]; then [ -z "$cur" ] || [ "$cur" = "$f" ] || { ui_print "  in the way: $p"; bad=1; }
        else [ "$cur" = "$e" ] || [ "$cur" = "$f" ] || { ui_print "  modified: $p"; bad=1; }; fi ;;
    WL) cur=""
        if [ -L "$t" ]; then cur="$(readlink "$t")"; elif [ -e "$t" ]; then cur="(not a link)"; fi
        if [ "$d" = "-" ]; then [ -z "$cur" ] || [ "$cur" = "$e" ] || { ui_print "  in the way: $p"; bad=1; }
        else [ "$cur" = "$d" ] || [ "$cur" = "$e" ] || { ui_print "  modified: $p"; bad=1; }; fi ;;
    AT) if [ "$e" = "-" ]; then [ -d "$t" ] || { ui_print "  missing: $p"; bad=1; }
        else [ -f "$t" ] && [ "$(sha "$t")" = "$e" ] || { ui_print "  modified: $p"; bad=1; }; fi ;;
    *) nochange "unknown operation '$op'" ;;
  esac
done < "$OPS"
[ "$bad" = 0 ] || nochange "the files above are not the ones from $FROM_BUILD"

ui_print "Verifying the update payload..."
grep '^WF|' "$OPS" | while IFS='|' read -r op p a b c d e f; do
  [ "$(unzip -p "$ZIP" "payload/$f" | sha256sum | { read -r s _; echo "$s"; })" = "$f" ] || { echo "$f" > "$D/badpayload"; break; }
done
[ -f "$D/badpayload" ] && nochange "the package payload is damaged (download it again)"

ui_print "Checking SELinux labels and free space..."
probe="$MNT/system/.experience-update-probe"
rm -f "$probe" "$probe.l"
touch "$probe" && ln -s /system "$probe.l" || nochange "cannot write to the system partition"
grep -E '^(MD|WF|AT)\|' "$OPS" | while IFS='|' read -r op p a b c d e f; do echo "$d"; done | sort -u > "$D/labels"
grep '^WL|' "$OPS" | while IFS='|' read -r op p a b c d e f; do echo "$c"; done | sort -u > "$D/linklabels"
while read -r l; do set_ctx "$l" "$probe" 2>/dev/null || { rm -f "$probe" "$probe.l"; nochange "cannot apply SELinux label $l"; }; done < "$D/labels"
while read -r l; do set_ctx -h "$l" "$probe.l" 2>/dev/null || { rm -f "$probe" "$probe.l"; nochange "cannot apply SELinux label $l"; }; done < "$D/linklabels"
rm -f "$probe" "$probe.l"
set -- $(df -Pk "$MNT" | tail -n 1)
avail="$4"
case "$avail" in ''|*[!0-9]*) nochange "cannot read the free space of the system partition" ;; esac
[ "$avail" -ge "$REQUIRED_KB" ] || nochange "not enough free space on system (${avail} KB free, ${REQUIRED_KB} KB needed)"

ui_print "Installing..."
fail=""
while IFS='|' read -r op p a b c d e f; do
  t="$MNT$p"
  case "$op" in
    DF|DL) rm -f "$t" || { fail="$p"; break; } ;;
    DD) [ -d "$t" ] && { rm -f "$t"/* "$t"/.[!.]* "$t"/..?* 2>/dev/null; rmdir "$t" || { fail="$p"; break; }; } ;;
    MD) { [ -d "$t" ] || mkdir "$t"; } && chown "$b:$c" "$t" && chmod "$a" "$t" && set_ctx "$d" "$t" || { fail="$p"; break; } ;;
    WF) if [ "$(sha "$t" 2>/dev/null)" != "$f" ]; then
          n="$t.experience-new"
          unzip -p "$ZIP" "payload/$f" > "$n" && [ "$(sha "$n")" = "$f" ] && chown "$b:$c" "$n" && chmod "$a" "$n" \
            && set_ctx "$d" "$n" && mv -f "$n" "$t" || { rm -f "$n"; fail="$p"; break; }
        else
          chown "$b:$c" "$t" && chmod "$a" "$t" && set_ctx "$d" "$t" || { fail="$p"; break; }
        fi ;;
    WL) rm -f "$t" && ln -s "$e" "$t" && chown -h "$a:$b" "$t" && set_ctx -h "$c" "$t" || { fail="$p"; break; } ;;
    AT) chown "$b:$c" "$t" && chmod "$a" "$t" && set_ctx "$d" "$t" || { fail="$p"; break; } ;;
  esac
done < "$OPS"
[ -z "$fail" ] || partial "could not update $fail"

ui_print "Verifying the result..."
while IFS='|' read -r op p a b c d e f; do
  t="$MNT$p"
  case "$op" in
    WF) [ "$(sha "$t")" = "$f" ] || partial "verification failed for $p" ;;
    DF|DL) { [ ! -e "$t" ] && [ ! -L "$t" ]; } || partial "could not remove $p" ;;
    WL) [ "$(readlink "$t")" = "$e" ] || partial "verification failed for $p" ;;
  esac
done < "$OPS"
bn="$(grep '^ro.experience.build.number=' "$MNT/system/build.prop" | tail -n 1)"
[ "${bn#ro.experience.build.number=}" = "$TO_BUILD" ] || partial "the build number was not updated"

cleanup
ui_print " "
ui_print "Done: $TO_BUILD. Reboot to system."
ui_print "(The first boot re-optimises the updated apps and takes a few minutes.)"
exit 0
"""

README = """Experience UI {fv} -> {tv} small update ({title})
======================================================================

For devices that run exactly {from_build} (Settings > About shows the build number).
It replaces only the {nfiles} files that changed ({payload_mb:.1f} MB of payload) and keeps
your apps and data. Anything else (another build, a modified system, a different device)
is refused before any change is made: install the full package ({full}) instead.

Install: TWRP > Install > select this zip (or Advanced > ADB Sideload, then
  adb sideload {name}). Stock and LineageOS recovery cannot run it.
GSI only: your device must already boot the {fv} GSI with verified boot disabled (as the
  GSI install requires), and TWRP must be able to mount the system partition.

What it checks before changing anything:
  * ro.experience.build.number in /system/build.prop is {from_build};
  * the SHA-256 of every file it replaces or removes is the {fv} original (or already the
    {tv} file, so an interrupted install can simply be run again);
  * the SHA-256 of every file inside this zip; that the SELinux labels can be applied;
    that the system partition has enough free space ({req_mb:.0f} MB).
/system/build.prop (the build number) is written last. Do not interrupt it; if it is
interrupted, run it again or install the full package.

Signed with the public AOSP test key (whole-file signature), like the full packages.
"""


def build_zip(a, old, new, ops, from_build, to_build, out):
    t = TARGETS[a.target]
    rows = []
    for op in ("DF", "DL", "DD", "MD", "WF", "WL", "AT"):
        if op == "WF":
            continue
        rows += [[op] + r for r in ops[op]] if op not in ("WL", "AT") else []
    # Order: deletes, dir removals, dir creations, files, links, attribute-only, build.prop last.
    ordered = ([["DF"] + r for r in ops["DF"]] + [["DL"] + r for r in ops["DL"]] + [["DD"] + r for r in ops["DD"]]
               + [["MD"] + r for r in ops["MD"]] + [["WF"] + r for r in ops["WF"] if r[0] != "/system/build.prop"]
               + [["WL"] + r for r in ops["WL"]] + [["AT"] + r for r in ops["AT"]]
               + [["WF"] + r for r in ops["WF"] if r[0] == "/system/build.prop"])
    ops_txt = "".join("|".join(r) + "\n" for r in ordered)
    dels = "".join(r[0] + "\n" for k in ("DF", "DL", "DD") for r in ops[k])
    req = required_kb(old, new, ops)
    fv = from_build[3:].rsplit(".", 2)[0]
    tv = to_build[3:].rsplit(".", 2)[0]
    script = UPDATE_BINARY
    for k, v in {"@FROM_BUILD@": from_build, "@TO_BUILD@": to_build, "@DEVICES@": t["devices"],
                 "@CANDIDATES@": t["candidates"], "@REQUIRED_KB@": str(req), "@TITLE@": t["title"],
                 "@FROM_VERSION@": fv, "@TO_VERSION@": tv,
                 "@OPS_SHA256@": hashlib.sha256(ops_txt.encode()).hexdigest(),
                 "@DELS_SHA256@": hashlib.sha256(dels.encode()).hexdigest()}.items():
        script = script.replace(k, v)
    if "@" in re.sub(r"[\w.-]+@[\w.-]+", "", script).replace('"$@"', ""):
        die("unfilled placeholder in update-binary")

    payload = {}
    for r in ops["WF"]:
        payload.setdefault(r[6], r[0])
    payload_bytes = sum(new.entries[p].size for p in payload.values())
    unsigned = out + ".unsigned"
    with tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(out))) as d, \
            zipfile.ZipFile(unsigned, "w", zipfile.ZIP_DEFLATED, allowZip64=False, compresslevel=9) as z:
        def put(name, data, mode=0o644):
            zi = zipfile.ZipInfo(name, date_time=(2009, 1, 1, 0, 0, 0))
            zi.external_attr = mode << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, data)
        put("META-INF/com/google/android/update-binary", script, 0o755)
        put("META-INF/com/google/android/updater-script", "# The installer is update-binary (TWRP).\n")
        put("experience-update/ops.txt", ops_txt)
        put("experience-update/deletes.txt", dels)
        counts = {k: len(v) for k, v in ops.items()}
        info = {"from_build": from_build, "to_build": to_build, "target": a.target, "kind": "twrp-file-update",
                "operations": counts, "payload_files": len(payload), "payload_bytes": payload_bytes,
                "required_free_kb": req, "changed_paths": [r[0] for r in ordered]}
        put("experience-update/info.json", json.dumps(info, indent=2) + "\n")
        put("README.txt", README.format(fv=fv, tv=tv, title=t["title"], from_build=from_build,
                                        nfiles=len(ops["WF"]) + len(ops["WL"]), payload_mb=payload_bytes / 1e6,
                                        full=t["full"].replace("<version>", tv), name=os.path.basename(out),
                                        req_mb=req / 1024))
        for sha, p in sorted(payload.items()):
            local = os.path.join(d, sha)
            new.dump(p, local)
            if hashlib.sha256(open(local, "rb").read()).hexdigest() != sha:
                die(f"{p}: dumped content does not match its hash")
            zi = zipfile.ZipInfo("payload/" + sha, date_time=(2009, 1, 1, 0, 0, 0))
            zi.external_attr = 0o644 << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            with open(local, "rb") as f, z.open(zi, "w") as dst:
                shutil.copyfileobj(f, dst)
            os.remove(local)
    size = os.path.getsize(unsigned)
    if size >= a.max_bytes:
        os.remove(unsigned)
        die(f"update package is {size} bytes, over the {a.max_bytes}-byte limit: ship only the full image")
    r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "sign-ota-wholefile.py"), "--in", unsigned,
                        "--out", out, "--key", a.key, "--cert", a.cert], capture_output=True, text=True)
    os.remove(unsigned)
    if r.returncode != 0:
        die("signing failed:\n" + r.stdout + r.stderr)
    log(r.stdout.strip().replace("\n", " | "))
    return info


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--old", required=True, help="old system image (raw/sparse/.img.xz) or full block OTA zip")
    ap.add_argument("--new", required=True, help="new system image (raw/sparse/.img.xz) or full block OTA zip")
    ap.add_argument("--target", required=True, choices=sorted(TARGETS))
    ap.add_argument("--out", required=True)
    ap.add_argument("--key", required=True, help="AOSP testkey.pk8 (as the full packages)")
    ap.add_argument("--cert", required=True, help="AOSP testkey.x509.pem")
    ap.add_argument("--from-build", help="expected ro.experience.build.number of --old")
    ap.add_argument("--to-build", help="expected ro.experience.build.number of --new")
    ap.add_argument("--work", help="scratch directory for raw images (default: next to --out)")
    ap.add_argument("--max-bytes", type=int, default=MAX_BYTES)
    a = ap.parse_args()
    for tool in ("debugfs", "dumpe2fs"):
        if shutil.which(tool) is None:
            die(f"{tool} is required (e2fsprogs)")
    if zipfile.is_zipfile(a.old) and zipfile.is_zipfile(a.new):
        differ = other_zip_entries(a.old, a.new)
        if differ:
            die(f"the full packages also differ outside the system image ({', '.join(differ)}); "
                "a system-only update would not install that")
    work = tempfile.mkdtemp(prefix="expupd-", dir=a.work or os.path.dirname(os.path.abspath(a.out)))
    try:
        imgs = {}
        for key, src in (("old", a.old), ("new", a.new)):
            raw = src
            with open(src, "rb") as f:
                magic = f.read(4)
            if zipfile.is_zipfile(src) or src.endswith(".xz") or magic == b"\x3a\xff\x26\xed":
                raw = prepare(src, os.path.join(work, key + ".img"))
            log(f"scanning {key} image {os.path.basename(src)}")
            imgs[key] = Image(raw).scan()
            log(f"  {len(imgs[key].entries)} entries")
        old, new = imgs["old"], imgs["new"]
        from_build = old.prop("ro.experience.build.number")
        to_build = new.prop("ro.experience.build.number")
        for want, got, what in ((a.from_build, from_build, "old"), (a.to_build, to_build, "new")):
            if not BUILD_NUMBER.match(got):
                die(f"{what} image has no Experience build number ({got!r})")
            if want and want != got:
                die(f"{what} image is {got}, expected {want}")
        if not from_build < to_build:
            die(f"{to_build} is not newer than {from_build}")
        for name in ("ro.experience.edition", "ro.experience.gsi"):
            if old.prop(name) != new.prop(name):
                die(f"{name} differs between the images: {old.prop(name)!r} != {new.prop(name)!r}")
        if (a.target == "gsi") != (new.prop("ro.experience.gsi") == "1"):
            die(f"--target {a.target} does not fit the image (ro.experience.gsi={new.prop('ro.experience.gsi')!r})")
        ops = plan(old, new)
        for k, v in ops.items():
            log(f"  {k}: {len(v)}")
        info = build_zip(a, old, new, ops, from_build, to_build, a.out)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    size = os.path.getsize(a.out)
    digest = hashlib.sha256(open(a.out, "rb").read()).hexdigest()
    with open(a.out + ".sha256", "w") as f:
        f.write(f"{digest}  {os.path.basename(a.out)}\n")
    info.update({"zip": os.path.basename(a.out), "bytes": size, "sha256": digest})
    with open(os.path.splitext(a.out)[0] + ".info.json", "w") as f:
        json.dump({k: v for k, v in info.items() if k != "changed_paths"}, f, indent=2)
        f.write("\n")
    log(f"{a.out}: {size} bytes ({size / 1e6:.1f} MB), {from_build} -> {to_build}, sha256 {digest}")


if __name__ == "__main__":
    main()
