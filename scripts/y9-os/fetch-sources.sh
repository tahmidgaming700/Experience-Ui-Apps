#!/usr/bin/env bash
# Fetch the source code that the Altura OS Mobile (Y9) 1.0 release must offer (design 5.6), for
# the publish job of .github/workflows/altura-os-y9.yml.
#
#   fetch-sources.sh --out DIR [--rootfs-packages rootfs-packages.txt] [--jobs 8]
#
# Writes to DIR:
#   android_kernel_huawei_kirin710-9-<commit>.tar.gz  the kernel source, downloaded again and checked
#                                                     against mobile/y9-kernel/kernel.lock (the
#                                                     changes tarball is a kernel-job asset already)
#   initramfs-sources.tar   .dsc + orig + debian tarballs of every Debian source package whose
#                           binaries are in the initramfs ("release" lines of
#                           mobile/y9-os/initramfs/pins.txt: busybox, e2fsprogs, util-linux, glibc),
#                           from the same Debian snapshot (altura-reboot links no libc)
#   rootfs-sources-partK.tar  sources of every source package in rootfs-packages.txt, each part
#                           smaller than 1900 MiB:
#                             Debian-origin packages: the Filename in the Droidian snapshot's
#                             Packages index carries the Debian snapshot time
#                             (debian/<time>/pool/...): .dsc and its files from
#                             snapshot.debian.org/archive/debian/<time>/pool/...;
#                             Droidian-built packages: a tarball of github.com/droidian/<source> at
#                             the git hash in the version (git<date>.<hash>)
#   SOURCES.txt             every source package as "fetched <files>" or "MISSING <reason>" (never
#                           silently skipped), and the note on android-system-gsi-28 (a repackaged
#                           prebuilt Halium 9 / LineageOS image).
# The Droidian snapshot index is verified: InRelease against INRELEASE_SHA256 of
# mobile/y9-os/rootfs/droidian.lock, each Packages file against the SHA256 lines of InRelease.
# Every Debian file is checked against the sha256 in its .dsc.
set -euo pipefail

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
OUT="" PKGS="" JOBS=8
while [[ $# -gt 0 ]]; do
  case "$1" in
    --out) OUT=$2; shift 2 ;;
    --rootfs-packages) PKGS=$2; shift 2 ;;
    --jobs) JOBS=$2; shift 2 ;;
    -h|--help) sed -n '2,32p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
[[ -n "$OUT" ]] || { echo "usage: fetch-sources.sh --out DIR [--rootfs-packages FILE]" >&2; exit 2; }
for t in curl python3 sha256sum tar; do
  command -v "$t" >/dev/null || { echo "missing host tool: $t" >&2; exit 1; }
done
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
if [[ -n "$PKGS" ]]; then
  PKGS=$(cd "$(dirname "$PKGS")" && pwd)/$(basename "$PKGS")
fi

# --- kernel source tarball (re-downloaded, sha256 from kernel.lock) -------------------------------
lock_val() { sed -n "s/^$1=//p" "$REPO/mobile/y9-kernel/kernel.lock" | head -n 1; }
KURL=$(lock_val SOURCE_TARBALL_URL)
KNAME=$(lock_val SOURCE_TARBALL_NAME)
KSHA=$(lock_val SOURCE_TARBALL_SHA256)
echo "=== kernel source $KNAME"
curl -fL --retry 5 --retry-delay 5 --connect-timeout 30 -o "$OUT/$KNAME.part" "$KURL"
mv "$OUT/$KNAME.part" "$OUT/$KNAME"
echo "$KSHA  $OUT/$KNAME" | sha256sum -c -

# --- Debian and Droidian source packages -------------------------------------------------------
python3 -I - "$REPO" "$OUT" "$PKGS" "$JOBS" "$KNAME" <<'PYEOF'
import concurrent.futures
import gzip
import hashlib
import io
import lzma
import os
import re
import sys
import tarfile
import time
import urllib.error
import urllib.request

