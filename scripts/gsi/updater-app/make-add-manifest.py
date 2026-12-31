#!/usr/bin/env python3
"""Write an add-phh-su.py style manifest that preinstalls the Harmony/EarthOS Updater
(com.experience.updater) as a regular /system/app in the pe12.1-su / pe13-su EROFS builds.

The Updater APK is one-off signed (its bytes change every release build), so its SHA-256 is NOT
pinned in the repository: the su job downloads the published APK and this script computes the hash
now and writes it into the manifest make-erofs-system.py then adds. The APK goes in /system/app
(a normal system app — it gets root from the su binary at runtime, so no priv-app permission
allowlist is needed) with the standard u:object_r:system_file:s0 label the base's file_contexts
already assigns to /system/app/*, so no SELinux policy fragment is required.

  make-add-manifest.py --apk ExperienceUpdater.apk --out-dir "$WORK/updater"

writes:
  $WORK/updater/updater-add.json
  $WORK/updater/payload/system/app/ExperienceUpdater/ExperienceUpdater.apk  (a copy of the APK)

Pass the manifest to make-erofs-system.py as another --add-manifest (its payload defaults to the
manifest's own directory, so no --add-payload is needed):
  make-erofs-system.py build ... --add-manifest scripts/gsi/phh-su/manifest.json \
      --add-manifest "$WORK/updater/updater-add.json"
"""
import argparse
import hashlib
import json
import os
import shutil
import sys

APP = "ExperienceUpdater"                       # the dir under /system/app and the apk's base name
APK_REL = f"system/app/{APP}/{APP}.apk"         # path inside the image (and the payload tree)
LABEL = "u:object_r:system_file:s0"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(apk, out_dir):
    if not os.path.isfile(apk):
        sys.exit(f"--apk: no such file: {apk}")
    size = os.path.getsize(apk)
    if size <= 0:
        sys.exit(f"--apk: {apk} is empty")
    digest = sha256_file(apk)
    payload_apk = os.path.join(out_dir, "payload", APK_REL)
    os.makedirs(os.path.dirname(payload_apk), exist_ok=True)
    shutil.copyfile(apk, payload_apk)
    manifest = {
        "comment": ("Preinstalled Harmony/EarthOS Updater (com.experience.updater) for the su "
                    "builds. The APK is one-off signed, so this SHA-256 is computed at build time, "
                    "not pinned in the repository."),
        "app": {"applicationId": "com.experience.updater", "path": "/" + APK_REL},
        "dirs": [
            {"path": f"/system/app/{APP}", "mode": "0755", "uid": 0, "gid": 0, "selinux": LABEL},
        ],
        "files": [
            {"path": "/" + APK_REL, "payload": "payload/" + APK_REL, "sha256": digest,
             "size": size, "mode": "0644", "uid": 0, "gid": 0, "selinux": LABEL},
        ],
        "refuse_if_present": [f"/system/app/{APP}", "/" + APK_REL],
    }
    with open(os.path.join(out_dir, "updater-add.json"), "w") as f:
        json.dump(manifest, f, indent=2)
    return digest, size


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apk", required=True, help="the downloaded Updater APK to preinstall")
    ap.add_argument("--out-dir", required=True, help="where to write updater-add.json and payload/")
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    digest, size = build_manifest(a.apk, a.out_dir)
    print(f"updater-add.json: /{APK_REL} {size} bytes, sha256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
