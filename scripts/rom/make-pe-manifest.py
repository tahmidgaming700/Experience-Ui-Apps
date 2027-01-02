#!/usr/bin/env python3
"""Add or replace one build in the Pixel Experience OTA manifest of the JKM-LX2 (schema 2).

The manifest, pixel-experience-jkm-lx2.json on the permanent `ota` release, is read by the
shared OTA core (apps/experience-suite/updater-core, logic/Manifests.kt), used by BOTH the
standalone Experience Updater app and EarthOS Settings' EarthOS Update section. Unlike the
Experience UI manifests (schema 1, one build per channel, make-ota-manifest.py) it lists a
SEQUENCE of builds per channel, so one file can carry Pixel Experience 12.1, 13, ... and each
build says which Android versions (API levels) it installs from:

  {"schema_version": 2, "product": "Pixel Experience", "device": "jkm-lx2",
   "device_label": "Huawei Y9 2019 (JKM-LX2)",
   "channels": {"stable": [BUILD, ...], "beta": [BUILD, ...]}}

  BUILD = {"version": "Pixel Experience 13", "android_version": "13", "sdk": 33,
           "build_number": "PE13.202612141200", "date": "2026-12-14",
           "url": "https://.../X.zip", "size": N, "sha256": "<64 hex>", "changelog": "...",
           "boot_tested": false, "data": "keep" | "erase",
           "requires": {"from_sdk": [32, 33],
                        "experience_ui": false},  (optional: false = never offered to Experience UI)
           "system_build_date_utc": 1668678761,   (optional: ro.system.build.date.utc of the image)
           "self_erasing": true,                  (optional, only with data erase: the zip erases
                                                   the phone by itself, so the app shows no
                                                   separate Factory data reset step)
           "extra_flash": ["..."],                (optional: extra recovery steps, shown verbatim)
           "incremental": {"from_system_build_date_utc": 1668678761,  (optional: --incremental-json)
                           "url": "https://.../X-delta.zip", "size": N, "sha256": "<64 hex>"}}

The "incremental" object (from --incremental-json, the delta build's assets/incremental.json) names
a Harmony-signed delta zip: the bsdiff of the PREVIOUS published build's system image to this one.
The updater offers it, instead of the full zip, to a phone whose ro.system.build.date.utc equals
from_system_build_date_utc, and falls back to the full zip if the delta download/verify fails.

The app offers, for its channel, the newest build whose from_sdk contains the phone's API level
and that is newer than what is installed. from_sdk must contain the build's own sdk, so an
installed build is recognised and a later build of the same Android version is offered as an
update. Build numbers must sort lexically within one Android
version. system_build_date_utc lets the app recognise an installed build without any record of
its own (pure Pixel Experience has no build-number property): pass --build-prop with the
image's system/build.prop, or --system-build-date-utc.

Writing a build into a channel keeps every other entry; an entry with the same build number is
replaced, and so (unless --keep-same-sdk) is any other entry for the same Android version (API
level) in that channel: one build per Android version per channel. Writing an OLDER build over a
newer one of the same Android version is refused unless --allow-older.

  make-pe-manifest.py --file X.zip --url https://.../X.zip --channels beta \
      --version "Pixel Experience 13" --android-version 13 --sdk 33 --build-number PE13.<YYYYMMDDHHMM> \
      --data keep --from-sdk 32,33 [--not-from-experience-ui] [--build-prop system/build.prop] \
      [--changelog TEXT] [--extra-flash TEXT ...] [--self-erasing] [--base-manifest current.json] \
      --out pixel-experience-jkm-lx2.json

boot_tested is written only with --boot-tested, which must be passed only after a recorded boot
on a real JKM-LX2.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys

DEVICE = "jkm-lx2"
DEVICE_LABEL = "Huawei Y9 2019 (JKM-LX2)"
CHANNELS = ("stable", "beta")
SHA = re.compile(r"^[0-9a-fA-F]{64}$")
BUILD_NUMBER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,80}$")
# Android version -> API level (12 and 12L are both written as "12" with sdk 31/32).
SDK = {"11": [30], "12": [31, 32], "13": [33], "14": [34], "15": [35], "16": [36]}
REQUIRED = ("version", "android_version", "sdk", "build_number", "url", "size", "sha256", "data", "requires")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def validate(m):
    """The app's rules (Manifests.parseSchema2) plus consistency checks. Returns a list of errors."""
    errors = []
    if not isinstance(m, dict):
        return ["manifest is not a JSON object"]
    if m.get("schema_version") != 2:
        errors.append(f"schema_version {m.get('schema_version')!r} != 2")
    if m.get("device") != DEVICE:
        errors.append(f"device {m.get('device')!r} != {DEVICE!r}")
    channels = m.get("channels")
    if not isinstance(channels, dict) or not channels:
        return errors + ["no channels"]
    for name, builds in channels.items():
        if name not in CHANNELS:
            errors.append(f"unknown channel {name!r}")
        if not isinstance(builds, list):
            errors.append(f"{name}: not a list of builds")
            continue
        seen = set()
        for i, b in enumerate(builds):
            where = f"{name}[{i}]"
            if not isinstance(b, dict):
                errors.append(f"{where}: not an object")
                continue
            for k in REQUIRED:
                if b.get(k) in (None, ""):
                    errors.append(f"{where}: missing {k}")
            bn = b.get("build_number") or ""
            if bn and not BUILD_NUMBER.match(bn):
                errors.append(f"{where}: invalid build_number {bn!r}")
            if bn in seen:
                errors.append(f"{where}: build_number {bn} listed twice")
            seen.add(bn)
            url = b.get("url") or ""
            if not url.startswith("https://"):
                errors.append(f"{where}: url is not HTTPS")
            if not url.split("?")[0].endswith(".zip"):
                errors.append(f"{where}: url is not a recovery .zip")
            if not SHA.match(b.get("sha256") or ""):
                errors.append(f"{where}: invalid sha256")
            size = b.get("size")
            if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
                errors.append(f"{where}: invalid size")
            sdk, av = b.get("sdk"), b.get("android_version")
            if not isinstance(sdk, int) or isinstance(sdk, bool) or sdk <= 0:
                errors.append(f"{where}: invalid sdk")
            elif av in SDK and sdk not in SDK[av]:
                errors.append(f"{where}: android_version {av} does not go with sdk {sdk}")
            if b.get("data") not in ("keep", "erase"):
                errors.append(f"{where}: data must be 'keep' or 'erase'")
            req = b.get("requires") if isinstance(b.get("requires"), dict) else {}
            fs = req.get("from_sdk")
            if not isinstance(fs, list) or not fs or not all(isinstance(x, int) and not isinstance(x, bool) and x > 0 for x in fs):
                errors.append(f"{where}: requires.from_sdk must be a non-empty list of API levels")
            elif isinstance(sdk, int) and not isinstance(sdk, bool) and sdk not in fs:
                errors.append(f"{where}: requires.from_sdk must include the build's own sdk {sdk}")
            if "experience_ui" in req and not isinstance(req["experience_ui"], bool):
                errors.append(f"{where}: requires.experience_ui is not a boolean")
            se = b.get("self_erasing")
            if se is not None and not isinstance(se, bool):
                errors.append(f"{where}: self_erasing is not a boolean")
            elif se and b.get("data") != "erase":
                errors.append(f"{where}: self_erasing needs data 'erase'")
            if not isinstance(b.get("boot_tested", False), bool):
                errors.append(f"{where}: boot_tested is not a boolean")
            d = b.get("system_build_date_utc")
            if d is not None and (not isinstance(d, int) or isinstance(d, bool) or d <= 0):
                errors.append(f"{where}: invalid system_build_date_utc")
            ef = b.get("extra_flash")
            if ef is not None and (not isinstance(ef, list) or not all(isinstance(x, str) and x.strip() for x in ef)):
                errors.append(f"{where}: extra_flash must be a list of non-empty strings")
            inc = b.get("incremental")
            if inc is not None:
                if not isinstance(inc, dict):
                    errors.append(f"{where}: incremental must be an object")
                else:
                    fd = inc.get("from_system_build_date_utc")
                    if not isinstance(fd, int) or isinstance(fd, bool) or fd <= 0:
                        errors.append(f"{where}: incremental.from_system_build_date_utc must be a positive integer")
                    iurl = inc.get("url") or ""
                    if not iurl.startswith("https://"):
                        errors.append(f"{where}: incremental.url is not HTTPS")
                    if not iurl.split("?")[0].endswith("-delta.zip"):
                        errors.append(f"{where}: incremental.url must end with -delta.zip")
                    isize = inc.get("size")
                    if not isinstance(isize, int) or isinstance(isize, bool) or isize <= 0:
                        errors.append(f"{where}: incremental.size must be a positive integer")
                    if not SHA.match(inc.get("sha256") or ""):
                        errors.append(f"{where}: incremental.sha256 is invalid")
    return errors


