#!/usr/bin/env bash
#
# Static gate on the built Altura OS Mobile (Y9) zips (design section 5.5), run by the workflow
# after scripts/y9-os/make-zips.py and by tests/y9os/test_installer.py:
#
#   check-installer.sh <dir with the zips and zips.json>
#
# Fails unless:
#   - every zip named in zips.json is there with that size and sha256; part zips are below the
#     part limit and every zip is below 2 GiB;
#   - the install, to-android, to-altura and remove zips carry the same update-binary, it parses
#     (sh -n), and altura/mode is install / to-android / to-altura / remove;
#   - in the update-binary (code lines, with message and file-text strings left out):
#       * every dd writes only to "$KERN" (the partition named exactly kernel or kernel_a), or to a
#         file below "$STORE/" (= /data/altura), "$INCOMING/" or "$BK_DIR/" (the microSD backup
#         folder), and these variables have their exact definitions;
#       * every redirection goes to the recovery's command pipe, the page-cache knob, /dev/null,
#         the installer's temp files or one of those folders;
#       * no mkfs, format, fsck, resize, wipe, blkdiscard, sgdisk, parted, fastboot, reboot, setprop,
#         twrp command or OpenRecoveryScript; mounts are read-only;
#       * rm -rf only on "$INCOMING" or "$STORE/<name>" (absolute /data/altura paths on the phone);
#       * no never-touch partition name (design D10 rule 3) in a write position; partitions are
#         looked up only as kernel, kernel_a, vendor and the three recovery names (read only);
#       * in install mode the eRecovery note comes before the backup, the backup before the
#         writes in /data/altura, and the kernel write last (Internet Recovery is not required);
#   - build.json matches the zip entries: kernel.img, to-android.zip (= the to-android zip),
#     RESTORE.txt, every home.img and rootfs.img piece (in the zip build.json names) and the
#     sha256 of the whole images.
set -euo pipefail
dir="${1:?usage: check-installer.sh <dir with the zips>}"
[[ -f "$dir/zips.json" ]] || { echo "::error::installer check: no zips.json in $dir"; exit 1; }
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
ub="$work/update-binary"
inst="$(python3 -I -c 'import json,sys; z=json.load(open(sys.argv[1]))["zips"]; print([e["name"] for e in z if e["role"]=="install"][0])' "$dir/zips.json")"
unzip -p "$dir/$inst" META-INF/com/google/android/update-binary > "$ub" || { echo "::error::installer check: cannot read update-binary"; exit 1; }
sh -n "$ub" || { echo "::error::installer check: update-binary does not parse"; exit 1; }
python3 -I - "$dir" "$ub" <<'PY'
import hashlib
import json
import os
import re
import sys
import zipfile

d, ub_path = sys.argv[1], sys.argv[2]
errors = []


def fail(msg):
    errors.append(msg)


def sha(b):
    return hashlib.sha256(b).hexdigest()


ub = open(ub_path, encoding="utf-8").read()

# --- 1. the update-binary -----------------------------------------------------------------------
NEVER = ["xloader", "fastboot", "dts", "dto", "oeminfo", "nvme", "modemnvm", "modem", "secure_storage",
         "vbmeta", "system", "vendor", "odm", "product", "cust", "cache", "recovery_ramdisk",
         "recovery_vendor", "erecovery", "userdata"]
never_re = re.compile(r"\b(" + "|".join(NEVER) + r")\w*", re.IGNORECASE)
string_re = re.compile(r'"(?:[^"\\]|\\.)*"')

lines = ub.splitlines()
code = []
in_heredoc = False
for n, raw in enumerate(lines, 1):
    line = raw.strip()
    if in_heredoc:
        if line == "EOF":
            in_heredoc = False
        continue
    if "<<'EOF'" in line:
        in_heredoc = True
    if not line or line.startswith("#"):
        continue
    code.append((n, line))
if in_heredoc:
    fail("unterminated here-document")


