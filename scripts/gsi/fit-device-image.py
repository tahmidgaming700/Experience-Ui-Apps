#!/usr/bin/env python3
"""Fit a published Experience UI GSI system image to one device's system partition.

The GSI image is shrunk to its contents plus a small reserve, but on a raw (unsparse)
image the build leaves it larger than some phones' system partitions: the Huawei Y9 2019
(JKM-LX2) has a 2,508,193,792-byte system partition and the 1.0.2 GSI is 3,270,725,632
bytes. Writing it there with dd fills the partition and leaves a cut-off filesystem.

This takes the already-built and verified GSI system.img (no apps are rebuilt) and:

  1. points ro.experience.updater.uri at the device's own OTA manifest, so the phone
     keeps receiving builds that fit it, and records ro.experience.device;
  2. checks the filesystem (e2fsck); with --dedup, shares identical data blocks again
     with ext4-dedup.c (the base GSI ships deduplicated; unsharing it to edit it costs
     ~700 MiB) and proves every path's content, type and mode are unchanged; then resizes
     it to exactly the partition size with resize2fs. When the contents do not fit, this
     script fails: an image that does not fit is never produced;
  3. requires --min-free-mb of free space left in the filesystem, checks it again
     (e2fsck -fn) and truncates the file to exactly the partition size;
  4. writes repack-manifest.json (the GSI's, plus the device fields and new size).

  fit-device-image.py --image system.img --gsi-manifest repack-manifest.json \
      --device jkm-lx2 --partition-bytes 2508193792 \
      --ota-manifest-url https://.../experience-ui-11-jkm-lx2.json --out OUT_DIR
"""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def load_repack():
    spec = importlib.util.spec_from_file_location("repack_gsi", os.path.join(HERE, "repack-gsi.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def log(msg):
    print(f"[fit] {msg}", flush=True)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_digest(image, tree):
    """{path: (kind, mode, sha256 or link target)} of every path in the image (as in repack-tv-gsi.py)."""
    shutil.rmtree(tree, ignore_errors=True)
    os.makedirs(tree)
    try:
        r = subprocess.run(["debugfs", "-R", f'rdump / "{tree}"', image], capture_output=True, text=True)
        if r.returncode != 0:
            sys.exit("debugfs rdump failed:\n" + r.stderr[-2000:])
        out = {}
        for root, dirs, files in os.walk(tree):
            for name in dirs + files:
                p = os.path.join(root, name)
                rel = os.path.relpath(p, tree)
                st = os.lstat(p)
                if os.path.islink(p):
                    out[rel] = ("l", st.st_mode, os.readlink(p))
                elif os.path.isdir(p):
                    out[rel] = ("d", st.st_mode, "")
                else:
                    out[rel] = ("f", st.st_mode, sha256_file(p))
        return out
    finally:
        shutil.rmtree(tree, ignore_errors=True)


def superblock(image):
    info = subprocess.run(["dumpe2fs", "-h", image], capture_output=True, text=True, check=True).stdout
    get = lambda k: re.search(rf"^{k}:\s+(.+)$", info, re.M).group(1).strip()
    return {"block_size": int(get("Block size")), "blocks": int(get("Block count")),
            "free": int(get("Free blocks")), "features": get("Filesystem features").split()}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--image", required=True, help="raw ext4 GSI system.img (not modified)")
    ap.add_argument("--gsi-manifest", required=True, help="repack-manifest.json of that GSI build")
    ap.add_argument("--device", required=True, help="device codename, e.g. jkm-lx2")
    ap.add_argument("--device-label", default="", help="human name, e.g. 'Huawei Y9 2019 (JKM-LX2)'")
    ap.add_argument("--partition-bytes", type=int, required=True, help="exact size of the device's system partition")
    ap.add_argument("--ota-manifest-url", required=True)
    ap.add_argument("--min-free-mb", type=int, default=16, help="free space the fitted filesystem must keep")
    ap.add_argument("--dedup", action="store_true",
                    help="re-deduplicate with ext4-dedup.c (needs libext2fs-dev); the result mounts read-only only")
    ap.add_argument("--cc", default=os.environ.get("CC", "cc"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    if not a.ota_manifest_url.startswith("https://") or not a.ota_manifest_url.endswith(f"experience-ui-11-{a.device}.json"):
        sys.exit(f"OTA manifest URL must be https://.../experience-ui-11-{a.device}.json")
    for tool in ("debugfs", "e2fsck", "resize2fs", "dumpe2fs"):
        if not shutil.which(tool):
            sys.exit(f"missing tool: {tool} (e2fsprogs)")
    gsi = json.load(open(a.gsi_manifest))
    os.makedirs(a.out, exist_ok=True)
    image = os.path.join(a.out, "system.img")
    work = tempfile.mkdtemp(prefix="fit-", dir=a.out)
    rp = load_repack()
    dedup_tool = None
    if a.dedup:
        dedup_tool = os.path.join(work, "ext4-dedup")
        r = subprocess.run([a.cc, "-O2", "-Wall", "-o", dedup_tool, os.path.join(HERE, "ext4-dedup.c"),
                            "-lext2fs", "-lcom_err"], capture_output=True, text=True)
        if r.returncode != 0:
            sys.exit("could not build scripts/gsi/ext4-dedup.c (install libext2fs-dev):\n" + r.stderr[-2000:])
    try:
        log(f"copying {a.image} ({os.path.getsize(a.image)} bytes)")
        shutil.copyfile(a.image, image)
        sb = superblock(image)
        bs = sb["block_size"]
        if "shared_blocks" in sb["features"]:
            sys.exit("image uses shared_blocks; expected the unshared GSI produced by repack-gsi.py")
        if a.partition_bytes % bs:
            sys.exit(f"partition size {a.partition_bytes} is not a multiple of the block size {bs}")
        target_blocks = a.partition_bytes // bs
        used = sb["blocks"] - sb["free"]
        log(f"GSI filesystem: {sb['blocks']} blocks, {used} used ({used * bs / 2**20:.0f} MiB); "
            f"partition: {target_blocks} blocks ({a.partition_bytes / 2**20:.0f} MiB)")

        # --- properties: this device's OTA manifest ---
        fs = rp.Fs(image, work)
        prop = "/system/build.prop"
        local = os.path.join(work, "build.prop")
        subprocess.run(["debugfs", "-R", f'dump "{prop}" "{local}"', image], check=True, capture_output=True)
        text = open(local).read()
        old = re.findall(r"^ro\.experience\.updater\.uri=.*$", text, re.M)
        if len(old) != 1:
            sys.exit(f"expected one ro.experience.updater.uri in {prop}, found {len(old)}")
        if "ro.experience.device=" in text:
            sys.exit(f"{prop} already has ro.experience.device; start from the GSI image")
        text = text.replace(old[0], f"ro.experience.updater.uri={a.ota_manifest_url}")
        text = text.rstrip("\n") + f"\nro.experience.device={a.device}\n"
        open(local, "w").write(text)
        tmp_name = prop + ".experience-new"
        fs.write(local, tmp_name, prop)
        fs.cmds += [f'rm "{prop}"', f'ln "{tmp_name}" "{prop}"', f'unlink "{tmp_name}"']
        fs.commit()
        log(f"ro.experience.updater.uri -> {a.ota_manifest_url}")

        # --- check and resize to the partition ---
        r = subprocess.run(["e2fsck", "-fy", image], capture_output=True, text=True)
        if r.returncode not in (0, 1):
            sys.exit("e2fsck found errors after editing:\n" + r.stdout[-3000:])
        dedup = {"enabled": False}
        if dedup_tool:
            subprocess.run(["resize2fs", "-M", image], check=True, capture_output=True)
            before = tree_digest(image, os.path.join(work, "tree-before"))
            r = subprocess.run([dedup_tool, image], capture_output=True, text=True)
            if r.returncode != 0:
                sys.exit("ext4-dedup failed:\n" + r.stderr[-2000:])
            log("dedup: " + r.stdout.strip())
            dedup = {"enabled": True, "tool": "scripts/gsi/ext4-dedup.c", "summary": r.stdout.strip()}
            # shared blocks but not yet the feature: resize2fs only remaps block numbers
            subprocess.run(["resize2fs", "-f", "-M", image], check=True, capture_output=True)
        cur = superblock(image)["blocks"]
        if cur > target_blocks:
            r = subprocess.run(["resize2fs", "-f" if dedup_tool else "-p", image, str(target_blocks)],
                               capture_output=True, text=True)
            if r.returncode != 0:
                sys.exit(f"the filesystem does not fit the {a.device} system partition "
                         f"({a.partition_bytes} bytes):\n{r.stdout}{r.stderr}")
            with open(image, "r+b") as f:
                f.truncate(target_blocks * bs)
        else:
            with open(image, "r+b") as f:
                f.truncate(target_blocks * bs)
            subprocess.run(["resize2fs"] + (["-f"] if dedup_tool else []) + [image, str(target_blocks)],
                           check=True, capture_output=True)
        if dedup_tool:
            r = subprocess.run([dedup_tool, "--mark", image], capture_output=True, text=True)
            if r.returncode != 0:
                sys.exit("ext4-dedup --mark failed:\n" + r.stderr[-2000:])
            after = tree_digest(image, os.path.join(work, "tree-after"))
            if after != before:
                diff = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
                sys.exit("deduplication changed file contents or metadata:\n  " + "\n  ".join(diff[:20]))
            dedup["files_compared"] = len(after)
            log(f"dedup verified: {len(after)} paths have identical content, type and mode before and after")
        r = subprocess.run(["e2fsck", "-fn", image], capture_output=True, text=True)
        if r.returncode != 0:
            sys.exit("filesystem not clean after resizing:\n" + r.stdout[-3000:])
        sb = superblock(image)
        size = os.path.getsize(image)
        free_mb = sb["free"] * bs / 2**20
        if size != a.partition_bytes or sb["blocks"] != target_blocks:
            sys.exit(f"fitted image is {size} bytes / {sb['blocks']} blocks, expected {a.partition_bytes}")
        if free_mb < a.min_free_mb:
            sys.exit(f"only {free_mb:.1f} MiB would be free on {a.device} (need {a.min_free_mb} MiB)")
        log(f"fitted: {size} bytes, {free_mb:.0f} MiB free")

        manifest = dict(gsi)
        manifest.update({
            "device": a.device,
            "device_label": a.device_label,
            "derived_from_gsi_image_bytes": gsi.get("image_bytes"),
            "partition_bytes": a.partition_bytes,
            "image_bytes": size,
            "image_sha256": sha256_file(image),
            "deduplication": dedup,
            "free_bytes": sb["free"] * bs,
            "ota_manifest_url": a.ota_manifest_url,
        })
        with open(os.path.join(a.out, "repack-manifest.json"), "w") as f:
            json.dump(manifest, f, indent=2)
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
