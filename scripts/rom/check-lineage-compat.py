#!/usr/bin/env python3
"""Check an Experience UI OTA manifest for LineageOS Updater format compatibility.

What this is: a FORMAT-COMPATIBILITY check. Experience UI publishes its own
"schema_version 1" OTA manifest, which is a different format from the LineageOS
updater API. This script

  1. derives a LineageOS-format document {"response": [ {...} ]} from one channel
     (default: stable) of our manifest,
  2. validates the derived document against schemas/lineage-updater-v1.schema.json
     (reconstructed from the lineage-18.1 Updater source; LineageOS publishes none),
  3. replays the lineage-18.1 Updater's own acceptance rules (Utils.isCompatible and
     Utils.canInstall, ported below with source lines cited) against the properties
     of the LineageOS build our ROM is repacked from, and
  4. reports, for information, whether the RAW published manifest validates against
     the LineageOS schema (expected: no - it is a different format).

What this is NOT: an end-to-end updater test. Neither Experience UI ROM ships the
LineageOS Updater app (scripts/gsi/repack-gsi.py and repack-system-image.py remove
/system/.../priv-app/Updater; Experience Settings reads our own manifest), nothing is
downloaded or flashed, and no device or emulator is involved.

Source ported from: LineageOS/android_packages_apps_Updater, branch lineage-18.1
(commit 9ab1ae0ded06e25b30ffde0ae0a747736e4dec1c),
src/org/lineageos/updater/misc/Utils.java and Constants.java.

  check-lineage-compat.py --manifest <file | https URL> --target gsi|chagalllte \
      [--schema schemas/lineage-updater-v1.schema.json] --out derived.json --report report.json

Exit code: 0 when the target's expectations hold, 1 when they do not, 2 on usage or
environment errors (unreadable manifest/schema, jsonschema package missing).
  chagalllte: schema-valid AND listed by the Updater AND the artifact is a .zip
  gsi:        schema-valid AND listed by the Updater; the .img.xz artifact is reported
              as not installable by the Lineage Updater by design, not failed.
"""
import argparse
import calendar
import json
import os
import re
import sys
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_SCHEMA = os.path.join(HERE, "..", "..", "schemas", "lineage-updater-v1.schema.json")

UPDATER_SOURCE = ("LineageOS/android_packages_apps_Updater@lineage-18.1 "
                  "(9ab1ae0ded06e25b30ffde0ae0a747736e4dec1c) src/org/lineageos/updater/misc/Utils.java")

BUILD_NUMBER = re.compile(r"^EXP(?P<version>[0-9][0-9A-Za-z.\-]*)\.(?P<stamp>[0-9]{12})\.(?P<variant>[A-Za-z0-9_]+)$")

# Properties of the LineageOS build each target is repacked from. These are the values the
# Lineage Updater would read with SystemProperties on that base (Constants.java lines 41-46:
# ro.build.date.utc, ro.lineage.build.version, ro.lineage.releasetype).
BASES = {
    "chagalllte": {
        "label": "lineage-18.1-20221230-UNOFFICIAL-chagalllte",
        "build_date_utc": 1672374710,
        "lineage_build_version": "18.1",
        "releasetype": "UNOFFICIAL",
        "provenance": ("read from the base zip: /system/build.prop ro.build.date.utc=1672374710, "
                       "ro.lineage.build.version=18.1, ro.lineage.releasetype=UNOFFICIAL; "
                       "META-INF/com/android/metadata post-timestamp=1672374710"),
    },
    "gsi": {
        "label": "lineage-18.1-20240121-UNOFFICIAL-arm64_bgS (AndyYan)",
        "build_date_utc": 1705829670,
        "lineage_build_version": "18.1",
        "releasetype": "UNOFFICIAL",
        "provenance": ("read with debugfs from the released ExperienceUI-1.0.0-arm64_bgS system image, whose "
                       "/system/build.prop keeps the base's ro.build.date.utc=1705829670, "
                       "ro.lineage.build.version=18.1, ro.lineage.releasetype=UNOFFICIAL "
                       "(ro.lineage.version=18.1-20240121-UNOFFICIAL-arm64_bgS)"),
    },
}

# Artifact types. The lineage-18.1 Updater hands the downloaded file to
# android.os.RecoverySystem.installPackage (controller/UpdateInstaller.java line 100) or,
# on A/B devices, opens it with java.util.zip.ZipFile to find payload.bin
# (controller/ABUpdateInstaller.java line 173; Utils.isABUpdate, Utils.java lines 351-354).
# Both paths need a recovery/OTA .zip package.
INSTALLABLE_SUFFIX = ".zip"