repo, out, pkgs_path, jobs, kname = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5]
PART_LIMIT = 1900 * 1024 * 1024
DEBIAN_SNAPSHOT = "https://snapshot.debian.org/archive/debian"
work = os.path.join(out, ".work")
os.makedirs(work, exist_ok=True)


def get(url, tries=4):
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "altura-sources/1.0"}),
                                        timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise
            last = e
        except (urllib.error.URLError, OSError) as e:
            last = e
        time.sleep(5 * (i + 1))
    raise last


def sha(b):
    return hashlib.sha256(b).hexdigest()


def read_kv(path):
    out_ = {}
    with open(path) as fh:
        for line in fh:
            m = re.match(r"^([A-Z0-9_]+)=(.*)$", line.rstrip("\n"))
            if m:
                out_[m.group(1)] = m.group(2)
    return out_


def nover(v):
    return v.split(":", 1)[1] if ":" in v else v


def dsc_files(text):
    """[(name, sha256)] from the Checksums-Sha256 field of a .dsc (signed text is fine)."""
    files, on = [], False
    for line in text.splitlines():
        if line.startswith("Checksums-Sha256:"):
            on = True
            continue
        if on:
            if line.startswith(" "):
                f = line.split()
                if len(f) == 3:
                    files.append((f[2], f[0]))
            else:
                on = False
    return files


def fetch_debian(base, pooldir, source, version, dest):
    """.dsc and its files from <base>/<pooldir>; returns (status, detail)."""
    dsc_name = f"{source}_{nover(version)}.dsc"
    try:
        dsc = get(f"{base}/{pooldir}/{dsc_name}")
    except urllib.error.HTTPError as e:
        return "MISSING", f"{dsc_name}: HTTP {e.code} at {base}/{pooldir}"
    except Exception as e:  # noqa: BLE001 (network errors are reported, not fatal)
        return "MISSING", f"{dsc_name}: {type(e).__name__} {e}"
    names = [dsc_name]
    os.makedirs(dest, exist_ok=True)
    with open(os.path.join(dest, dsc_name), "wb") as fh:
        fh.write(dsc)
    for name, want in dsc_files(dsc.decode("utf-8", "replace")):
        p = os.path.join(dest, name)
        if os.path.exists(p) and sha(open(p, "rb").read()) == want:
            names.append(name)
            continue
        try:
            data = get(f"{base}/{pooldir}/{name}")
        except Exception as e:  # noqa: BLE001
            return "MISSING", f"{name}: {type(e).__name__} {e}"
        if sha(data) != want:
            return "MISSING", f"{name}: sha256 differs from the .dsc"
        with open(p, "wb") as fh:
            fh.write(data)
        names.append(name)
    return "fetched", " ".join(names)


def fetch_github(source, version, dest):
    m = re.search(r"git\d{14}\.([0-9a-f]{7,40})", version)
    if not m:
        return "MISSING", f"no git hash in the version {version} and no Debian snapshot path"
    h = m.group(1)
    os.makedirs(dest, exist_ok=True)
    name = f"{source}-{h}.tar.gz"
    try:
        data = get(f"https://codeload.github.com/droidian/{source}/tar.gz/{h}")
    except urllib.error.HTTPError as e:
        return "MISSING", f"github.com/droidian/{source} @ {h}: HTTP {e.code} (the source repo may have another name)"
    except Exception as e:  # noqa: BLE001
        return "MISSING", f"github.com/droidian/{source} @ {h}: {type(e).__name__} {e}"
    with open(os.path.join(dest, name), "wb") as fh:
        fh.write(data)
    return "fetched", f"{name} (github.com/droidian/{source} @ {h}, sha256 {sha(data)})"


