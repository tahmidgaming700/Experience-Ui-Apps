#!/usr/bin/env bash
#
# Publish an OTA manifest to the permanent `ota` release and verify it end to end
# through the same public URL devices use (needs GH_TOKEN with contents:write).
#
#   publish-ota.sh <manifest.json> <expected-build-number> <tag-of-the-download-release> [channel]
#
# With [channel] (e.g. beta), only that channel must carry the build number and point at the
# release's asset (the other channels of the manifest were kept from the live one).
#
# The `ota` release is a pre-release on purpose, so it never becomes the repository's
# "Latest release"; its assets are overwritten on every publish.
set -euo pipefail
manifest=$1 build_number=$2 dl_tag=$3 only_channel=${4:-}
channel_args=()
[[ -n "$only_channel" ]] && channel_args=(--channel "$only_channel")
name="$(basename "$manifest")"
repo="${GITHUB_REPOSITORY:?}"
# pixel-experience-*.json is schema 2 (a list of builds per channel, read by Experience Updater);
# every other manifest is schema 1 (Experience Settings). Both checkers take the same arguments.
checker=scripts/rom/check-ota-manifest.py
[[ "$name" == pixel-experience-*.json ]] && checker=scripts/rom/check-pe-manifest.py

if ! gh release view ota >/dev/null 2>&1; then
  gh release create ota --prerelease --latest=false --target "$GITHUB_SHA" \
    --title "OTA update manifests" \
    --notes "Machine-readable update manifests read by Experience Settings › System updates. They are rewritten automatically on every publish; download the builds from their own releases." \
    || true   # another workflow may have created it at the same moment
fi
gh release view ota >/dev/null

for t in 1 2 3 4 5; do gh release upload ota "$manifest" --clobber && break; echo "upload retry $t"; sleep $((t * 10)); done

# End to end: the device-facing URL must serve this build, obey the updater's rules and
# point at an asset whose size and SHA-256 match.
url="https://github.com/$repo/releases/download/ota/$name"
for t in 1 2 3 4 5 6; do
  if python3 -I "$checker" "$url" --expect-build-number "$build_number" \
       --release-api "https://api.github.com/repos/$repo/releases/tags/$dl_tag" "${channel_args[@]}"; then
    echo "OTA manifest live: $url"
    exit 0
  fi
  echo "validation retry $t (waiting for the CDN)"; sleep $((t * 10))
done
echo "::error::published OTA manifest failed validation: $url"
exit 1
