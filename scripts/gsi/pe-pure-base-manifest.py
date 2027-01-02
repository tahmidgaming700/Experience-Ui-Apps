#!/usr/bin/env python3
"""Describe an unmodified Pixel Experience base image for the pure JKM-LX2 builds.

The JKM-LX2 personal build ("pe12-pure") is ponces' Pixel Experience 12.1 slim GSI as released,
with nothing from Experience UI added: no Experience apps (not even Experience Settings), no
overlays, boot animation, sounds or ro.experience.* properties, and no phh-su. Only what the
phone's system partition needs is removed (scripts/gsi/devices/jkm-lx2/remove-pe-pure.txt, by
fit-device-image.py --pure-base).

fit-device-image.py takes the source build's repack-manifest.json (--gsi-manifest). A pure base
has none, so this writes the equivalent from the raw base image itself (read with debugfs,
read-only): the base's fingerprint, security patch level and Android version, the SHA-256 of
the downloaded base file, and a build number for the OTA manifest. The build number must sort
above every Experience UI 2.0 build (EXP2.0.0.<id>.userdebug), because the updater compares
build numbers as strings: EXP2.1.0.<id>.pe.

  pe-pure-base-manifest.py --image pe.img --base-file PixelExperience_...img.xz \
      --base-sha256 <sha256 of --base-file> --build-id 202612111700 --out base-manifest.json

--profile pe13-pure (opt-in; the default stays pe12-pure) describes ponces' Pixel Experience 13
slim GSI (v2023.09.14) for the JKM-LX2 Pixel Experience 13 build
(.github/workflows/jkm-lx2-personal-pe13.yml): Android 13 / SDK 33 is required instead of 12L /
SDK 32, and the build number is PE13.<build id> (the Pixel Experience updater manifest
pixel-experience-jkm-lx2.json, not the Experience UI manifests).

--profile pixelos14-pure (opt-in) describes MisterZtr's PixelOS 14 slim GSI (PixelOS_gsi
v2024.08.24) for the JKM-LX2 PixelOS 14 build (.github/workflows/jkm-lx2-personal-pixelos14.yml):
Android 14 / SDK 34, build number PX14.<build id>, edition "PixelOS (pure)".

--profile pixelos14-su (opt-in) is the same base for the su variant of that build (workflow input
su; scripts/gsi/make-erofs-system.py --add-manifest scripts/gsi/phh-su/manifest.json adds phh su):
build number PX14S.<build id> (sorts above every PX14.<id>, so a later plain build is never
written over it by mistake: make-pe-manifest.py refuses an older build number in the same channel),
edition "PixelOS (phh su)", and the record says that phh su is added.
"""
import argparse
import json
import os
import re
import subprocess
import sys

PROFILE = "pe12-pure"
VERSION = "2.1"
BUILD_PREFIX = "EXP2.1.0"
# Per profile: required Android release / SDK, version, build number pattern, default label.
PROFILES = {
    "pe12-pure": {"release": "12", "sdk": "32", "version": VERSION, "build_number": BUILD_PREFIX + ".{id}.pe",
                  "label": "ponces' Pixel Experience 12.1 slim GSI (treble_build_pe v416, arm64 A/B, 2022-11-17), "
                           "unmodified", "what": "Android 12L (SDK 32)"},
    "pe13-pure": {"release": "13", "sdk": "33", "version": "13", "build_number": "PE13.{id}",
                  "label": "ponces' Pixel Experience 13 slim GSI (treble_build_pe v2023.09.14, arm64 A/B, "
                           "2023-09-14), unmodified", "what": "Android 13 (SDK 33)"},
    # EarthOS: the same PixelExperience 13 slim GSI base at its LOWEST security patch (unchanged),
    # with the EarthOS app suite (settings+folded updater, setup wizard, intelligence, face unlock),
    # phh su and the EarthOS Intelligence spark boot animation added. Separate build-number prefix
    # (EOS13) so it is a distinct manifest entry offered alongside the pure/pe13-su builds.
    "earthos13": {"release": "13", "sdk": "33", "version": "EarthOS", "build_number": "EOS13.{id}",
                  "label": "ponces' Pixel Experience 13 slim GSI (treble_build_pe v2023.09.14, arm64 A/B, "
                           "2023-09-14) rebuilt as EarthOS (app suite + phh su + spark boot animation "
                           "added; security patch unchanged, lowest)", "what": "Android 13 (SDK 33)",
                  "edition": "EarthOS"},
    "pixelos14-pure": {"release": "14", "sdk": "34", "version": "14", "build_number": "PX14.{id}",
                       "label": "MisterZtr's PixelOS 14 slim GSI (PixelOS_gsi v2024.08.24, treble_arm64_bN_slim, "
                                "2024-08-24), unmodified", "what": "Android 14 (SDK 34)",
                       "edition": "PixelOS (pure)"},
    "pixelos14-su": {"release": "14", "sdk": "34", "version": "14", "build_number": "PX14S.{id}",
                     "label": "MisterZtr's PixelOS 14 slim GSI (PixelOS_gsi v2024.08.24, treble_arm64_bN_slim, "
                              "2024-08-24), unmodified except phh su added (scripts/gsi/phh-su)",
                     "what": "Android 14 (SDK 34)", "edition": "PixelOS (phh su)",
                     "components": "phh su only (scripts/gsi/phh-su: /system/bin/phh-su, /system/xbin/su, "
                                   "/system/etc/init/su.rc, the Superuser app); no Experience apps, overlays, "
                                   "boot animation, sounds or properties; only removals to fit the partition"},
}
PROP_FILES = ("/system/build.prop", "/system/system_ext/etc/build.prop", "/system/product/etc/build.prop")


