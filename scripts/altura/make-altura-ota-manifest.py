#!/usr/bin/env python3
"""
Write the Altura Mobile OTA manifest (altura-mobile-jkm-lx2.json) the updater's Altura lane
reads to show the latest Phosh / Plasma build.

This is AWARENESS ONLY: Altura OS Mobile is a full Linux (Droidian/Debian) phone OS that
REPLACES Android and is flashed from Harmony Internet Recovery -- a guided install, not a
silent over-the-air update. The manifest just tells the updater which version is current per
edition and which flashable artifacts make up a full install. boot_tested stays false: this
file is a manifest only; the Updater reboots to Internet Recovery to actually flash.

Schema v1 (legacy, still read by older Updaters):
  { "schema_version": 1, "product": "Altura OS Mobile", "device": "jkm-lx2",
    "editions": { "phosh":  { "version": "2.0", "date": "2026-12-30",
                              "url": "https://.../AlturaOS-Mobile-Y9-2.0-phosh-install.zip",
                              "size": 32376, "sha256": "<64 hex>" },
                  "plasma": { ... } } }

Schema v2 (full flashable set) adds a shared kernel block and, per edition, the installer,
one or more rootfs parts, the to-altura and to-android switch zips. The legacy per-edition
url/size/sha256 fields are kept (= the installer) so v1 Updaters keep working:
  { "schema_version": 2, "product": "Altura OS Mobile", "device": "jkm-lx2",
    "kernel": { "release": "4.9.148-altura-os", "url": ".../...-kernel.img",
                "size": <int>, "sha256": "<64 hex>" },
    "editions": {
      "phosh": { "version": "1.1", "date": "2027-01-01",
                 "installer":  { "url": ".../...-install.zip", "size": <int>, "sha256": "<hex>" },
                 "rootfs":     [ { "name": "part1", "url": ".../...-rootfs-part1.zip",
                                   "size": <int>, "sha256": "<hex>" } ],
                 "to_altura":  { "url": ".../...-to-altura.zip",  "size": <int>, "sha256": "<hex>" },
                 "to_android": { "url": ".../...-to-android.zip", "size": <int>, "sha256": "<hex>" },
                 "url": ".../...-install.zip", "size": <int>, "sha256": "<hex>" },  # legacy = installer
      "plasma": { ... same, but rootfs lists part1 AND part2 ... } } }
"""
import argparse
import hashlib
import json
import os

PRODUCT = "Altura OS Mobile"
DEVICE = "jkm-lx2"
EDITIONS = ("phosh", "plasma")


def _hash(path):
    """(size, sha256) of a local installer zip, or (0, None) when not given/present."""
    if not path or not os.path.isfile(path):
        return 0, None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return os.path.getsize(path), h.hexdigest()


def make_manifest(editions):
    """editions: {edition_key: {version, date?, url?, size?, sha256?}} -> manifest dict.

    An edition with no (truthy) version is dropped, so an empty/partly-filled input yields a
    manifest the updater reads as "not published yet" for the missing edition.
    """
    out = {}
    for key in EDITIONS:
        e = editions.get(key) or {}
        version = str(e.get("version") or "").strip()
        if not version:
            continue
        entry = {
            "version": version,
            "date": str(e.get("date") or "").strip(),
            "url": str(e.get("url") or "").strip(),
            "size": int(e.get("size") or 0),
        }
        sha = str(e.get("sha256") or "").strip()
        if sha:
            entry["sha256"] = sha
        out[key] = entry
    return {"schema_version": 1, "product": PRODUCT, "device": DEVICE, "editions": out}


def _artifact(d):
    """Normalize a {url,size,sha256} blob -> dict with those three keys, or None when empty.

    An artifact with no truthy url is treated as absent.
    """
    d = d or {}
    url = str(d.get("url") or "").strip()
    if not url:
        return None
    out = {"url": url, "size": int(d.get("size") or 0)}
    sha = str(d.get("sha256") or "").strip()
    if sha:
        out["sha256"] = sha
    return out


def make_manifest_v2(editions, kernel):
    """Build the schema_version 2 manifest (full flashable set + shared kernel).

    editions: {edition_key: {version, date?, installer{}, rootfs[{name,url,size,sha256}],
                             to_altura{}, to_android{}}}
    kernel:   {release, url, size?, sha256?}

    An edition with no (truthy) version is dropped. The installer also populates the legacy
    per-edition url/size/sha256 fields so schema_version 1 Updaters keep working.
    """
    out = {}
    for key in EDITIONS:
        e = editions.get(key) or {}
        version = str(e.get("version") or "").strip()
        if not version:
            continue
        entry = {
            "version": version,
            "date": str(e.get("date") or "").strip(),
        }
        installer = _artifact(e.get("installer"))
        if installer:
            entry["installer"] = installer
        rootfs = []
        for part in (e.get("rootfs") or []):
            art = _artifact(part)
            if art:
                art = {"name": str((part or {}).get("name") or "").strip(), **art}
                rootfs.append(art)
        entry["rootfs"] = rootfs
        to_altura = _artifact(e.get("to_altura"))
        if to_altura:
            entry["to_altura"] = to_altura
        to_android = _artifact(e.get("to_android"))
        if to_android:
            entry["to_android"] = to_android
        # Legacy fields (= the installer) so v1 Updaters keep reading this edition.
        if installer:
            entry["url"] = installer["url"]
            entry["size"] = installer["size"]
            if "sha256" in installer:
                entry["sha256"] = installer["sha256"]
        out[key] = entry
    k = kernel or {}
    kernel_block = {
        "release": str(k.get("release") or "").strip(),
        "url": str(k.get("url") or "").strip(),
        "size": int(k.get("size") or 0),
    }
    ksha = str(k.get("sha256") or "").strip()
    if ksha:
        kernel_block["sha256"] = ksha
    return {
        "schema_version": 2,
        "product": PRODUCT,
        "device": DEVICE,
        "kernel": kernel_block,
        "editions": out,
    }


def _from_args(a):
    editions = {}
    for key in EDITIONS:
        version = getattr(a, f"{key}_version")
        if not version:
            continue
        size, sha = _hash(getattr(a, f"{key}_file"))
        editions[key] = {
            "version": version,
            "date": a.date,
            "url": getattr(a, f"{key}_url"),
            "size": size,
            "sha256": sha,
        }
    return make_manifest(editions)


def main():
    ap = argparse.ArgumentParser(description="Write altura-mobile-jkm-lx2.json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--date", default="")
    ap.add_argument("--v2-json", default="",
                    help="JSON file {editions, kernel} -> emit schema_version 2 (full set)")
    for key in EDITIONS:
        ap.add_argument(f"--{key}-version", default="")
        ap.add_argument(f"--{key}-url", default="")
        ap.add_argument(f"--{key}-file", default="", help="local installer zip to hash (optional)")
    a = ap.parse_args()
    if a.v2_json:
        with open(a.v2_json, encoding="utf-8") as f:
            data = json.load(f)
        manifest = make_manifest_v2(data.get("editions") or {}, data.get("kernel") or {})
    else:
        manifest = _from_args(a)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")
    print(f"wrote {a.out}: schema_version={manifest['schema_version']} "
          f"editions={list(manifest['editions'])}")


if __name__ == "__main__":
    main()