class CheckError(Exception):
    """The manifest cannot be turned into a LineageOS-format document."""


def load(src):
    """Load JSON from a file or an https URL (same approach as check-ota-manifest.py)."""
    if src.startswith("https://"):
        req = urllib.request.Request(src, headers={"Accept": "application/json", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    if src.startswith("http://"):
        raise ValueError("refusing to load a manifest over plain http")
    with open(src, encoding="utf-8") as f:
        return json.load(f)


def build_number_to_epoch(build_number):
    """EXP<ver>.<YYYYMMDDHHMM>.<variant> -> (epoch seconds UTC, our version, variant)."""
    m = BUILD_NUMBER.match(build_number if isinstance(build_number, str) else "")
    if not m:
        raise CheckError(f"build_number {build_number!r} is not EXP<version>.<YYYYMMDDHHMM>.<variant>")
    s = m.group("stamp")
    y, mo, d, h, mi = int(s[0:4]), int(s[4:6]), int(s[6:8]), int(s[8:10]), int(s[10:12])
    if not (1 <= mo <= 12 and 1 <= d <= calendar.monthrange(y, mo)[1] and h <= 23 and mi <= 59):
        raise CheckError(f"build_number timestamp {s} is not a valid UTC date/time")
    return calendar.timegm((y, mo, d, h, mi, 0)), m.group("version"), m.group("variant")


def derive(manifest, channel="stable", romtype="UNOFFICIAL", lineage_version="18.1"):
    """Build the LineageOS-format document from one channel of our manifest.

    Returns (derived_document, info). Values are copied as published; a wrong type or a
    missing url/size/sha256 is left for the schema to report rather than patched up here.
    """
    if not isinstance(manifest, dict):
        raise CheckError("manifest is not a JSON object")
    channels = manifest.get("channels")
    if not isinstance(channels, dict) or not isinstance(channels.get(channel), dict):
        raise CheckError(f"manifest has no channels.{channel} object")
    c = channels[channel]
    epoch, our_version, variant = build_number_to_epoch(c.get("build_number"))
    url = c.get("url")
    entry = {"datetime": epoch}
    if isinstance(url, str):
        entry["filename"] = urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1])
        entry["url"] = url
    elif url is not None:
        entry["url"] = url
    if c.get("sha256") is not None:
        entry["id"] = c["sha256"]
    entry["romtype"] = romtype
    if c.get("size") is not None:
        entry["size"] = c["size"]
    entry["version"] = lineage_version
    info = {
        "channel": channel,
        "experience_version": c.get("version"),
        "experience_build_number": c.get("build_number"),
        "experience_build_number_version": our_version,
        "experience_display": c.get("display"),
        "build_type": variant,
        "manifest_target": manifest.get("target"),
    }
    return {"response": [entry]}, info


def schema_errors(schema, document):
    """Validate with jsonschema Draft 2020-12; returns a list of readable error strings."""
    try:
        from jsonschema import Draft202012Validator
    except ImportError as e:  # pragma: no cover - exercised only without the package
        raise RuntimeError("the 'jsonschema' Python package is required: pip install jsonschema") from e
    Draft202012Validator.check_schema(schema)
    out = []
    for err in sorted(Draft202012Validator(schema).iter_errors(document), key=lambda e: list(e.absolute_path)):
        where = "/".join(str(p) for p in err.absolute_path) or "(root)"
        out.append(f"{where}: {err.message}")
    return out


# --- Port of the lineage-18.1 Updater acceptance rules -----------------------------------

def java_compare_to(a, b):
    """java.lang.String.compareTo sign: lexicographic by UTF-16 code unit."""
    ka, kb = a.encode("utf-16-be"), b.encode("utf-16-be")
    return (ka > kb) - (ka < kb)


