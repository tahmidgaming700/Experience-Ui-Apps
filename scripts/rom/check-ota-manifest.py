#!/usr/bin/env python3
"""Check a published Experience UI OTA manifest end to end.

Applies the same rules as the on-device updater (UpdateLogic.parse: schema 1, HTTPS URL,
64-hex SHA-256, required fields, SDK 30) and, with --release-api, confirms the download
really exists: the URL's file is an asset of that GitHub release with the same size and
(when GitHub reports it) the same SHA-256 digest. Optionally checks the build number.

A channel may carry an optional small update package ("update": from_build, url, size,
sha256, kind) for devices on one exact older build. It is checked like the full file
(HTTPS, SHA-256, size, and with --release-api that it is an asset of the same release
with the same size and digest); it must be smaller than the full file and apply to an
older build. --expect-update-from requires one on the stable channel.

  check-ota-manifest.py <manifest.json | https URL> [--expect-build-number N] \
      [--release-api https://api.github.com/repos/O/R/releases/tags/TAG]
"""
import argparse
import json
import os
import re
import sys
import urllib.request

SHA = re.compile(r"^[0-9a-fA-F]{64}$")
BUILD_NUMBER = re.compile(r"^EXP\d+\.\d+\.\d+\.\d{12}\.(user|userdebug|eng)$")
UPDATE_KINDS = ("twrp-file-update",)


def check_update(name, c, errors):
    """Rules for the optional "update" entry of a channel; returns it (or None)."""
    if "update" not in c or c["update"] is None:
        return None
    u = c["update"]
    if not isinstance(u, dict):
        errors.append(f"{name}: update is not an object")
        return None
    fb = u.get("from_build")
    if not isinstance(fb, str) or not BUILD_NUMBER.match(fb):
        errors.append(f"{name}: update.from_build {fb!r} is not a build number")
    elif not fb < (c.get("build_number") or ""):
        errors.append(f"{name}: update.from_build {fb} is not older than {c.get('build_number')}")
    url = u.get("url")
    if not isinstance(url, str) or not url.startswith("https://"):
        errors.append(f"{name}: update.url is not HTTPS")
    if not isinstance(u.get("sha256"), str) or not SHA.match(u["sha256"]):
        errors.append(f"{name}: update has an invalid sha256")
    if not isinstance(u.get("size"), int) or isinstance(u.get("size"), bool) or u["size"] <= 0:
        errors.append(f"{name}: update has an invalid size")
    elif isinstance(c.get("size"), int) and u["size"] >= c["size"]:
        errors.append(f"{name}: update ({u['size']} bytes) is not smaller than the full file ({c['size']} bytes)")
    if u.get("kind") not in UPDATE_KINDS:
        errors.append(f"{name}: update.kind {u.get('kind')!r} is not one of {', '.join(UPDATE_KINDS)}")
    if isinstance(url, str) and c.get("url") and url == c["url"]:
        errors.append(f"{name}: update.url is the full file's url")
    return u


def check_asset(rel, what, entry, errors):
    """entry (url/size/sha256) must be an asset of the release with the same size and digest."""
    fname = entry["url"].split("?")[0].rsplit("/", 1)[-1]
    asset = next((x for x in rel.get("assets", []) if x["name"] == fname), None)
    if asset is None:
        errors.append(f"{what}: {fname} is not an asset of {rel.get('tag_name')}")
        return
    if asset["size"] != entry["size"]:
        errors.append(f"{what}: size mismatch: manifest {entry['size']} != asset {asset['size']}")
    digest = (asset.get("digest") or "").removeprefix("sha256:")
    if digest and digest.lower() != entry["sha256"].lower():
        errors.append(f"{what}: sha256 mismatch: manifest {entry['sha256']} != asset {digest}")
    if asset["browser_download_url"] != entry["url"]:
        errors.append(f"{what}: url {entry['url']} != asset url {asset['browser_download_url']}")
    print(f"[asset] {fname}: {asset['size']} bytes, digest {'matches' if digest else 'not reported'}")


def load(src):
    if src.startswith("https://"):
        req = urllib.request.Request(src, headers={"Accept": "application/json", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    return json.load(open(src))


def gh_json(url):
    headers = {"Accept": "application/vnd.github+json"}
    tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
        return json.loads(r.read().decode())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manifest")
    ap.add_argument("--expect-build-number")
    ap.add_argument("--release-api")
    ap.add_argument("--expect-update-from", help="require a stable-channel update package from this build")
    a = ap.parse_args()

    errors = []
    m = load(a.manifest)
    if m.get("schema_version") != 1:
        errors.append(f"schema_version {m.get('schema_version')} != 1")
    if m.get("sdk") != 30 or m.get("android_version") != "11":
        errors.append("manifest must describe Android 11 / SDK 30")
    # experience-ui-11-<target>.json must describe that target (e.g. the TV manifest must
    # never point phones at a TV image, or the reverse).
    named = re.match(r"^experience-ui-11-(.+)\.json$", os.path.basename(a.manifest.split("?")[0]))
    if named and m.get("target") != named.group(1):
        errors.append(f"target {m.get('target')!r} does not match the file name {os.path.basename(a.manifest)}")
    channels = m.get("channels") or {}
    if "stable" not in channels:
        errors.append("no stable channel")
    for name, c in channels.items():
        for key in ("version", "build_number"):
            if not c.get(key):
                errors.append(f"{name}: missing {key}")
        url, sha = c.get("url"), c.get("sha256")
        if url is not None:
            if not url.startswith("https://"):
                errors.append(f"{name}: url is not HTTPS")
            if not sha or not SHA.match(sha):
                errors.append(f"{name}: invalid sha256")
            if not isinstance(c.get("size"), int) or c["size"] <= 0:
                errors.append(f"{name}: invalid size")
        if a.expect_build_number and c.get("build_number") != a.expect_build_number:
            errors.append(f"{name}: build_number {c.get('build_number')} != {a.expect_build_number}")
        check_update(name, c, errors)

    stable = channels.get("stable") or {}
    stable_update = stable.get("update") if isinstance(stable.get("update"), dict) else None
    if a.expect_update_from and (stable_update or {}).get("from_build") != a.expect_update_from:
        errors.append(f"stable: no update package from {a.expect_update_from} "
                      f"(found {(stable_update or {}).get('from_build')!r})")
    if a.release_api and stable.get("url"):
        rel = gh_json(a.release_api)
        check_asset(rel, "stable", stable, errors)
        if stable_update and isinstance(stable_update.get("url"), str) and isinstance(stable_update.get("size"), int) \
                and isinstance(stable_update.get("sha256"), str):
            check_asset(rel, "stable update", stable_update, errors)

    for name, c in channels.items():
        print(f"[{name}] {c.get('build_number')} {c.get('url')}")
        if isinstance(c.get("update"), dict):
            print(f"[{name}] update from {c['update'].get('from_build')} {c['update'].get('url')}")
    if errors:
        print("\n".join("FAIL: " + e for e in errors))
        sys.exit(1)
    print("OTA manifest OK")


if __name__ == "__main__":
    main()