def strip_text(line):
    """The line with message/file text left out: ui_print, abort and echo strings become ""."""
    line = re.sub(r'\b(ui_print|abort|echo)\s+"(?:[^"\\]|\\.)*"', r'\1 ""', line)
    line = re.sub(r"'[^']*'", "''", line)
    line = re.sub(r"\b[0-9]?>/dev/null", "", line)
    return line


for n, line in code:
    if line.startswith("ui_print ") and "$(" in line and not re.fullmatch(r'ui_print "[^"]*\$\(short "\$[A-Z_]+"\)[^"]*"', line):
        fail(f"{n}: ui_print runs a command: {line}")
    c = strip_text(line)
    # forbidden commands and words in code
    m = re.search(r"\b(mkfs\w*|mke2fs|make_f2fs|make_ext4fs|blkdiscard|sgdisk|parted|resize2fs|e2fsck|fsck\w*|"
                  r"reboot|setprop|fastboot|format|wipe\w*|openrecoveryscript|powerctl|mkswap|losetup)\b", c, re.I)
    if m:
        fail(f"{n}: forbidden command or word '{m.group(1)}': {line}")
    if re.search(r"(^|[;&|(]\s*|\b(then|do|else)\s+)twrp\b", c):
        fail(f"{n}: twrp command: {line}")
    # dd targets
    for dm in re.finditer(r"(?:^|[\s;|&(])dd\s([^;|&]*)", c):
        args = dm.group(1)
        om = re.search(r'\bof=("[^"]*"|\S+)', args)
        if not om:
            fail(f"{n}: dd without of=: {line}")
            continue
        t = om.group(1)
        if not (t == '"$KERN"' or t.startswith(('"$STORE/', '"$INCOMING/', '"$BK_DIR/'))):
            fail(f"{n}: dd writes to {t}: {line}")
    # redirections
    for rm_ in re.finditer(r"(?<![0-9&<>])>>?\s*(\"[^\"]*\"|[^\s;|&)]+)", c):
        t = rm_.group(1)
        ok = (t in ('"/proc/self/fd/$OUTFD"', '"$DROP_CACHES"', "/dev/null", '"$BUILD_JSON"')
              or t.startswith(('"$TMP_DIR/', '"$STORE/', '"$INCOMING/', '"$BK_DIR/')))
        if not ok:
            fail(f"{n}: redirection to {t}: {line}")
    # rm -rf
    for rr in re.finditer(r"\brm\s+-[a-z]*r[a-z]*\s+([^;|&]*)", c):
        for t in rr.group(1).split():
            if t in ("2>/dev/null",):
                continue
            if not (t == '"$INCOMING"' or re.fullmatch(r'"\$STORE/[a-z.]+"', t)):
                fail(f"{n}: rm -rf on {t}: {line}")
    # mounts
    for mm in re.finditer(r"(?:^|[\s;|&(])mount\s([^;|&]*)", c):
        if not re.match(r"-o ro(,noload)? ", mm.group(1)):
            fail(f"{n}: mount that is not read-only: {line}")
        elif not re.match(r"-o ro(,noload)? -t (ext4|erofs) ", mm.group(1)):
            fail(f"{n}: mount without an explicit filesystem type: {line}")
        elif " -t ext4 " in " " + mm.group(1) and "noload" not in mm.group(1):
            fail(f"{n}: ext4 mount without noload (a dirty journal would be replayed): {line}")
    # never-touch names: never next to a write
    if never_re.search(c) and re.search(r"(\bdd\b|\bof=|>|\bmv\b|\brm\b|\bcp\b|\bblockdev\s+--setrw)", c):
        fail(f"{n}: never-touch name in a write position: {line}")
    # partition lookups
    for pm in re.finditer(r"\bpart\s+(\"[^\"]*\"|\S+)", c):
        if pm.group(1).rstrip(')"') not in ("kernel", "kernel_a", "vendor", '"$1', '"$1_a'):
            fail(f"{n}: looks up partition {pm.group(1)}: {line}")
    for pm in re.finditer(r"\brecovery_name\s+(\S+)", c):
        if pm.group(1).rstrip(')"') not in ("erecovery_ramdisk", "recovery_ramdisk", "recovery_vendor"):
            fail(f"{n}: recovery_name {pm.group(1)}: {line}")
    if re.search(r"\bKERN=", c) and c not in ('KERN="$k1"', 'KERN="$k2"', '[ -n "$KERN" ] || KERN="$k2"'):
        fail(f"{n}: KERN assigned: {line}")