def parse_props(text):
    props = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            props[k] = v  # later definitions win, like init
    return props


def cat(image, path):
    r = subprocess.run(["debugfs", "-R", f'cat "{path}"', image], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--image", required=True, help="the raw base system image (read only)")
    ap.add_argument("--base-file", required=True, help="name of the downloaded base file (e.g. the .img.xz)")
    ap.add_argument("--base-sha256", required=True, help="SHA-256 of --base-file as verified after download")
    ap.add_argument("--profile", choices=sorted(PROFILES), default=PROFILE,
                    help="pe12-pure (default): Pixel Experience 12.1; pe13-pure: Pixel Experience 13; "
                         "pixelos14-pure: PixelOS 14; pixelos14-su: PixelOS 14 with phh su")
    ap.add_argument("--base-label", help="description of the base (default: the profile's)")
    ap.add_argument("--build-id", required=True, help="UTC timestamp YYYYMMDDHHMM")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if not re.fullmatch(r"\d{12}", a.build_id):
        sys.exit("--build-id must be a UTC timestamp YYYYMMDDHHMM")
    if not re.fullmatch(r"[0-9a-f]{64}", a.base_sha256):
        sys.exit("--base-sha256 must be 64 lower-case hex digits")

    prof = PROFILES[a.profile]
    props = {}
    for p in PROP_FILES:
        props.update(parse_props(cat(a.image, p)))
    if props.get("ro.build.version.sdk") != prof["sdk"] or props.get("ro.build.version.release") != prof["release"]:
        sys.exit(f"not an {prof['what']} image: sdk {props.get('ro.build.version.sdk')!r}")
    exp = sorted(k for k in props if k.startswith("ro.experience."))
    if exp:
        sys.exit("the base image already has Experience properties (" + ", ".join(exp[:5]) + "); "
                 "start from the upstream Pixel Experience image")
    fp = props.get("ro.build.fingerprint") or props.get("ro.system.build.fingerprint", "")
    patch = props.get("ro.build.version.security_patch", "")
    if not fp or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", patch):
        sys.exit("the base image has no fingerprint or security patch level")

    manifest = {
        "build_number": prof["build_number"].format(id=a.build_id),
        "build_id": a.build_id,
        "edition": prof.get("edition", "Pixel Experience (pure)"),
        "base_image": os.path.basename(a.base_file),
        "base_image_sha256": a.base_sha256,
        "base_description": a.base_label or prof["label"],
        "removed": [],
        "installed_apps": {},
        "overlays": [],
        "image_bytes": os.path.getsize(a.image),
        "profile": a.profile,
        "version": prof["version"],
        "android_version": props.get("ro.build.version.release", ""),
        "sdk": int(props["ro.build.version.sdk"]),
        "base_fingerprint": fp,
        "security_patch": patch,
        "base_build_type": props.get("ro.build.type", ""),
        "experience_components": prof.get("components") or "none: no Experience apps, overlays, boot animation, "
                                 "sounds, properties or phh-su; only removals to fit the partition",
        "privapp_permissions": None,
    }
    with open(a.out, "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"{a.out}: {manifest['build_number']} ({fp}, patch {patch})")


if __name__ == "__main__":
    main()
