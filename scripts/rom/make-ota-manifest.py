#!/usr/bin/env python3
"""Write an Experience UI OTA manifest (schema 1) for one published build.

The manifest is what Experience Settings › System updates reads (see
apps/experience-suite/settings/.../update/UpdateManifest.kt). CI writes one per target
after publishing a release and uploads it to the permanent `ota` release, so devices
always find the newest build at a stable URL:

  https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/experience-ui-11-<target>.json

(target "tv" is the Android TV GSI: experience-ui-11-tv.json.)

  make-ota-manifest.py --file <image or zip> --url <https download URL> \
      --repack-manifest repack-manifest.json --variant arm64_bgS --target gsi \
      [--changelog TEXT] [--boot-tested] --out experience-ui-11-gsi.json

Both the "stable" and "beta" channels point at the build (a final release is also the
newest beta).

Optionally a channel also offers a small update package for devices on one exact older
build (backwards compatible: updaters that do not know "update" ignore it and keep using
the full file):

      --update-file ExperienceUI-1.0.2-update-from-1.0.1-gsi.zip --update-url <https URL> \
      --update-from-build EXP1.0.1.202612041906.userdebug [--update-kind twrp-file-update]

  "update": {"from_build": ..., "url": ..., "size": ..., "sha256": ..., "kind": ...}
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys

BUILD_NUMBER = re.compile(r"^EXP\d+\.\d+\.\d+\.\d{12}\.(user|userdebug|eng)$")
# Update package kinds the on-device updater knows how to explain (UpdateLogic.installSteps).
UPDATE_KINDS = ("twrp-file-update",)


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
    ap.add_argument("--version", help="default: taken from the build number (EXP<version>.<id>.<type>)")
    ap.add_argument("--display", help="default: Experience UI <version>")
    ap.add_argument("--changelog", default="")
    ap.add_argument("--boot-tested", action="store_true", help="set only after a recorded boot on real hardware")
    ap.add_argument("--update-file", help="small update package for --update-from-build (optional)")
    ap.add_argument("--update-url", help="direct HTTPS download URL of --update-file")
    ap.add_argument("--update-from-build", help="the exact build number the update package applies to")
    ap.add_argument("--update-kind", default="twrp-file-update", choices=UPDATE_KINDS)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    update_args = (a.update_file, a.update_url, a.update_from_build)
    if any(update_args) and not all(update_args):
        sys.exit("--update-file, --update-url and --update-from-build go together")

    if not a.url.startswith("https://"):
        sys.exit("--url must be HTTPS (the updater rejects anything else)")
    if os.path.basename(a.url.split("?")[0]) != os.path.basename(a.file):
        sys.exit(f"URL file name {os.path.basename(a.url)} != {os.path.basename(a.file)}")
    rm = json.load(open(a.repack_manifest))
    bn = rm.get("build_number", "")
    if not BUILD_NUMBER.match(bn):
        sys.exit(f"repack manifest has no valid build_number: {bn!r}")
    # A TV image (repack-tv-gsi.py writes variant "tv") must never be offered through a
    # phone manifest, nor a phone image through the TV one.
    if (rm.get("variant") == "tv") != (a.target == "tv"):
        sys.exit(f"repack manifest variant {rm.get('variant', '(phone)')!r} does not fit target {a.target!r}")
    build_id = rm.get("build_id") or bn.split(".")[3]
    version = a.version or ".".join(bn[3:].split(".")[:3])
    display = a.display or f"Experience UI {version}"
    date = datetime.datetime.strptime(build_id, "%Y%m%d%H%M").strftime("%Y-%m-%d")

    entry = {
        "version": version,
        "build_number": bn,
        "display": display,
        "date": date,
        "variant": a.variant,
        "url": a.url,
        "size": os.path.getsize(a.file),
        "sha256": sha256(a.file),
        "changelog": a.changelog or f"{display} ({bn})",
        "boot_tested": bool(a.boot_tested),
    }
    if a.update_file:
        if not a.update_url.startswith("https://"):
            sys.exit("--update-url must be HTTPS (the updater rejects anything else)")
        if os.path.basename(a.update_url.split("?")[0]) != os.path.basename(a.update_file):
            sys.exit(f"update URL file name {os.path.basename(a.update_url)} != {os.path.basename(a.update_file)}")
        if not BUILD_NUMBER.match(a.update_from_build):
            sys.exit(f"--update-from-build is not a build number: {a.update_from_build!r}")
        if not a.update_from_build < bn:
            sys.exit(f"--update-from-build {a.update_from_build} is not older than {bn}")
        usize = os.path.getsize(a.update_file)
        if usize >= entry["size"]:
            sys.exit(f"the update package ({usize} bytes) is not smaller than the full file ({entry['size']} bytes)")
        entry["update"] = {
            "from_build": a.update_from_build,
            "url": a.update_url,
            "size": usize,
            "sha256": sha256(a.update_file),
            "kind": a.update_kind,
        }
    manifest = {
        "schema_version": 1,
        "product": "Experience UI",
        "android_version": "11",
        "sdk": 30,
        "target": a.target,
        "channels": {"stable": entry, "beta": dict(entry)},
    }
    with open(a.out, "w") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")
    print(f"{a.out}: {bn} -> {a.url} ({entry['size']} bytes, sha256 {entry['sha256'][:16]}...)")
    if "update" in entry:
        u = entry["update"]
        print(f"{a.out}: update from {u['from_build']} -> {u['url']} ({u['size']} bytes, sha256 {u['sha256'][:16]}...)")


if __name__ == "__main__":
    main()
