#!/usr/bin/env bash
#
# Add assets to a GitHub pre-release WITHOUT ever replacing or deleting one (used by
# .github/workflows/jkm-lx2-recovery-apps.yml; needs GH_TOKEN with contents:write).
#
#   publish-assets-addonly.sh <tag> <title> <notes-file> <asset-dir>
#
# Recovery images that are already out pin a Recovery Apps bundle by its URL, size and SHA-256,
# so a published asset must stay exactly as it is: names carry the bundle's hash, an asset that
# already exists with the same size is left alone, one with the same name and another size
# stops the run, and nothing is ever deleted.
set -euo pipefail
tag=$1 title=$2 notes=$3 dir=$4
[[ -d "$dir" ]] && compgen -G "$dir/*" >/dev/null || { echo "::error::no assets in $dir"; exit 1; }

if ! gh release view "$tag" >/dev/null 2>&1; then
  ok=0
  for t in 1 2 3 4 5; do
    gh release create "$tag" --prerelease --latest=false --title "$title" --notes-file "$notes" --target "$GITHUB_SHA" \
      && { ok=1; break; }
    echo "create retry $t"; sleep $((t * 15))
  done
  [[ $ok == 1 ]] || { echo "::error::release creation failed"; exit 1; }
fi

existing=$(gh release view "$tag" --json assets --jq '.assets[] | "\(.name)\t\(.size)"')
for f in "$dir"/*; do
  name=$(basename "$f"); size=$(stat -c %s "$f")
  have=$(awk -F'\t' -v n="$name" '$1 == n { print $2 }' <<<"$existing")
  if [[ -n "$have" ]]; then
    if [[ "$have" == "$size" ]]; then
      echo "kept: $name (already published, $size bytes)"
      continue
    fi
    echo "::error::$name is already published with $have bytes; refusing to replace it with $size bytes"
    exit 1
  fi
  ok=0
  for t in 1 2 3 4 5; do
    # never overwrites: an asset of that name that appeared meanwhile makes the upload fail
    gh release upload "$tag" "$f" && { ok=1; break; }
    echo "upload retry $t ($name)"; sleep $((t * 15))
  done
  [[ $ok == 1 ]] || { echo "::error::upload of $name failed"; exit 1; }
  echo "added: $name ($size bytes)"
done
gh release edit "$tag" --prerelease --latest=false --title "$title" --notes-file "$notes"
echo "Published to $tag (pre-release, add-only): $(gh release view "$tag" --json url --jq .url)"
