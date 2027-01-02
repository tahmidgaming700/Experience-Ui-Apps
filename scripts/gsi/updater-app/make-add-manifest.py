#!/usr/bin/env python3
"""Write an add-phh-su.py style manifest that preinstalls an EarthOS system app (by default the
Harmony/EarthOS Updater, com.experience.updater) as a regular /system/app — or, with --priv-app,
as a /system/priv-app — in the pe12.1-su / pe13-su / EarthOS EROFS builds.

The APK is one-off / build-time signed (its bytes change every release build), so its SHA-256 is
NOT pinned in the repository: the build job signs (or downloads) the APK and this script computes
the hash now and writes it into the manifest make-erofs-system.py then adds. The APK goes in
/system/app (a normal system app) or /system/priv-app (a privileged app, e.g. the setup wizard),
with the standard u:object_r:system_file:s0 label the base's file_contexts already assigns to both
/system/app/* and /system/priv-app/*, so no SELinux policy fragment is required.

  # the Updater, unchanged (the pe13-su build):
  make-add-manifest.py --apk ExperienceUpdater.apk --out-dir "$WORK/updater"
  # an EarthOS app (the EarthOS ROM build):
  make-add-manifest.py --apk ExperienceSettings.apk --app-name ExperienceSettings \
      --app-id com.experience.settings --out "$WORK/apps/settings/add.json"
  make-add-manifest.py --apk ExperienceSetupWizard.apk --app-name ExperienceSetupWizard \
      --app-id com.experience.setupwizard --priv-app --out "$WORK/apps/setupwizard/add.json"

writes (for the default Updater case):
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
APP_ID = "com.experience.updater"
LABEL = "u:object_r:system_file:s0"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(apk, out_dir, out_file, app=APP, app_id=APP_ID, partition="app"):
    if not os.path.isfile(apk):
        sys.exit(f"--apk: no such file: {apk}")
    size = os.path.getsize(apk)
    if size <= 0:
        sys.exit(f"--apk: {apk} is empty")
    if partition not in ("app", "priv-app"):
        sys.exit(f"partition must be 'app' or 'priv-app', not {partition!r}")
    apk_rel = f"system/{partition}/{app}/{app}.apk"   # path inside the image (and the payload tree)
    digest = sha256_file(apk)
    payload_apk = os.path.join(out_dir, "payload", apk_rel)
    os.makedirs(os.path.dirname(payload_apk), exist_ok=True)
    shutil.copyfile(apk, payload_apk)
    manifest = {
        "comment": (f"Preinstalled EarthOS system app {app_id} at /system/{partition}/{app}. The "
                    "APK is build-time signed, so this SHA-256 is computed at build time, not "
                    "pinned in the repository."),
        "app": {"applicationId": app_id, "path": "/" + apk_rel},
        "dirs": [
            {"path": f"/system/{partition}/{app}", "mode": "0755", "uid": 0, "gid": 0, "selinux": LABEL},
        ],
        "files": [
            {"path": "/" + apk_rel, "payload": "payload/" + apk_rel, "sha256": digest,
             "size": size, "mode": "0644", "uid": 0, "gid": 0, "selinux": LABEL},
        ],
        "refuse_if_present": [f"/system/{partition}/{app}", "/" + apk_rel],
    }
    with open(out_file, "w") as f:
        json.dump(manifest, f, indent=2)
    return digest, size, apk_rel


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apk", required=True, help="the signed/downloaded APK to preinstall")
    ap.add_argument("--out-dir", help="where to write the manifest and payload/ (default updater case "
                    "writes updater-add.json here)")
    ap.add_argument("--out", help="explicit path of the manifest JSON (payload/ goes beside it). "
                    "Default: <out-dir>/updater-add.json")
    ap.add_argument("--app-name", default=APP, help="dir under /system/<partition> and the APK base "
                    "name (default ExperienceUpdater)")
    ap.add_argument("--app-id", default=APP_ID, help="applicationId (default com.experience.updater)")
    ap.add_argument("--priv-app", action="store_true", help="install into /system/priv-app (a privileged "
                    "app, e.g. the setup wizard) instead of /system/app")
    a = ap.parse_args()
    if not a.out and not a.out_dir:
        sys.exit("pass --out (the manifest path) or --out-dir")
    out_file = a.out or os.path.join(a.out_dir, "updater-add.json")
    out_dir = a.out_dir or os.path.dirname(os.path.abspath(out_file))
    os.makedirs(out_dir, exist_ok=True)
    partition = "priv-app" if a.priv_app else "app"
    digest, size, apk_rel = build_manifest(a.apk, out_dir, out_file, a.app_name, a.app_id, partition)
    print(f"{os.path.basename(out_file)}: /{apk_rel} {size} bytes, sha256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