def is_compatible(update, base, allow_downgrading=False):
    """Utils.isCompatible, Utils.java lines 96-111. Returns (bool, reason)."""
    # lines 97-100: if (update.getVersion().compareTo(SystemProperties.get(PROP_BUILD_VERSION)) < 0) return false;
    if java_compare_to(update["version"], base["lineage_build_version"]) < 0:
        return False, (f"version {update['version']} is older than the base ro.lineage.build.version "
                       f"{base['lineage_build_version']}")
    # lines 101-105: if (!SystemProperties.getBoolean(PROP_UPDATER_ALLOW_DOWNGRADING, false) &&
    #                    update.getTimestamp() <= SystemProperties.getLong(PROP_BUILD_DATE, 0)) return false;
    if not allow_downgrading and update["datetime"] <= base["build_date_utc"]:
        return False, (f"datetime {update['datetime']} is older than/equal to the base ro.build.date.utc "
                       f"{base['build_date_utc']}")
    # lines 106-109: if (!update.getType().equalsIgnoreCase(SystemProperties.get(PROP_RELEASE_TYPE))) return false;
    if update["romtype"].lower() != base["releasetype"].lower():
        return False, f"romtype {update['romtype']} differs from the base ro.lineage.releasetype {base['releasetype']}"
    # line 110: return true;
    return True, "version, datetime and romtype accepted"


def can_install(update, base, allow_downgrading=False):
    """Utils.canInstall, Utils.java lines 113-118. Returns (bool, reason)."""
    # return (SystemProperties.getBoolean(PROP_UPDATER_ALLOW_DOWNGRADING, false) ||
    #         update.getTimestamp() > SystemProperties.getLong(PROP_BUILD_DATE, 0)) &&
    #         update.getVersion().equalsIgnoreCase(SystemProperties.get(PROP_BUILD_VERSION));
    newer = allow_downgrading or update["datetime"] > base["build_date_utc"]
    same = update["version"].lower() == base["lineage_build_version"].lower()
    if not newer:
        return False, f"datetime {update['datetime']} is not newer than the base ro.build.date.utc {base['build_date_utc']}"
    if not same:
        return False, (f"version {update['version']} is not equal to the base ro.lineage.build.version "
                       f"{base['lineage_build_version']}")
    return True, "newer than the base build and same LineageOS version"


def parse_update(obj):
    """Utils.parseJsonUpdate, Utils.java lines 84-94, with Android org.json coercions.

    getLong (lines 86, 90) accepts a number or a numeric string; getString (lines 87-89,
    91-92) accepts a string and stringifies other non-null values. A missing key raises,
    which parseJson (lines 137-146) catches and logs, skipping the entry.
    """
    if not isinstance(obj, dict):
        raise CheckError("update entry is not a JSON object")
    out = {}
    for key in ("datetime", "size"):
        v = obj.get(key)
        if isinstance(v, bool) or v is None:
            raise CheckError(f"no usable value for {key}")
        if isinstance(v, (int, float)):
            out[key] = int(v)
        else:
            try:
                out[key] = int(float(v))
            except (TypeError, ValueError):
                raise CheckError(f"value for {key} is not a number") from None
    for key in ("filename", "id", "romtype", "url", "version"):
        v = obj.get(key)
        if v is None:
            raise CheckError(f"no value for {key}")
        out[key] = v if isinstance(v, str) else json.dumps(v)
    return out


def artifact_type(filename):
    low = (filename or "").lower()
    if low.endswith(".zip"):
        return "recovery/OTA zip package"
    if low.endswith((".img.xz", ".img.gz", ".img")):
        return "raw system image"
    return "unknown"


