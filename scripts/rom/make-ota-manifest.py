#!/usr/bin/env python3
"""Write an Experience UI OTA manifest (schema 1) for one published build.

The manifest is what Experience Settings › System updates reads (see
apps/experience-suite/settings/.../update/UpdateManifest.kt). CI writes one per target
after publishing a release and uploads it to the permanent `ota` release, so devices
always find the newest build at a stable URL:

  https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/experience-ui-11-<target>.json

(target "tv" is the Android TV GSI: experience-ui-11-tv.json.)

Experience UI 2.0 (Android 12L) builds pass --android-version 12 --sdk 32 and are published as
experience-ui-12-<target>.json. The updater only accepts a manifest whose sdk equals the
device's API level, so 1.x devices never see 2.0 builds (2.0 needs a data wipe).

  make-ota-manifest.py --file <image or zip> --url <https download URL> \
      --repack-manifest repack-manifest.json --variant arm64_bgS --target gsi \
      [--changelog TEXT] [--boot-tested] --out experience-ui-11-gsi.json

Both the "stable" and "beta" channels point at the build (a final release is also the
newest beta).
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys

BUILD_NUMBER = re.compile(r"^EXP\d+\.\d+\.\d+\.\d{12}\.(user|userdebug|eng)$")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", required=True, help="the downloadable file (GSI .img.xz or device recovery .zip)")
    ap.add_argument("--url", required=True, help="direct HTTPS download URL of --file")
    ap.add_argument("--repack-manifest", required=True, help="repack-manifest.json of the build (has build_number)")
    ap.add_argument("--target", required=True, help="gsi, tv (Android TV GSI) or a device codename, e.g. chagalllte")
    ap.add_argument("--variant", required=True)
    ap.add_argument("--version", default="1.0.1")
    ap.add_argument("--display", default="Experience UI 1.0.1")
    ap.add_argument("--changelog", default="")
    ap.add_argument("--boot-tested", action="store_true", help="set only after a recorded boot on real hardware")
    ap.add_argument("--android-version", default="11", choices=["11", "12"],
                    help="Android version of the build (11 = 1.x, 12 = 2.0 on Pixel Experience 12.1)")
    ap.add_argument("--sdk", type=int, default=30, help="API level of the build (30, or 32 for Android 12L)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    if not a.url.startswith("https://"):
        sys.exit("--url must be HTTPS (the updater rejects anything else)")
    if os.path.basename(a.url.split("?")[0]) != os.path.basename(a.file):
        sys.exit(f"URL file name {os.path.basename(a.url)} != {os.path.basename(a.file)}")
    if {"11": 30, "12": 32}[a.android_version] != a.sdk:
        sys.exit(f"--android-version {a.android_version} does not go with --sdk {a.sdk}")
    named = re.match(r"^experience-ui-(\d+)-", os.path.basename(a.out))
    if named and named.group(1) != a.android_version:
        sys.exit(f"{os.path.basename(a.out)} is named for Android {named.group(1)}, not {a.android_version}")
    rm = json.load(open(a.repack_manifest))
    bn = rm.get("build_number", "")
    if not BUILD_NUMBER.match(bn):
        sys.exit(f"repack manifest has no valid build_number: {bn!r}")
    # A TV image (repack-tv-gsi.py writes variant "tv") must never be offered through a
    # phone manifest, nor a phone image through the TV one.
    if (rm.get("variant") == "tv") != (a.target == "tv"):
        sys.exit(f"repack manifest variant {rm.get('variant', '(phone)')!r} does not fit target {a.target!r}")
    build_id = rm.get("build_id") or bn.split(".")[3]
    date = datetime.datetime.strptime(build_id, "%Y%m%d%H%M").strftime("%Y-%m-%d")

    entry = {
        "version": a.version,
        "build_number": bn,
        "display": a.display,
        "date": date,
        "variant": a.variant,
        "url": a.url,
        "size": os.path.getsize(a.file),
        "sha256": sha256(a.file),
        "changelog": a.changelog or f"{a.display} ({bn})",
        "boot_tested": bool(a.boot_tested),
    }
    manifest = {
        "schema_version": 1,
        "product": "Experience UI",
        "android_version": a.android_version,
        "sdk": a.sdk,
        "target": a.target,
        "channels": {"stable": entry, "beta": dict(entry)},
    }
    with open(a.out, "w") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")
    print(f"{a.out}: {bn} -> {a.url} ({entry['size']} bytes, sha256 {entry['sha256'][:16]}...)")


if __name__ == "__main__":
    main()
