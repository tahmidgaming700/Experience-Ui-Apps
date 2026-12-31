#!/usr/bin/env python3
"""Write an add-phh-su.py style manifest that installs the EarthOS boot animation into the
pe12.1-su / pe13-su EROFS builds at /system/product/media/bootanimation.zip.

Android loads the boot animation from PRODUCT (/product/media) before SYSTEM (/system/media), so
placing ours under product makes it win over the base GSI's animation WITHOUT replacing a file
in place (make-erofs additions are add-only; it can't overwrite). If the base already ships a
bootanimation at /system/product/media/bootanimation.zip, check_base_for_additions refuses it via
refuse_if_present and the build fails loudly - that is the signal the base keeps its animation on
product and a make-erofs replace option would be needed.

  make-bootanim-manifest.py --zip bootanimation.zip --out-dir "$WORK/bootanim"

writes:
  $WORK/bootanim/bootanim-add.json
  $WORK/bootanim/payload/system/product/media/bootanimation.zip  (a copy)

The /system/product/media directory is expected to exist in the base (GSIs with a product
partition carry wallpapers/media there); only the file is added, not the directory.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys

REL = "system/product/media/bootanimation.zip"
LABEL = "u:object_r:system_file:s0"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(zip_path, out_dir):
    if not os.path.isfile(zip_path):
        sys.exit(f"--zip: no such file: {zip_path}")
    size = os.path.getsize(zip_path)
    if size <= 0:
        sys.exit(f"--zip: {zip_path} is empty")
    digest = sha256_file(zip_path)
    payload = os.path.join(out_dir, "payload", REL)
    os.makedirs(os.path.dirname(payload), exist_ok=True)
    shutil.copyfile(zip_path, payload)
    manifest = {
        "comment": ("EarthOS boot animation for the su builds, at /system/product/media so it "
                    "wins over a base animation on /system/media. Generated at build time."),
        "files": [
            {"path": "/" + REL, "payload": "payload/" + REL, "sha256": digest,
             "size": size, "mode": "0644", "uid": 0, "gid": 0, "selinux": LABEL},
        ],
        "refuse_if_present": ["/" + REL],
    }
    with open(os.path.join(out_dir, "bootanim-add.json"), "w") as f:
        json.dump(manifest, f, indent=2)
    return digest, size


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", required=True)
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    digest, size = build_manifest(a.zip, a.out_dir)
    print(f"bootanim-add.json: {size} bytes, sha256 {digest}")


if __name__ == "__main__":
    main()