def evaluate(manifest, target, schema, base, channel="stable", romtype="UNOFFICIAL",
             lineage_version="18.1", allow_downgrading=False):
    """Run every check; returns (report dict, derived document or None)."""
    report = {
        "check": "LineageOS Updater format compatibility (derived document; not an end-to-end updater test)",
        "target": target,
        "updater_source": UPDATER_SOURCE,
        "base": dict(base, allow_downgrading=allow_downgrading),
        "results": {
            "schema_valid": False,
            "listed_by_updater": False,
            "installable_by_updater": False,
            "raw_manifest_schema_valid": False,
        },
        "details": {},
        "problems": [],
        "notes": [
            "LineageOS publishes no JSON Schema; the schema used here is reconstructed from the "
            "lineage-18.1 Updater parser (Utils.parseJson/parseJsonUpdate) plus Experience UI's own stricter rules.",
            "The published Experience UI manifest is a different format from the LineageOS updater API, so the "
            "schema and acceptance rules are applied to a document DERIVED from it, not to the published file.",
            "Neither Experience UI ROM ships the LineageOS Updater app: the repack scripts remove "
            "/system/priv-app/Updater, /system/system_ext/priv-app/Updater and /system/product/priv-app/Updater "
            "when present, and Experience Settings reads the Experience UI manifest (ro.experience.updater.uri). "
            "This is therefore a format-compatibility check, not an end-to-end updater test; nothing was "
            "downloaded, installed or booted.",
            "The Lineage 'version' field carries the base's ro.lineage.build.version; the Experience UI version "
            "is reported under details.experience_version only.",
            "Of the derived entry, only datetime (parsed from build_number), filename/url, id (sha256) and size come "
            "from the published manifest. 'romtype' and 'version' are supplied by this checker (--romtype, "
            "--lineage-version; defaults UNOFFICIAL and 18.1, the same constants as the base table), because the "
            "published manifest has no such fields. Two of the three Utils.isCompatible rules therefore compare the "
            "checker's settings with themselves; the only rule that depends on the manifest is "
            "datetime > base ro.build.date.utc. 'listed_by_updater' means no more than that.",
        ],
    }
    res, det = report["results"], report["details"]

    raw_errors = schema_errors(schema, manifest)
    res["raw_manifest_schema_valid"] = not raw_errors
    det["raw_manifest_schema_errors"] = raw_errors[:10]

    try:
        derived, info = derive(manifest, channel, romtype, lineage_version)
    except CheckError as e:
        report["problems"].append(f"cannot derive a LineageOS-format document: {e}")
        det["listed_reason"] = det["installable_reason"] = "not evaluated: no derived document"
        report["ok"] = False
        return report, None
    det.update(info)
    if info["manifest_target"] != target:
        report["problems"].append(f"manifest target {info['manifest_target']!r} does not match --target {target}")

    errors = schema_errors(schema, derived)
    res["schema_valid"] = not errors
    det["schema_errors"] = errors
    report["problems"] += [f"schema: {e}" for e in errors]

    try:
        update = parse_update(derived["response"][0])
    except CheckError as e:
        det["listed_reason"] = det["installable_reason"] = f"the Updater parser would skip this entry: {e}"
        report["problems"].append(det["listed_reason"])
        report["ok"] = False
        return report, derived

    det["artifact_filename"] = update["filename"]
    det["artifact_type"] = artifact_type(update["filename"])
    det["derived_datetime"] = update["datetime"]

    listed, why = is_compatible(update, base, allow_downgrading)
    res["listed_by_updater"] = listed
    # Say where each compared value comes from: only datetime is taken from the manifest.
    det["derived_fields_from_manifest"] = ["datetime (from build_number)", "filename and url (from url)",
                                           "id (from sha256)", "size"]
    det["derived_fields_from_checker"] = {"romtype": romtype, "version": lineage_version}
    if listed:
        why = (f"datetime {update['datetime']} (from the manifest's build_number) is newer than the base "
               f"ro.build.date.utc {base['build_date_utc']}" if not allow_downgrading else
               "downgrading allowed, so datetime was not compared")
        why += (f"; romtype {update['romtype']} and version {update['version']} are values this checker puts into the "
                "derived entry (they are not in the published manifest), so their comparison with the base only "
                "tests the checker's own settings")
    det["listed_reason"] = why
    if not listed:
        report["problems"].append(f"not listed by the Updater (Utils.isCompatible): {why}")

    rules_ok, why = can_install(update, base, allow_downgrading)
    det["can_install_rule"] = rules_ok
    is_zip = update["filename"].lower().endswith(INSTALLABLE_SUFFIX)
    det["artifact_is_zip"] = is_zip
    res["installable_by_updater"] = bool(listed and rules_ok and is_zip)
    if not is_zip:
        det["installable_reason"] = (
            f"not installable by the Lineage Updater by design: {update['filename']} is a {det['artifact_type']}, "
            "and the Updater only installs recovery/OTA .zip packages (RecoverySystem.installPackage, or "
            "payload.bin inside a zip on A/B devices). It is flashed with fastboot instead.")
    elif not rules_ok:
        det["installable_reason"] = f"Utils.canInstall rejects it: {why}"
    elif not listed:
        det["installable_reason"] = "not listed, so the Updater never offers it"
    else:
        det["installable_reason"] = (
            f"Utils.canInstall accepts it ({why}) and the artifact is a .zip package. Package contents and "
            "signature were NOT examined, and no install was attempted.")

    if target == "chagalllte":
        if not is_zip:
            report["problems"].append("chagalllte artifact must be a recovery .zip")
        elif not rules_ok:
            report["problems"].append(det["installable_reason"])
        ok = res["schema_valid"] and listed and rules_ok and is_zip
        report["expectation"] = "schema_valid AND listed_by_updater AND installable_by_updater (.zip artifact)"
    else:
        ok = res["schema_valid"] and listed
        report["expectation"] = ("schema_valid AND listed_by_updater; the raw-image artifact is reported as "
                                 "not installable by the Lineage Updater by design and does not fail the check")
    report["ok"] = bool(ok and not report["problems"])
    return report, derived


