#!/usr/bin/env bash
#
# Create or update a GitHub release from a directory of assets (used by the release
# workflows; needs GH_TOKEN with contents:write).
#
#   publish-release.sh <tag> <title> <notes-file> <asset-dir> <prerelease:true|false> <latest:true|false>
#
# Upserts safely: new assets are uploaded first (retrying transient GitHub 5xx), and only
# then are stale assets removed, so a failed upload can never leave a release empty.
set -euo pipefail
tag=$1 title=$2 notes=$3 dir=$4 pre=$5 latest=$6
[[ -d "$dir" ]] && compgen -G "$dir/*" >/dev/null || { echo "::error::no assets in $dir"; exit 1; }
if [[ $pre == true ]]; then flags=(--prerelease --latest=false); else flags=(--prerelease=false "--latest=$latest"); fi

is_new() { local f; for f in "$dir"/*; do [[ "$(basename "$f")" == "$1" ]] && return 0; done; return 1; }
upload() {
  local t
  for t in 1 2 3 4 5; do gh release upload "$tag" "$dir"/* --clobber && return 0; echo "upload retry $t"; sleep $((t * 15)); done
  return 1
}

if gh release view "$tag" >/dev/null 2>&1; then
  upload || { echo "::error::asset upload failed after retries"; exit 1; }
  for a in $(gh release view "$tag" --json assets --jq '.assets[].name'); do
    is_new "$a" || gh release delete-asset "$tag" "$a" -y || true
  done
  gh release edit "$tag" "${flags[@]}" --title "$title" --notes-file "$notes"
else
  ok=0
  for t in 1 2 3 4 5; do
    gh release create "$tag" "$dir"/* "${flags[@]}" --title "$title" --notes-file "$notes" --target "$GITHUB_SHA" && { ok=1; break; }
    echo "create retry $t"; sleep $((t * 15))
  done
  [[ $ok == 1 ]] || { echo "::error::release creation failed"; exit 1; }
fi
echo "Published $tag ($([[ $pre == true ]] && echo pre-release || echo release), latest=$latest): $(gh release view "$tag" --json url --jq .url)"
