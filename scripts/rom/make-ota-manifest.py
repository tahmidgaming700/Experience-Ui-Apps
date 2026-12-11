#!/usr/bin/env python3
"""Write an Experience UI OTA manifest (schema 1) for one published build.

The manifest is what Experience Settings › System updates reads (see
apps/experience-suite/settings/.../update/UpdateManifest.kt). CI writes one per target
after publishing a release and uploads it to the permanent `ota` release, so devices
always find the newest build at a stable URL:

  https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/experience-ui-11-<target>.json

(target "tv" is the Android TV GSI: experience-ui-11-tv.json.)

Experience UI 2.0 (Android 12L) builds pass --android-version 12 --sdk 32 and are published as
experience-ui-12-<target>.json. The updater only accepts a manifest whose root sdk equals the
device's API level.

To offer a 2.0 build to Experience UI 1.x devices (an upgrade that keeps data), write the
Android 11 manifest with --offer-on-android 11: the root keeps android_version "11" / sdk 30,
so Android 11 devices accept it, and each written channel records the build's own
"android_version" / "sdk" (12 / 32). Experience Settings 1.0.3 and older ignore these
per-channel fields (they only check the root sdk), so the changelog is the only 2.0 text those
devices show; 2.0's Settings uses them for the major-upgrade notice and the TWRP method, and
refuses a channel whose sdk is below the device's (no downgrades). --channels limits the
channels written (e.g. beta only), and --base-manifest keeps the other channels of the current
live manifest unchanged.
--recovery-zip FILE --recovery-zip-url URL adds the same build as a TWRP zip to each written
channel ("recovery_zip": {url, sha256, size}), which Experience Settings installs through TWRP.

  make-ota-manifest.py --file <image or zip> --url <https download URL> \
      --repack-manifest repack-manifest.json --variant arm64_bgS --target gsi \
      [--changelog TEXT] [--boot-tested] --out experience-ui-11-gsi.json

--pure-pe-build (opt-in, the JKM-LX2 personal pure Pixel Experience 12.1 build) accepts that
build's number, EXP2.1.0.<YYYYMMDDHHMM>.pe (it carries no Experience UI build type); every other
build keeps the EXP<x.y.z>.<id>.<user|userdebug|eng> rule.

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

SDK = {"11": 30, "12": 32}
BUILD_NUMBER = re.compile(r"^EXP\d+\.\d+\.\d+\.\d{12}\.(user|userdebug|eng)$")
PURE_PE_BUILD_NUMBER = re.compile(r"^EXP\d+\.\d+\.\d+\.\d{12}\.pe$")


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
    ap.add_argument("--offer-on-android", choices=["11"],
                    help="write the manifest read by devices on this (older) Android version, offering "
                         "this newer build to them (root android_version/sdk of that version, per-channel "
                         "android_version/sdk of the build)")
    ap.add_argument("--channels", default="stable,beta", help="channels to write (comma-separated; default stable,beta)")
    ap.add_argument("--base-manifest", help="current manifest whose other channels are kept unchanged")
    ap.add_argument("--recovery-zip", help="the same build as a TWRP-installable zip (adds recovery_zip)")
    ap.add_argument("--recovery-zip-url", help="HTTPS download URL of --recovery-zip")
    ap.add_argument("--pure-pe-build", action="store_true",
                    help="the build is the pure Pixel Experience personal build (build number EXP<x.y.z>.<id>.pe)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    if not a.url.startswith("https://"):
        sys.exit("--url must be HTTPS (the updater rejects anything else)")
    if os.path.basename(a.url.split("?")[0]) != os.path.basename(a.file):
        sys.exit(f"URL file name {os.path.basename(a.url)} != {os.path.basename(a.file)}")
    if SDK[a.android_version] != a.sdk:
        sys.exit(f"--android-version {a.android_version} does not go with --sdk {a.sdk}")
    root_android = a.offer_on_android or a.android_version
    if a.offer_on_android and SDK[a.offer_on_android] >= a.sdk:
        sys.exit(f"--offer-on-android {a.offer_on_android} needs a newer build (--sdk {a.sdk})")
    named = re.match(r"^experience-ui-(\d+)-", os.path.basename(a.out))
    if named and named.group(1) != root_android:
        sys.exit(f"{os.path.basename(a.out)} is named for Android {named.group(1)}, not {root_android}")
    channels = [c.strip() for c in a.channels.split(",") if c.strip()]
    if not channels or any(c not in ("stable", "beta") for c in channels):
        sys.exit(f"--channels must name stable and/or beta, not {a.channels!r}")
    if bool(a.recovery_zip) != bool(a.recovery_zip_url):
        sys.exit("--recovery-zip and --recovery-zip-url go together")
    if a.recovery_zip:
        if not a.recovery_zip_url.startswith("https://"):
            sys.exit("--recovery-zip-url must be HTTPS")
        if not a.recovery_zip.endswith(".zip"):
            sys.exit("--recovery-zip must be a .zip")
        if os.path.basename(a.recovery_zip_url.split("?")[0]) != os.path.basename(a.recovery_zip):
            sys.exit(f"recovery zip URL file name != {os.path.basename(a.recovery_zip)}")
    rm = json.load(open(a.repack_manifest))
    bn = rm.get("build_number", "")
    if not (PURE_PE_BUILD_NUMBER if a.pure_pe_build else BUILD_NUMBER).match(bn):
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
    if a.offer_on_android:
        # The offered build's own Android version (the root describes the devices reading this file).
        entry["android_version"] = a.android_version
        entry["sdk"] = a.sdk
    if a.recovery_zip:
        entry["recovery_zip"] = {"url": a.recovery_zip_url, "sha256": sha256(a.recovery_zip),
                                 "size": os.path.getsize(a.recovery_zip)}
    root = {
        "schema_version": 1,
        "product": "Experience UI",
        "android_version": root_android,
        "sdk": SDK[root_android],
        "target": a.target,
    }
    kept = {}
    if a.base_manifest:
        with open(a.base_manifest) as f:
            base = json.load(f)
        for k in ("schema_version", "android_version", "sdk", "target"):
            if base.get(k) != root[k]:
                sys.exit(f"--base-manifest {k} {base.get(k)!r} != {root[k]!r}")
        kept = {k: v for k, v in (base.get("channels") or {}).items() if k not in channels}
    elif channels != ["stable", "beta"] and "stable" not in channels:
        sys.exit("writing no stable channel needs --base-manifest (the live manifest to keep it from)")
    out_channels = {}
    for name in ("stable", "beta"):
        if name in channels:
            out_channels[name] = json.loads(json.dumps(entry))
        elif name in kept:
            out_channels[name] = kept.pop(name)
    out_channels.update(kept)
    manifest = dict(root, channels=out_channels)
    with open(a.out, "w") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")
    print(f"{a.out}: {bn} -> {a.url} ({entry['size']} bytes, sha256 {entry['sha256'][:16]}...)"
          + (f" [{','.join(channels)}]" if channels != ["stable", "beta"] else "")
          + (f" offered on Android {a.offer_on_android}" if a.offer_on_android else ""))


if __name__ == "__main__":
    main()