def table(report):
    r, d = report["results"], report["details"]
    yn = lambda b: "yes" if b else "no"
    rows = [
        ("target", report["target"]),
        ("experience version", f"{d.get('experience_version')} ({d.get('experience_build_number')})"),
        ("base", f"{report['base']['label']} date.utc={report['base']['build_date_utc']} "
                 f"version={report['base']['lineage_build_version']} type={report['base']['releasetype']}"),
        ("artifact", f"{d.get('artifact_filename')} [{d.get('artifact_type')}]"),
        ("schema_valid", yn(r["schema_valid"]) + " (derived document)"),
        ("listed_by_updater", f"{yn(r['listed_by_updater'])} - {d.get('listed_reason')}"),
        ("  romtype / version", "supplied by this checker, not by the manifest; the only manifest-dependent Updater "
                               "rule is datetime > base ro.build.date.utc"),
        ("installable_by_updater", f"{yn(r['installable_by_updater'])} - {d.get('installable_reason')}"),
        ("raw_manifest_schema_valid", yn(r["raw_manifest_schema_valid"]) +
         " (the PUBLISHED manifest itself; information only, it is a different format from the LineageOS one"
         + ("" if r["raw_manifest_schema_valid"] else " and does not validate against this schema") + ")"),
        ("schema", "reconstructed from the lineage-18.1 Updater parser; LineageOS publishes no JSON Schema"),
        ("expectation", report.get("expectation", "n/a")),
        ("result", "PASS" if report["ok"] else "FAIL"),
    ]
    w = max(len(k) for k, _ in rows)
    lines = ["LineageOS Updater format-compatibility check (not an end-to-end updater test)"]
    lines += [f"  {k.ljust(w)}  {v}" for k, v in rows]
    lines += [f"  PROBLEM: {p}" for p in report["problems"]]
    return "\n".join(lines)


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)
        f.write("\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", required=True, help="Experience UI OTA manifest: file path or https URL")
    ap.add_argument("--target", required=True, choices=sorted(BASES))
    ap.add_argument("--schema", default=DEFAULT_SCHEMA)
    ap.add_argument("--out", required=True, help="where to write the derived LineageOS-format JSON")
    ap.add_argument("--report", required=True, help="where to write the report JSON")
    ap.add_argument("--channel", default="stable")
    ap.add_argument("--romtype", default="UNOFFICIAL", help="romtype of the derived entry (default: UNOFFICIAL)")
    ap.add_argument("--lineage-version", default="18.1",
                    help="LineageOS version of the derived entry (default: 18.1, the base's ro.lineage.build.version)")
    ap.add_argument("--base-build-date-utc", type=int, help="override the base's ro.build.date.utc")
    ap.add_argument("--base-lineage-version", help="override the base's ro.lineage.build.version")
    ap.add_argument("--base-releasetype", help="override the base's ro.lineage.releasetype")
    ap.add_argument("--allow-downgrading", action="store_true",
                    help="simulate lineage.updater.allow_downgrading=true (default false, as on a stock base)")
    a = ap.parse_args(argv)

    base = dict(BASES[a.target])
    overridden = []
    for opt, key in (("base_build_date_utc", "build_date_utc"), ("base_lineage_version", "lineage_build_version"),
                     ("base_releasetype", "releasetype")):
        if getattr(a, opt) is not None:
            base[key] = getattr(a, opt)
            overridden.append(key)
    if overridden:
        base["provenance"] = f"{', '.join(overridden)} overridden on the command line; other values: {base['provenance']}"

    try:
        schema = load(a.schema)
        manifest = load(a.manifest)
        report, derived = evaluate(manifest, a.target, schema, base, a.channel, a.romtype,
                                   a.lineage_version, a.allow_downgrading)
    except RuntimeError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as e:
        print(f"ERROR: cannot load manifest or schema: {e}", file=sys.stderr)
        return 2

    report["manifest_source"] = a.manifest
    report["schema"] = os.path.relpath(a.schema) if not a.schema.startswith("https://") else a.schema
    if derived is not None:
        write_json(a.out, derived)
        report["derived_document"] = a.out
    write_json(a.report, report)
    print(table(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