def read_build_prop(path):
    props = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                props[k.strip()] = v.strip()
    return props


def put_build(manifest, channel, entry, keep_same_sdk=False, allow_older=False):
    """Writes [entry] into [channel] of [manifest] (in place); returns the replaced entries."""
    builds = manifest["channels"].setdefault(channel, [])
    replaced = []
    kept = []
    for b in builds:
        same = b.get("build_number") == entry["build_number"]
        same_sdk = not keep_same_sdk and b.get("sdk") == entry["sdk"]
        if not same and same_sdk and not allow_older and str(b.get("build_number", "")) > entry["build_number"]:
            raise ValueError(f"{channel} already has the newer build {b['build_number']} for sdk {entry['sdk']} "
                             f"(pass --allow-older to replace it with {entry['build_number']})")
        (replaced if same or same_sdk else kept).append(b)
    kept.append(json.loads(json.dumps(entry)))
    kept.sort(key=lambda b: (b.get("sdk", 0), str(b.get("build_number", ""))))
    manifest["channels"][channel] = kept
    return replaced


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", required=True, help="the recovery zip")
    ap.add_argument("--url", required=True, help="HTTPS download URL of --file")
    ap.add_argument("--channels", default="beta", help="channels to write: stable, beta or stable,beta (default beta)")
    ap.add_argument("--version", required=True, help='shown name, e.g. "Pixel Experience 13"')
    ap.add_argument("--android-version", required=True, choices=sorted(SDK))
    ap.add_argument("--sdk", type=int, required=True)
    ap.add_argument("--build-number", required=True, help="lexically sortable, e.g. PE13.<YYYYMMDDHHMM>")
    ap.add_argument("--date", help="YYYY-MM-DD (default: from a 12-digit timestamp in the build number, else today UTC)")
    ap.add_argument("--changelog", default="")
    ap.add_argument("--data", required=True, choices=["keep", "erase"], help="what installing it does to /data")
    ap.add_argument("--from-sdk", required=True, help="API levels it installs from, e.g. 32,33 (must include --sdk)")
    ap.add_argument("--not-from-experience-ui", action="store_true",
                    help="never offer it to a phone running Experience UI (requires.experience_ui false)")
    ap.add_argument("--self-erasing", action="store_true",
                    help="the zip erases the phone by itself (only with --data erase)")
    ap.add_argument("--build-prop", help="the image's system/build.prop (reads ro.system.build.date.utc)")
    ap.add_argument("--system-build-date-utc", type=int)
    ap.add_argument("--extra-flash", action="append", default=[], help="an extra recovery step (repeatable)")
    ap.add_argument("--incremental-json", help="assets/incremental.json from the delta build; adds the build's "
                    "\"incremental\" object (delta from the previous published build's system image)")
    ap.add_argument("--boot-tested", action="store_true", help="only after a recorded boot on a real JKM-LX2")
    ap.add_argument("--base-manifest", help="the current manifest; every other entry is kept")
    ap.add_argument("--keep-same-sdk", action="store_true", help="keep other builds of the same API level in the channel")
    ap.add_argument("--allow-older", action="store_true", help="allow replacing a newer build of the same API level")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    if not a.url.startswith("https://"):
        sys.exit("--url must be HTTPS (the updater rejects anything else)")
    fname = os.path.basename(a.url.split("?")[0])
    if fname != os.path.basename(a.file):
        sys.exit(f"URL file name {fname} != {os.path.basename(a.file)}")
    if not fname.endswith(".zip"):
        sys.exit("--file must be a recovery .zip (the updater installs through the recovery)")
    if a.sdk not in SDK[a.android_version]:
        sys.exit(f"--android-version {a.android_version} does not go with --sdk {a.sdk}")
    if not BUILD_NUMBER.match(a.build_number):
        sys.exit(f"invalid --build-number {a.build_number!r}")
    channels = [c.strip() for c in a.channels.split(",") if c.strip()]
    if not channels or any(c not in CHANNELS for c in channels):
        sys.exit(f"--channels must name stable and/or beta, not {a.channels!r}")
    try:
        from_sdk = sorted({int(x) for x in a.from_sdk.split(",") if x.strip()})
    except ValueError:
        sys.exit(f"invalid --from-sdk {a.from_sdk!r}")
    if not from_sdk or any(x <= 0 for x in from_sdk):
        sys.exit(f"invalid --from-sdk {a.from_sdk!r}")
    if a.sdk not in from_sdk:
        sys.exit(f"--from-sdk {a.from_sdk} must include the build's own --sdk {a.sdk} (else an installed build is never recognised)")
    if a.self_erasing and a.data != "erase":
        sys.exit("--self-erasing needs --data erase")
    date_utc = a.system_build_date_utc
    if a.build_prop:
        props = read_build_prop(a.build_prop)
        v = props.get("ro.system.build.date.utc") or props.get("ro.build.date.utc")
        if not v or not v.isdigit():
            sys.exit(f"{a.build_prop} has no ro.system.build.date.utc")
        if date_utc is not None and date_utc != int(v):
            sys.exit(f"--system-build-date-utc {date_utc} != {a.build_prop} {v}")
        date_utc = int(v)
        sdk_prop = props.get("ro.system.build.version.sdk") or props.get("ro.build.version.sdk")
        if sdk_prop and sdk_prop.isdigit() and int(sdk_prop) != a.sdk:
            sys.exit(f"--sdk {a.sdk} but {a.build_prop} says {sdk_prop}")
    if date_utc is not None and date_utc <= 0:
        sys.exit("--system-build-date-utc must be positive")
    date = a.date
    if not date:
        ts = re.search(r"(\d{12})", a.build_number)
        try:
            date = datetime.datetime.strptime(ts.group(1), "%Y%m%d%H%M").strftime("%Y-%m-%d") if ts else None
        except ValueError:
            date = None
        date = date or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")

    entry = {
        "version": a.version,
        "android_version": a.android_version,
        "sdk": a.sdk,
        "build_number": a.build_number,
        "date": date,
        "url": a.url,
        "size": os.path.getsize(a.file),
        "sha256": sha256(a.file),
        "changelog": a.changelog or f"{a.version} ({a.build_number})",
        "boot_tested": bool(a.boot_tested),
        "data": a.data,
        "requires": {"from_sdk": from_sdk},
    }
    if a.not_from_experience_ui:
        entry["requires"]["experience_ui"] = False
    if a.self_erasing:
        entry["self_erasing"] = True
    if date_utc is not None:
        entry["system_build_date_utc"] = date_utc
    extra = [s.strip() for s in a.extra_flash if s.strip()]
    if extra:
        entry["extra_flash"] = extra

    if a.incremental_json:
        with open(a.incremental_json) as f:
            inc = json.load(f)
        if not isinstance(inc, dict):
            sys.exit(f"{a.incremental_json} is not a JSON object")
        frm = inc.get("from_system_build_date_utc")
        if not isinstance(frm, int) or isinstance(frm, bool) or frm <= 0:
            sys.exit(f"{a.incremental_json}: from_system_build_date_utc must be a positive integer")
        delta_url = inc.get("delta_url") or ""
        if not delta_url.startswith("https://"):
            sys.exit(f"{a.incremental_json}: delta_url must be HTTPS")
        if not delta_url.split("?")[0].endswith("-delta.zip"):
            sys.exit(f"{a.incremental_json}: delta_url must end with -delta.zip")
        delta_size = inc.get("delta_size")
        if not isinstance(delta_size, int) or isinstance(delta_size, bool) or delta_size <= 0:
            sys.exit(f"{a.incremental_json}: delta_size must be a positive integer")
        delta_sha = inc.get("delta_sha256") or ""
        if not SHA.match(delta_sha):
            sys.exit(f"{a.incremental_json}: delta_sha256 must be 64 hex characters")
        # The delta goes FROM the previous build's system image TO this build's: when both dates are
        # known they must agree, so the manifest never points a delta at the wrong target.
        to_date = inc.get("to_system_build_date_utc")
        if to_date is not None and date_utc is not None and to_date != date_utc:
            sys.exit(f"{a.incremental_json}: to_system_build_date_utc {to_date} != this build's system date {date_utc}")
        entry["incremental"] = {
            "from_system_build_date_utc": frm,
            "url": delta_url,
            "size": delta_size,
            "sha256": delta_sha.lower(),
        }

    if a.base_manifest:
        with open(a.base_manifest) as f:
            manifest = json.load(f)
        errs = validate(manifest)
        if errs:
            sys.exit("--base-manifest is invalid:\n  " + "\n  ".join(errs))
    else:
        manifest = {"schema_version": 2, "product": "Pixel Experience", "device": DEVICE,
                    "device_label": DEVICE_LABEL, "channels": {}}
    replaced = []
    for c in channels:
        try:
            replaced += [(c, r.get("build_number")) for r in put_build(manifest, c, entry, a.keep_same_sdk, a.allow_older)]
        except ValueError as e:
            sys.exit(str(e))
    manifest["channels"] = {c: manifest["channels"][c] for c in CHANNELS if c in manifest["channels"]}
    errs = validate(manifest)
    if errs:
        sys.exit("the written manifest would be invalid:\n  " + "\n  ".join(errs))
    with open(a.out, "w") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")
    print(f"{a.out}: {a.build_number} ({a.version}, sdk {a.sdk}, data {a.data}, from {from_sdk}) -> "
          f"{a.url} ({entry['size']} bytes, sha256 {entry['sha256'][:16]}...) [{','.join(channels)}]"
          + (f"; replaced {replaced}" if replaced else ""))


if __name__ == "__main__":
    main()
