#!/usr/bin/env python3
"""Assemble the Altura OS release assets and notes (publish job of .github/workflows/altura-os.yml).

    release_assets.py --repo . --iso-dir <image job output> --kernel-dir <kernel job output>
        --boot-test-dir <boot test output> --kernel-tarball <linux-x.y.z.tar.xz>
        --out <asset dir> --notes-out <notes.md>

- refuses to run unless boot-test.json says "pass"
- ISO: copied as is if it is smaller than 2 GiB (GitHub's asset limit), otherwise split into
  AlturaOS-<v>-x86_64.iso.part00, .part01, ... with JOIN-ISO.txt (how to join and check it)
- package manifest, sources note, kernel config, kernel-build.json, kernel-source.txt, the
  pristine kernel.org tarball (GPL source), the linux-headers .deb (for DKMS modules) when the
  kernel dir has one, boot-test.json/.md, the boot test screenshots and serial logs
- with --debian-src-dir: the Debian source packages of the image (debian_sources.sh output:
  AlturaOS-<v>-x86_64.debian-sources.partNN.tar and .debian-sources.txt), moved, not copied
- with --waydroid-src-dir: the Waydroid upstream source tarballs
- AlturaOS-<v>-sources.tar.xz: altura/, scripts/altura/, tests/altura/, the workflow and the
  publish helper, and a LICENSE/COPYING file at the top of the repository if there is one
  (no build outputs)
- NOTICE.txt (altura/iso/NOTICE.txt)
- SHA256SUMS over every asset
- notes: docs/releases/altura-os-<v>.md with its "> BOOT_TEST_RESULT" line replaced by
  "> " + the boot test's one-sentence result, plus the boot test summary
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import tarfile

ASSET_LIMIT = 2 * 1024 ** 3 - 1    # GitHub release assets must be smaller than 2 GiB
LIMIT = ASSET_LIMIT                 # an ISO larger than this is split
PART = 1900 * 1024 ** 2             # part size when splitting
SRC_DIRS = ("altura", "scripts/altura", "tests/altura")
SRC_FILES = (".github/workflows/altura-os.yml", "scripts/ci/publish-assets-addonly.sh")
SRC_OPTIONAL = ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING")
SRC_EXCLUDE_DIRS = {"__pycache__", "build", ".pytest_cache"}
SRC_EXCLUDE_EXT = (".pyc", ".o", ".deb", ".iso", ".squashfs")


def rd(path, mode="r"):
    with open(path, mode) as f:
        return f.read()


def wr(path, data):
    with open(path, "wb" if isinstance(data, bytes) else "w") as f:
        f.write(data)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sources_tarball(repo, dest, mtime):
    """Deterministic tar.xz of our own source (sorted names, fixed owner and mtime)."""
    files = []
    for top in SRC_DIRS:
        for d, dirs, names in os.walk(os.path.join(repo, top)):
            dirs[:] = sorted(x for x in dirs if x not in SRC_EXCLUDE_DIRS)
            for n in sorted(names):
                if not n.endswith(SRC_EXCLUDE_EXT):
                    files.append(os.path.relpath(os.path.join(d, n), repo))
    files += [f for f in SRC_FILES if os.path.isfile(os.path.join(repo, f))]
    files += [f for f in SRC_OPTIONAL if os.path.isfile(os.path.join(repo, f))]
    prefix = os.path.basename(dest).replace(".tar.xz", "")
    with tarfile.open(dest, "w:xz", format=tarfile.PAX_FORMAT) as tar:
        for rel in sorted(files):
            full = os.path.join(repo, rel)
            ti = tar.gettarinfo(full, arcname=f"{prefix}/{rel}")
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = "root"
            ti.mtime = mtime
            ti.mode = 0o755 if os.access(full, os.X_OK) else 0o644
            if ti.isfile():
                with open(full, "rb") as f:
                    tar.addfile(ti, f)
            elif ti.issym():
                tar.addfile(ti)
    return len(files)


def split_iso(iso, out):
    name = os.path.basename(iso)
    parts = []
    with open(iso, "rb") as f:
        i = 0
        while True:
            chunk = f.read(PART)
            if not chunk:
                break
            p = os.path.join(out, f"{name}.part{i:02d}")
            with open(p, "wb") as o:
                o.write(chunk)
            parts.append(os.path.basename(p))
            i += 1
    full = sha256(iso)
    with open(os.path.join(out, "JOIN-ISO.txt"), "w") as f:
        f.write(f"{name} is larger than GitHub's 2 GiB asset limit, so it is split into "
                f"{len(parts)} parts.\n\nJoin them (Linux and other Unix-like systems):\n"
                f"  cat {' '.join(parts)} > {name}\n"
                f"Windows (Command Prompt):\n"
                f"  copy /b {'+'.join(parts)} {name}\n\n"
                f"Then check it: sha256 of {name} must be\n  {full}\n")
    return parts, full


def replace_result(notes, sentence):
    lines = notes.splitlines()
    hit = [i for i, l in enumerate(lines) if l.strip() == "> BOOT_TEST_RESULT"]
    if len(hit) != 1:
        raise SystemExit("release notes must contain exactly one line '> BOOT_TEST_RESULT'")
    lines[hit[0]] = "> " + sentence
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", required=True)
    ap.add_argument("--iso-dir", required=True)
    ap.add_argument("--kernel-dir", required=True)
    ap.add_argument("--boot-test-dir", required=True)
    ap.add_argument("--kernel-tarball", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--notes-out", required=True)
    ap.add_argument("--waydroid-src-dir", default=None)
    ap.add_argument("--debian-src-dir", default=None)
    ap.add_argument("--run-url", default="")
    a = ap.parse_args(argv)

    version = rd(os.path.join(a.repo, "altura/VERSION")).strip()
    name = f"AlturaOS-{version}-x86_64"
    os.makedirs(a.out, exist_ok=True)

    bt = json.loads(rd(os.path.join(a.boot_test_dir, "boot-test.json")))
    if bt.get("result") != "pass":
        raise SystemExit("boot test did not pass; refusing to assemble a release")

    iso = os.path.join(a.iso_dir, f"{name}.iso")
    if os.path.getsize(iso) > LIMIT:
        parts, full = split_iso(iso, a.out)
        print(f"ISO split into {len(parts)} parts (sha256 {full})")
    else:
        shutil.copy(iso, a.out)
    for f in (f"{name}.packages.txt", f"{name}.sources.txt", f"{name}.iso.json"):
        shutil.copy(os.path.join(a.iso_dir, f), a.out)

    kfiles = [f for f in os.listdir(a.kernel_dir)
              if f.startswith("config-") or f in ("kernel-build.json", "kernel-source.txt")]
    if len(kfiles) != 3:
        raise SystemExit(f"kernel dir lacks config/kernel-build.json/kernel-source.txt: {kfiles}")
    for f in kfiles:
        shutil.copy(os.path.join(a.kernel_dir, f), a.out)
    for f in sorted(os.listdir(a.kernel_dir)):
        if f.startswith("linux-headers-") and f.endswith(".deb"):
            shutil.copy(os.path.join(a.kernel_dir, f), a.out)
    shutil.copy(a.kernel_tarball, a.out)

    if a.debian_src_dir:
        dsrc = sorted(os.listdir(a.debian_src_dir))
        if f"{name}.debian-sources.txt" not in dsrc or not any(".debian-sources.part" in f for f in dsrc):
            raise SystemExit(f"{a.debian_src_dir} lacks the debian_sources.sh output")
        for f in dsrc:
            shutil.move(os.path.join(a.debian_src_dir, f), os.path.join(a.out, f))
    if a.waydroid_src_dir:
        wsrc = sorted(os.listdir(a.waydroid_src_dir))
        if not wsrc:
            raise SystemExit(f"{a.waydroid_src_dir} is empty")
        for f in wsrc:
            shutil.copy(os.path.join(a.waydroid_src_dir, f), a.out)

    for f in ("boot-test.json", "boot-test.md"):
        shutil.copy(os.path.join(a.boot_test_dir, f), a.out)
    for run in bt["runs"]:
        for s in run["screenshots"]:
            shutil.copy(os.path.join(a.boot_test_dir, s["file"]),
                        os.path.join(a.out, "boot-test-" + s["file"]))
        log = run.get("serial_log")
        if log and os.path.exists(os.path.join(a.boot_test_dir, log)):
            shutil.copy(os.path.join(a.boot_test_dir, log), os.path.join(a.out, "boot-test-" + log))

    mtime = int(os.environ.get("SOURCE_DATE_EPOCH", "0") or 0)
    n = sources_tarball(a.repo, os.path.join(a.out, f"AlturaOS-{version}-sources.tar.xz"), mtime)
    print(f"sources tarball: {n} files")
    shutil.copy(os.path.join(a.repo, "altura/iso/NOTICE.txt"), os.path.join(a.out, "NOTICE.txt"))

    with open(os.path.join(a.out, "SHA256SUMS"), "w") as f:
        for fn in sorted(os.listdir(a.out)):
            if fn != "SHA256SUMS":
                f.write(f"{sha256(os.path.join(a.out, fn))}  {fn}\n")

    notes_src = os.path.join(a.repo, f"docs/releases/altura-os-{version}.md")
    sentence = bt["sentence"] + (f" Run: {a.run_url}" if a.run_url else "")
    text = replace_result(rd(notes_src), sentence)
    text += "\n## Boot test of this build (QEMU)\n\n" + rd(os.path.join(a.boot_test_dir, "boot-test.md"))
    with open(a.notes_out, "w") as f:
        f.write(text)

    big = [fn for fn in os.listdir(a.out) if os.path.getsize(os.path.join(a.out, fn)) > ASSET_LIMIT]
    if big:
        raise SystemExit(f"assets of 2 GiB or more: {big}")
    for fn in sorted(os.listdir(a.out)):
        print(f"{os.path.getsize(os.path.join(a.out, fn)):>12}  {fn}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
