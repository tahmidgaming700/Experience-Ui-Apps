#!/usr/bin/env python3
"""
Write the Altura Mobile OTA manifest (altura-mobile-jkm-lx2.json) the updater's Altura lane
reads to show the latest Phosh / Plasma build.

This is AWARENESS ONLY: Altura OS Mobile is a full Linux (Droidian/Debian) phone OS that
REPLACES Android and is flashed from Harmony Internet Recovery -- a guided install, not a
silent over-the-air update. The manifest just tells the updater which version is current per
edition (and, optionally, the small installer zip's url/size/sha256).

Schema (read by scripts/.../logic/AlturaReleases.kt):
  { "schema_version": 1, "product": "Altura OS Mobile", "device": "jkm-lx2",
    "editions": { "phosh":  { "version": "2.0", "date": "2026-12-30",
                              "url": "https://.../AlturaOS-Mobile-Y9-2.0-phosh-install.zip",
                              "size": 32376, "sha256": "<64 hex>" },
                  "plasma": { ... } } }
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
    for key in EDITIONS:
        ap.add_argument(f"--{key}-version", default="")
        ap.add_argument(f"--{key}-url", default="")
        ap.add_argument(f"--{key}-file", default="", help="local installer zip to hash (optional)")
    a = ap.parse_args()
    manifest = _from_args(a)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")
    print(f"wrote {a.out}: editions={list(manifest['editions'])}")


if __name__ == "__main__":
    main()
