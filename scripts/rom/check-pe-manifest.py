#!/usr/bin/env python3
"""Check the Pixel Experience OTA manifest of the JKM-LX2 (schema 2) end to end.

Applies the Experience Updater's rules (make-pe-manifest.py validate(), mirroring
Manifests.parseSchema2 in apps/experience-suite/updater) and optionally:

  --expect-build-number N   the channel(s) must list a build with that number
  --channel NAME            (repeatable) channels for the two checks (default: every channel
                            for --expect-build-number, the build's channels for --release-api)
  --release-api URL         that build's zip must be an asset of the GitHub release, with the
                            manifest's size and (when GitHub reports it) SHA-256 digest
  --release-json FILE       the same, with the release JSON already fetched (e.g. by gh api)

Same command line as check-ota-manifest.py, so scripts/ci/publish-ota.sh can use either.

  check-pe-manifest.py <manifest.json | https URL> [--expect-build-number N] \
      [--release-api https://api.github.com/repos/O/R/releases/tags/TAG] [--channel beta]
"""
import argparse
import importlib.util
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("make_pe_manifest", os.path.join(HERE, "make-pe-manifest.py"))
mpm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mpm)


def load(src):
    if src.startswith("https://"):
        req = urllib.request.Request(src, headers={"Accept": "application/json", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    with open(src) as f:
        return json.load(f)


def gh_json(url):
    headers = {"Accept": "application/vnd.github+json"}
    tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
        return json.loads(r.read().decode())


def check(m, expect=None, channels=(), release=None):
    """Returns errors. [release] is a GitHub release JSON object (for --release-api)."""
    errors = mpm.validate(m)
    if errors:
        return errors
    chans = m["channels"]
    for name in channels:
        if name not in chans:
            errors.append(f"--channel {name}: no such channel")
    wanted = list(channels) or list(chans)
    if expect:
        for name in wanted:
            if name in chans and not any(b["build_number"] == expect for b in chans[name]):
                errors.append(f"{name}: no build {expect}")
    if release is not None:
        builds = [b for name in wanted for b in chans.get(name, []) if not expect or b["build_number"] == expect]
        for b in {b["url"]: b for b in builds}.values():
            fname = b["url"].split("?")[0].rsplit("/", 1)[-1]
            asset = next((x for x in release.get("assets", []) if x["name"] == fname), None)
            if asset is None:
                errors.append(f"{fname} is not an asset of {release.get('tag_name')}")
                continue
            if asset["size"] != b["size"]:
                errors.append(f"{fname} size mismatch: manifest {b['size']} != asset {asset['size']}")
            digest = (asset.get("digest") or "").removeprefix("sha256:")
            if digest and digest.lower() != b["sha256"].lower():
                errors.append(f"{fname} sha256 mismatch: manifest {b['sha256']} != asset {digest}")
            if asset.get("browser_download_url") and asset["browser_download_url"] != b["url"]:
                errors.append(f"{fname} url {b['url']} != asset url {asset['browser_download_url']}")
            print(f"[asset] {fname}: {asset['size']} bytes, digest {'matches' if digest else 'not reported'}")
    return errors


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manifest")
    ap.add_argument("--expect-build-number")
    ap.add_argument("--release-api")
    ap.add_argument("--release-json")
    ap.add_argument("--channel", action="append", default=[])
    a = ap.parse_args(argv)
    m = load(a.manifest)
    if a.release_api and a.release_json:
        ap.error("--release-api and --release-json are exclusive")
    release = gh_json(a.release_api) if a.release_api else None
    if a.release_json:
        with open(a.release_json) as f:
            release = json.load(f)
    errors = check(m, a.expect_build_number, a.channel, release)
    for name, builds in (m.get("channels") or {}).items():
        for b in builds if isinstance(builds, list) else []:
            if isinstance(b, dict):
                print(f"[{name}] {b.get('build_number')} {b.get('version')} (Android {b.get('android_version')}, sdk {b.get('sdk')}, "
                      f"data {b.get('data')}, from {(b.get('requires') or {}).get('from_sdk')}) {b.get('url')}")
    if errors:
        print("\n".join("FAIL: " + e for e in errors))
        sys.exit(1)
    print("Pixel Experience manifest OK")


if __name__ == "__main__":
    main()