def pack(dirs, prefix, single=False):
    """Tar the files of dirs (sorted) into <prefix>.tar or <prefix>-partK.tar below PART_LIMIT."""
    files = []
    for d in dirs:
        for root, _, names in os.walk(d):
            for n in sorted(names):
                p = os.path.join(root, n)
                files.append((os.path.relpath(p, work), p))
    files.sort()
    parts, cur, size = [], [], 0
    for rel, p in files:
        s = os.path.getsize(p) + 1024
        if s > PART_LIMIT:
            raise SystemExit(f"{rel} alone is larger than a part")
        if cur and size + s > PART_LIMIT - 10 * 1024 * 1024:
            parts.append(cur)
            cur, size = [], 0
        cur.append((rel, p))
        size += s
    if cur:
        parts.append(cur)
    if single and len(parts) > 1:
        raise SystemExit(f"{prefix} does not fit one part")
    names = []
    for i, part in enumerate(parts, 1):
        name = f"{prefix}.tar" if single else f"{prefix}-part{i}.tar"
        with tarfile.open(os.path.join(out, name), "w", format=tarfile.PAX_FORMAT) as tar:
            for rel, p in part:
                ti = tar.gettarinfo(p, arcname=rel)
                ti.uid = ti.gid = 0
                ti.uname = ti.gname = "root"
                ti.mtime = 1766534400
                with open(p, "rb") as fh:
                    tar.addfile(ti, fh)
        names.append(name)
    return names


report = ["Altura OS Mobile for Huawei Y9 2019 1.0: source code of what the release contains", "",
          f"Kernel: {kname} (Iceows/android_kernel_huawei_kirin710-9, sha256 checked against "
          "mobile/y9-kernel/kernel.lock) plus altura-y9-os-1.0-changes.tar.gz (our patches and config).", ""]

# initramfs: Debian packages of the "release" pins, from the same snapshot
pins = os.path.join(repo, "mobile", "y9-os", "initramfs", "pins.txt")
snap = None
srcs = {}
with open(pins) as fh:
    for line in fh:
        if line.startswith("SNAPSHOT="):
            snap = line.split("=", 1)[1].strip()
        f = line.split()
        if len(f) >= 4 and f[0] == "release":
            pool = f[3]
            pooldir = os.path.dirname(pool)
            source = pooldir.rstrip("/").split("/")[-1]
            srcver = re.sub(r"\+b\d+$", "", f[2])
            srcs[(source, srcver)] = pooldir
report.append("== initramfs (initramfs-sources.tar)")
idirs = []
for (source, ver), pooldir in sorted(srcs.items()):
    dest = os.path.join(work, "initramfs", source)
    st, det = fetch_debian(snap, pooldir, source, ver, dest)
    idirs.append(dest)
    report.append(f"{source} {ver}: {st} {det}")
report.append("altura-reboot: our own code (mobile/y9-os/initramfs/src/altura-reboot.c), no libc linked.")
pack([d for d in idirs if os.path.isdir(d)], "initramfs-sources", single=True)
report.append("")

# rootfs: every source package of rootfs-packages.txt
report.append("== rootfs (rootfs-sources-partK.tar)")
if not pkgs_path or not os.path.exists(pkgs_path):
    report.append("MISSING rootfs-packages.txt was not given: rootfs sources were not fetched")