exact = ['DATA_DIR="${EXP_TEST_DATA_DIR:-/data}"', 'STORE="$DATA_DIR/altura"', 'INCOMING="$STORE/.incoming"',
         'SD_DIR="${EXP_TEST_SD_DIR:-/external_sd}"', 'BK_DIR="$SD_DIR/Download/ExperienceUpdates"',
         'k1="$(part kernel)"', 'k2="$(part kernel_a)"', 'KERN_PART_BYTES=25165824',
         'BYNAME_DIRS="${EXP_TEST_BYNAME_DIRS:-/dev/block/by-name /dev/block/bootdevice/by-name}"',
         'BATTERY="${EXP_TEST_BATTERY:-/sys/class/power_supply/Battery/capacity}"',
         'DROP_CACHES="${EXP_TEST_DROP_CACHES:-/proc/sys/vm/drop_caches}"',
         '/*/altura/.incoming) rm -rf "$INCOMING" ;;', 'trap cleanup_incoming EXIT']
cl = [c for _, c in code]
for e in exact:
    if e not in cl:
        fail(f"missing exact line: {e}")
for v in ("DATA_DIR", "STORE", "INCOMING", "SD_DIR", "BK_DIR", "k1", "k2"):
    defs = [c for c in cl if c.startswith(v + "=")]
    if len(defs) != 1:
        fail(f"{v} is assigned {len(defs)} times")
if cl[-1] != "exit 0":
    fail("does not end with exit 0")
if "Internet Recovery is NOT required to install Altura OS." not in ub:
    fail("the non-fatal eRecovery note (Internet Recovery not required) is missing")
if 'abort "Your eRecovery is not Internet Recovery' in ub:
    fail("the installer still hard-aborts when eRecovery is not Internet Recovery")
if "fastboot flash erecovery_ramdisk" in ub:
    fail("the installer still tells the user to flash erecovery_ramdisk (Internet Recovery dependence)")
for need in ("c57b8214ece1094e881b149a37edbc201c962429ca50be34999348188e5567b2",
             "67af454fe8402a9bed93adde38a8e60cdfda3020170cb2121655e8449f55bac7",
             "tr -dc 'a-km-z2-9' < /dev/urandom", "( umask 077;", 'chmod 600 "$INCOMING/initial-password"'):
    if need not in ub:
        fail(f"missing: {need}")


def first(s):
    for n, c in code:
        if s in c:
            return n
    return None


order = [first('if [ "$EREC" != internet-recovery ]; then'), first('BAT="$(head -c 8 "$BATTERY"'),
         first('MISS="$(pieces_present rootfs.img'), first("NEED=$(awk"),
         first('[ "$(unzip -p "$ZIP" altura/kernel.img | sha256sum'), first('mkdir -p "$STORE" "$STORE/kernels"'),
         None, first('write_pieces rootfs.img "$R_PIECES"'), first('mv "$INCOMING/manifest.json" "$STORE/manifest.json"'),
         first('switch_kernel "$STORE/kernels/altura.img" "$K_SIZE" "$K_SHA" "$BACKUP"')]
# the backup call in install mode: the first bare "backup_kernel" line after the store is created
order[6] = next((n for n, c in code if c == "backup_kernel" and order[5] and n > order[5]), None)
if None in order:
    fail(f"install steps not found: {order}")
