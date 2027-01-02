#!/usr/bin/env python3
"""Write the add-phh-su.py style manifest that lands the EarthOS default sounds in the EROFS image
(EarthOS 1.2 deep system layer):

  /system/product/media/audio/ringtones/Spark.ogg
  /system/product/media/audio/notifications/Glint.ogg
  /system/product/media/audio/alarms/Dawnrise.ogg

The OGGs are CI-synthesized (make-earthos-sounds.py + ffmpeg), ORIGINAL audio, so their SHA-256
pins are computed now, not stored in the repository. make-branding-props.py sets the matching
ro.config.ringtone / ro.config.notification_sound / ro.config.alarm_alert filenames.

make-erofs-system.py refuses a directory addition that already exists in the base, so this script
is BASE-AWARE: pass --base (the mounted base GSI) and only the audio directories the base does not
already have are declared. The sound files themselves are always new paths (refuse_if_present);
they never replace a base file.

  make-sounds-manifest.py --sounds-dir DIR --base /mnt/base --out-dir "$WORK/sounds-man"

DIR holds {ringtones,notifications,alarms}/*.ogg; writes <out-dir>/sounds-add.json + payload/.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys

LABEL = "u:object_r:system_file:s0"
AUDIO_DIR = "system/product/media/audio"
KINDS = ("ringtones", "notifications", "alarms")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sounds-dir", required=True, help=f"directory holding {'/'.join(KINDS)} subdirs of *.ogg")
    ap.add_argument("--base", required=True, help="the mounted base GSI root (to declare only missing dirs)")
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    if not os.path.isdir(os.path.join(a.base, "system")):
        sys.exit(f"--base {a.base}: not a mounted system image (no system/)")
    os.makedirs(a.out_dir, exist_ok=True)
    dirs, files = [], []
    # /system/product/media always exists in the base (the boot animation lives there); declare
    # audio/ and each kind/ only when the base does not already have the directory.
    for rel in [AUDIO_DIR] + [f"{AUDIO_DIR}/{k}" for k in KINDS]:
        if not os.path.isdir(os.path.join(a.base, rel)):
            dirs.append({"path": "/" + rel, "mode": "0755", "uid": 0, "gid": 0, "selinux": LABEL})
    n = 0
    for kind in KINDS:
        src_dir = os.path.join(a.sounds_dir, kind)
        oggs = sorted(f for f in os.listdir(src_dir)) if os.path.isdir(src_dir) else []
        oggs = [f for f in oggs if f.endswith(".ogg")]
        if not oggs:
            sys.exit(f"--sounds-dir: no .ogg files in {src_dir}")
        for name in oggs:
            src = os.path.join(src_dir, name)
            if os.path.getsize(src) <= 0:
                sys.exit(f"{src} is empty")
            rel = f"{AUDIO_DIR}/{kind}/{name}"
            if os.path.lexists(os.path.join(a.base, rel)):
                sys.exit(f"the base already has /{rel}; EarthOS sounds must be NEW files")
            dst = os.path.join(a.out_dir, "payload", rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
            files.append({"path": "/" + rel, "payload": "payload/" + rel, "sha256": sha256_file(src),
                          "size": os.path.getsize(src), "mode": "0644", "uid": 0, "gid": 0,
                          "selinux": LABEL})
            n += 1
    manifest = {
        "comment": ("EarthOS 1.2 default sounds: ORIGINAL CI-synthesized OGGs (make-earthos-sounds.py"
                    " + ffmpeg) in /system/product/media/audio/. SHA-256 pins computed at build time."),
        "files": files,
        "refuse_if_present": [f["path"] for f in files] + [d["path"] for d in dirs],
    }
    if dirs:
        manifest["dirs"] = dirs
    out = os.path.join(a.out_dir, "sounds-add.json")
    with open(out, "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"{out}: {n} sound(s), {len(dirs)} new audio dir(s)")


if __name__ == "__main__":
    main()
