#!/usr/bin/env python3
"""Check a published Experience UI OTA manifest end to end.

Applies the same rules as the on-device updater (UpdateLogic.parse: schema 1, HTTPS URL,
64-hex SHA-256, required fields, SDK 30 for 1.x or SDK 32 for 2.0) and, with --release-api, confirms the download
really exists: the URL's file is an asset of that GitHub release with the same size and
(when GitHub reports it) the same SHA-256 digest. Optionally checks the build number.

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
SUPPORTED = {("11", 30), ("12", 32)}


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
    a = ap.parse_args()

    errors = []
    m = load(a.manifest)
    if m.get("schema_version") != 1:
        errors.append(f"schema_version {m.get('schema_version')} != 1")
    # Android 11 / SDK 30 (1.x) or Android 12L / SDK 32 (2.0 on Pixel Experience 12.1).
    if (m.get("android_version"), m.get("sdk")) not in SUPPORTED:
        errors.append("manifest must describe Android 11 / SDK 30 or Android 12 / SDK 32")
    # experience-ui-<android>-<target>.json must describe that Android version and target
    # (e.g. the TV manifest must never point phones at a TV image, and a 1.x device must
    # never be offered a 2.0 build, or the reverse).
    named = re.match(r"^experience-ui-(\d+)-(.+)\.json$", os.path.basename(a.manifest.split("?")[0]))
    if named and m.get("target") != named.group(2):
        errors.append(f"target {m.get('target')!r} does not match the file name {os.path.basename(a.manifest)}")
    if named and m.get("android_version") != named.group(1):
        errors.append(f"android_version {m.get('android_version')!r} does not match the file name "
                      f"{os.path.basename(a.manifest)}")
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

    stable = channels.get("stable") or {}
    if a.release_api and stable.get("url"):
        rel = gh_json(a.release_api)
        fname = stable["url"].split("?")[0].rsplit("/", 1)[-1]
        asset = next((x for x in rel.get("assets", []) if x["name"] == fname), None)
        if asset is None:
            errors.append(f"{fname} is not an asset of {rel.get('tag_name')}")
        else:
            if asset["size"] != stable["size"]:
                errors.append(f"size mismatch: manifest {stable['size']} != asset {asset['size']}")
            digest = (asset.get("digest") or "").removeprefix("sha256:")
            if digest and digest.lower() != stable["sha256"].lower():
                errors.append(f"sha256 mismatch: manifest {stable['sha256']} != asset {digest}")
            expected_url = asset["browser_download_url"]
            if expected_url != stable["url"]:
                errors.append(f"url {stable['url']} != asset url {expected_url}")
            print(f"[asset] {fname}: {asset['size']} bytes, digest {'matches' if digest else 'not reported'}")

    for name, c in channels.items():
        print(f"[{name}] {c.get('build_number')} {c.get('url')}")
    if errors:
        print("\n".join("FAIL: " + e for e in errors))
        sys.exit(1)
    print("OTA manifest OK")


if __name__ == "__main__":
    main()