elif order != sorted(order):
    fail(f"install order wrong (checks < backup < files < kernel last): {order}")

# --- 2. the zips --------------------------------------------------------------------------------
zj = json.load(open(os.path.join(d, "zips.json")))
limit = zj["part_limit_bytes"]
roles = {}
for e in zj["zips"]:
    p = os.path.join(d, e["name"])
    if not os.path.isfile(p):
        fail(f"{e['name']} is missing")
        continue
    size = os.path.getsize(p)
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    if size != e["size"] or h.hexdigest() != e["sha256"]:
        fail(f"{e['name']}: size or sha256 differs from zips.json")
    if size >= 2 << 30:
        fail(f"{e['name']}: 2 GiB or more")
    if e["role"] == "rootfs-part" and size >= limit:
        fail(f"{e['name']}: not below the part limit")
    roles.setdefault(e["role"], []).append(p)
for r in ("install", "to-android", "to-altura", "remove", "rootfs-part"):
    if r not in roles:
        fail(f"no {r} zip")
if errors:
    print("\n".join("::error::installer check: " + x for x in errors))
    sys.exit(1)

UBN = "META-INF/com/google/android/update-binary"
for r, mode in (("install", "install"), ("to-android", "to-android"), ("to-altura", "to-altura"), ("remove", "remove")):
    with zipfile.ZipFile(roles[r][0]) as z:
        if z.read(UBN).decode() != ub:
            fail(f"{r}: update-binary differs from the install zip's")
        if z.read("altura/mode").decode().strip() != mode:
            fail(f"{r}: altura/mode is not {mode}")
        for i in z.infolist():
            if i.compress_type != zipfile.ZIP_DEFLATED:
                fail(f"{r}: {i.filename} is not deflated")

zips = {os.path.basename(p): p for ps in roles.values() for p in ps}
with zipfile.ZipFile(roles["install"][0]) as z:
    bj = json.loads(z.read("altura/build.json"))
    ent = bj["entries"]
    for name in ("kernel.img", "RESTORE.txt", "to-android.zip"):
        b = z.read("altura/" + name)
        if len(b) != ent[name]["size"] or sha(b) != ent[name]["sha256"]:
            fail(f"build.json: {name} does not match the zip entry")
    if z.read("altura/to-android.zip") != open(roles["to-android"][0], "rb").read():
        fail("the embedded to-android.zip is not the to-android zip")
    if z.read("altura/kernel.img")[:8] != b"ANDROID!" or ent["kernel.img"]["size"] > 25165824:
        fail("kernel.img is not a boot image that fits the kernel partition")
for img in ("rootfs.img", "home.img"):
    h = hashlib.sha256()
    total = 0
    for i in range(ent[img]["pieces"]):
        pn = f"{img}.{i:03d}"
        pe = ent.get(pn)
        if not pe:
            fail(f"build.json has no {pn}")
            break
        zn = roles["install"][0] if pe["zip"] == "self" else zips.get(pe["zip"])
        if not zn:
            fail(f"{pn}: zip {pe['zip']} is missing")
            break
        with zipfile.ZipFile(zn) as z:
            try:
                b = z.read("altura/" + pn)
            except KeyError:
                fail(f"{pn} is not in {pe['zip']}")
                break
        if len(b) != pe["size"] or sha(b) != pe["sha256"]:
            fail(f"build.json: {pn} does not match the zip entry")
        h.update(b)
        total += len(b)
    if total != ent[img]["size"] or h.hexdigest() != ent[img]["sha256"]:
        fail(f"build.json: the pieces of {img} do not make the whole image")

if errors:
    print("\n".join("::error::installer check: " + x for x in errors))
    sys.exit(1)
print(f"installer zips OK: {len(zj['zips'])} zips; writes only the kernel partition, /data/altura and the "
      f"microSD backup folder; no wipe, no format, no reboot; build.json matches")
PY