else:
    dl = read_kv(os.path.join(repo, "mobile", "y9-os", "rootfs", "droidian.lock"))
    base = dl["SNAPSHOT_URL"].rstrip("/")
    suite = dl.get("SUITE", "rolling")
    inrel = get(f"{base}/dists/{suite}/InRelease")
    if sha(inrel) != dl["INRELEASE_SHA256"]:
        raise SystemExit("Droidian InRelease sha256 differs from droidian.lock")
    listed = {}
    for line in inrel.decode("utf-8", "replace").split("SHA256:", 1)[-1].splitlines():
        f = line.split()
        if len(f) == 3 and re.fullmatch(r"[0-9a-f]{64}", f[0]):
            listed[f[2]] = f[0]
    filename = {}   # (source, binary) -> Filename
    for comp in dl.get("COMPONENTS", "main contrib non-free").split():
        data = None
        for ext, dec in (("xz", lzma.decompress), ("gz", gzip.decompress)):
            rel = f"{comp}/binary-arm64/Packages.{ext}"
            if rel not in listed:
                continue
            raw = get(f"{base}/dists/{suite}/{rel}")
            if sha(raw) != listed[rel]:
                raise SystemExit(f"{rel} sha256 differs from InRelease")
            data = dec(raw).decode("utf-8", "replace")
            break
        if data is None:
            report.append(f"MISSING index {comp}/binary-arm64/Packages (not listed in InRelease)")
            continue
        for stanza in data.split("\n\n"):
            fields = dict(re.findall(r"^([A-Za-z-]+): (.*)$", stanza, re.M))
            if "Package" in fields and "Filename" in fields:
                src = fields.get("Source", fields["Package"]).split(" ")[0]
                filename.setdefault((src, fields["Package"], fields.get("Version", "")), fields["Filename"])
    wanted = {}
    with open(pkgs_path) as fh:
        for line in fh:
            f = line.replace("\t", " ").split()
            if len(f) < 2 or line.startswith("#"):
                continue
            name, ver = f[0].split(":")[0], f[1]
            source = f[3] if len(f) > 3 and f[3] not in ("-", "") else name
            source = source.split("(")[0].strip()
            sver = f[4] if len(f) > 4 else ver
            sver = sver.strip("()") or ver
            wanted.setdefault((source, sver), []).append((name, ver))
    rdirs = []

    def one(item):
        (source, sver), bins = item
        fn = None
        for name, ver in bins:
            fn = filename.get((source, name, ver))
            if fn:
                break
        if not fn:
            fn = next((v for (s, b, _), v in filename.items() if s == source), None)
        dest = os.path.join(work, "rootfs", source)
        if source == "android-system-gsi-28":
            note = ("prebuilt Halium 9 / LineageOS image repackaged by Droidian (source package "
                    "android-system-gsi-28-bin); see the note below")
        else:
            note = ""
        m = re.match(r"^debian/(\d{8}T\d{6}Z)/(pool/.+)/[^/]+$", fn or "")
        if m:
            st, det = fetch_debian(f"{DEBIAN_SNAPSHOT}/{m.group(1)}", m.group(2), source, sver, dest)
        else:
            st, det = fetch_github(source, sver, dest)
        return source, sver, st, det + (f"; {note}" if note else ""), dest

    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as ex:
        results = list(ex.map(one, sorted(wanted.items())))
    for source, sver, st, det, dest in results:
        report.append(f"{source} {sver}: {st} {det}")
        if st == "fetched":
            rdirs.append(dest)
    parts = pack(rdirs, "rootfs-sources")
    nmiss = sum(1 for r in results if r[2] != "fetched")
    report.append(f"rootfs: {len(results)} source packages, {len(results) - nmiss} fetched, {nmiss} MISSING; "
                  f"parts: {', '.join(parts)}")
report += ["",
           "== android-system-gsi-28",
           "android-system-gsi-28 (Droidian package, snapshot 101.20261023) is a repackaged prebuilt Halium 9 "
           "image (lineage_halium_arm64-userdebug 9 PQ3A.190801.002); its Debian source package "
           "(android-system-gsi-28-bin) holds no Android sources. The Android sources are LineageOS 16.0 and "
           "Halium 9 (github.com/LineageOS, github.com/Halium), the build recipe github.com/droidian.", ""]
with open(os.path.join(out, "SOURCES.txt"), "w") as fh:
    fh.write("\n".join(report) + "\n")
print("\n".join(report[-12:]))
PYEOF
rm -rf "$OUT/.work"
ls -l "$OUT"
