#!/usr/bin/env bash
#
# The base for a rewrite of the Pixel Experience updater manifest (pixel-experience-jkm-lx2.json,
# schema 2) by a release workflow (needs GH_TOKEN and GITHUB_REPOSITORY).
#
#   pe-manifest-base.sh <manifest file name> <out dir>
#
# Writes <out dir>/<manifest file name>, which the workflow passes to make-pe-manifest.py as
# --base-manifest and to its own "only the chosen channels changed" check:
#   * the LIVE manifest, an asset of the `ota` release, when it is there (downloaded, non-empty,
#     and accepted by check-pe-manifest.py);
#   * else the repository's seed ota/<manifest file name> without its seed-only "note" (accepted
#     by check-pe-manifest.py, and every build in it still matching the size and SHA-256 of its
#     release asset), so the first publish keeps the builds listed there (Pixel Experience 12.1);
# and fails on anything else. In particular a GitHub API error other than a confirmed 404 of the
# `ota` release fails the job: a transient error must never make a publish start from an empty
# manifest and overwrite (--clobber) the live one without its other builds.
set -euo pipefail
name=$1 out=$2
repo="${GITHUB_REPOSITORY:?}"
seed="ota/$name"
mkdir -p "$out"
err="$(mktemp)"
trap 'rm -f "$err"' EXIT

if names="$(gh api "repos/$repo/releases/tags/ota" --jq '.assets[].name' 2>"$err")"; then
  :
elif grep -q 'HTTP 404' "$err"; then
  names=""   # no `ota` release yet (publish-ota.sh creates it)
else
  cat "$err" >&2
  echo "::error::cannot list the assets of the ota release; refusing to start $name from scratch"
  exit 1
fi

if grep -qxF "$name" <<< "$names"; then
  gh release download ota -R "$repo" -p "$name" -D "$out" --clobber
  [[ -s "$out/$name" ]] || { echo "::error::the downloaded live $name is empty"; exit 1; }
  python3 -I scripts/rom/check-pe-manifest.py "$out/$name"
  echo "base: the live $name"
  exit 0
fi

[[ -f "$seed" ]] || { echo "::error::no live $name on the ota release and no seed $seed in the repository"; exit 1; }
python3 -I - "$seed" "$out/$name" <<'PY'
import json, sys
m = json.load(open(sys.argv[1]))
m.pop("note", None)   # describes the seed; not part of the live file
with open(sys.argv[2], "w") as f:
    json.dump(m, f, indent=2)
    f.write("\n")
PY
python3 -I scripts/rom/check-pe-manifest.py "$out/$name"
# Every build of the seed must still be what its release serves.
pairs="$(python3 -I - "$out/$name" "$repo" <<'PY'
import json, sys
m, repo = json.load(open(sys.argv[1])), sys.argv[2]
prefix = f"https://github.com/{repo}/releases/download/"
for channel, builds in m["channels"].items():
    for b in builds:
        if not b["url"].startswith(prefix):
            sys.exit(f"seed build {b['build_number']} is not a download of {repo}: {b['url']}")
        print(b["url"][len(prefix):].split("/", 1)[0], b["build_number"], channel)
PY
)"
rel="$(mktemp)"
trap 'rm -f "$err" "$rel"' EXIT
while read -r tag bn channel; do
  [[ -n "$tag" ]] || continue
  gh api "repos/$repo/releases/tags/$tag" > "$rel" || { echo "::error::cannot read release $tag of the seed's build $bn"; exit 1; }
  python3 -I scripts/rom/check-pe-manifest.py "$out/$name" --expect-build-number "$bn" --channel "$channel" --release-json "$rel"
done <<< "$pairs"
echo "base: the seed $seed (no live $name yet)"
