#!/usr/bin/env bash
#
# Experience UI Desktop Kit 1.0: put ExperienceDesktopKit.apk on a FINISHED gbOS86 disk image that you
# built yourself with gbOS86's build.sh (https://github.com/linuxkid473/gbos-x86, pinned commit below).
#
#   apply.sh --image dist/gbOS86-YYYYMMDD.img --apk ExperienceDesktopKit-1.0.apk
#            [--checkout PATH_TO_GBOS86 [--allow-other-commit]] [--apk-sha256 HEX] [--dry-run]
#
# What it does, and nothing else:
#   * checks the APK (a zip that holds an AndroidManifest.xml; its SHA-256 against --apk-sha256 and/or a
#     SHA256SUMS file next to it);
#   * with --checkout, checks that the gbOS86 checkout is at the pinned commit and that the few facts this
#     script relies on still hold there (short grep tokens, see contract_checks), and refuses otherwise;
#   * reads the image's GPT with sfdisk, finds the ONE FAT partition labelled GBOS (standard image) or
#     GBOSSYS (looper image) that holds ::/gbos/super.img, ::/gbos/hook.sh and ::/gbos/apps_install.sh
#     (no fixed offsets);
#   * when the image has IMG.sha256, refuses an image that does not match it;
#   * copies the APK to ::/gbos/apps/ExperienceDesktopKit.apk with mtools, reads it back and compares
#     the SHA-256; then regenerates IMG.sha256 when the image has one.
# gbOS86's hook installs every gbos/apps/*.apk at first boot as an ordinary user app (pm install -r).
# No gbOS86 file is changed, nothing is mounted, no loop device, no sudo. --dry-run changes nothing.
# Not tested on a device.
set -euo pipefail

PIN=68f7b82084bf70b62e0d9629dcb76f712c6434ec
UPSTREAM=https://github.com/linuxkid473/gbos-x86
TARGET_NAME=ExperienceDesktopKit.apk
LABELS="GBOS GBOSSYS"

IMG="" APK="" CHECKOUT="" APK_SHA="" ALLOW_OTHER=0 DRY=0
export MTOOLS_SKIP_CHECK=1   # gbOS86's FAT volumes are made by mkfs.fat on plain files (no CHS geometry checks)

say() { printf '%s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
usage() { sed -n '6,7p' "$0" | sed 's/^# \{0,1\}//'; }
sha() { sha256sum "$1" | cut -c1-64; }

need_arg() { if [ $# -lt 2 ] || [ -z "$2" ]; then die "$1 needs a value (see --help)"; fi; }
while [ $# -gt 0 ]; do
  case "$1" in
    --image) need_arg "$@"; IMG=$2; shift;;
    --image=*) IMG=${1#*=};;
    --apk) need_arg "$@"; APK=$2; shift;;
    --apk=*) APK=${1#*=};;
    --checkout) need_arg "$@"; CHECKOUT=$2; shift;;
    --checkout=*) CHECKOUT=${1#*=};;
    --apk-sha256) need_arg "$@"; APK_SHA=$2; shift;;
    --apk-sha256=*) APK_SHA=${1#*=};;
    --allow-other-commit) ALLOW_OTHER=1;;
    --dry-run|-n) DRY=1;;
    -h|--help) usage; exit 0;;
    *) usage >&2; die "unknown option: $1";;
  esac
  shift
done
[ -n "$IMG" ] || { usage >&2; die "--image is required"; }
[ -n "$APK" ] || { usage >&2; die "--apk is required"; }
[ "$ALLOW_OTHER" = 0 ] || [ -n "$CHECKOUT" ] || die "--allow-other-commit only makes sense with --checkout"

for c in sfdisk mlabel mdir mmd mcopy sha256sum od grep sed awk; do
  command -v "$c" >/dev/null 2>&1 || die "missing '$c' (install util-linux, mtools and coreutils)"
done

# ------------------------------------------------------------------ inputs
[ -e "$IMG" ] || die "image not found: $IMG"
[ -f "$IMG" ] || die "$IMG is not a regular file (this works on the .img file only, never on a disk, partition or loop device)"
[ -e "$APK" ] || die "APK not found: $APK"
[ -f "$APK" ] || die "$APK is not a regular file"
[ "$(od -An -tx1 -N4 "$APK" | tr -d ' \n')" = 504b0304 ] || die "$APK is not an APK (not a zip file: it does not start with PK)"
grep -aqF AndroidManifest.xml "$APK" || die "$APK is a zip but not an APK (no AndroidManifest.xml in it)"

APK_HASH=$(sha "$APK")
if [ -n "$APK_SHA" ]; then
  APK_SHA=$(printf '%s' "$APK_SHA" | tr 'A-F' 'a-f')
  grep -Eqx '[0-9a-f]{64}' <<<"$APK_SHA" || die "--apk-sha256 must be 64 hex digits"
  [ "$APK_HASH" = "$APK_SHA" ] || die "$APK has SHA-256 $APK_HASH, not the expected $APK_SHA (--apk-sha256): download it again"
  say "APK: SHA-256 matches --apk-sha256"
fi
SUMS="$(dirname "$APK")/SHA256SUMS"
if [ -f "$SUMS" ]; then
  listed=$(awk -v f="$(basename "$APK")" '{ n = $2; sub(/^\*/, "", n) } n == f { print tolower($1); exit }' "$SUMS")
  if [ -z "$listed" ]; then
    warn "$SUMS does not list $(basename "$APK"); its checksum was not checked there"
  elif [ "$listed" = "$APK_HASH" ]; then
    say "APK: SHA-256 matches $SUMS"
  else
    die "$APK has SHA-256 $APK_HASH, but $SUMS says $listed: download it again"
  fi
elif [ -z "$APK_SHA" ]; then
  warn "no SHA256SUMS next to the APK and no --apk-sha256: its checksum was not checked"
fi

# ------------------------------------------------------------------ gbOS86 checkout (optional)
# Short tokens only (the facts this script relies on), never gbOS86 code. FILE|TOKEN|WHY ($ is literal here)
# shellcheck disable=SC2016
CONTRACT='tools/make_gbos86_image.sh|-n GBOS |the standard image still has a FAT volume labelled GBOS
tools/make_gbos86_image.sh|-n GBOSSYS |the looper image still has a FAT volume labelled GBOSSYS
tools/make_gbos86_image.sh|gbos/gbos/super.img|super.img still lives in gbos/ on that volume
tools/make_gbos86_image.sh|$G/apps|the image build still copies a bundled apps folder
tools/make_gbos86_image.sh|.img.sha256|the image checksum file is still NAME.img.sha256
usb/hook.sh|apps_install.sh|the boot hook still runs the bundled-apps installer
usb/hook.sh|/apps"/*.apk|the boot hook still looks for gbos/apps/*.apk
usb/apps_install.sh|pm install -r|bundled APKs are still installed as ordinary apps with pm install -r'

contract_checks() {
  local co=$1 head bad=0 file tok why
  [ -d "$co" ] || die "--checkout: $co is not a directory"
  head=$(git -C "$co" rev-parse --verify -q 'HEAD^{commit}' 2>/dev/null) || die "--checkout: $co is not a git checkout of gbOS86"
  if [ "$head" = "$PIN" ]; then
    say "gbOS86 checkout: at the pinned commit $PIN"
  elif [ "$ALLOW_OTHER" = 1 ]; then
    warn "gbOS86 checkout is at $head, not the pinned $PIN (--allow-other-commit): only the contract checks below vouch for it"
  else
    die "gbOS86 checkout is at $head, not the pinned commit $PIN ($UPSTREAM/commit/$PIN). Check out the pin, or re-check the facts (tools/desktop-kit/README.md) and pass --allow-other-commit"
  fi
  while IFS='|' read -r file tok why; do
    [ -n "$file" ] || continue
    if [ ! -f "$co/$file" ]; then
      printf '  MISSING  %s (%s)\n' "$file" "$why" >&2; bad=1
    elif grep -qF -- "$tok" "$co/$file"; then
      printf '  ok       %s: %s\n' "$file" "$why"
    else
      printf '  CHANGED  %s: no longer has "%s" (%s)\n' "$file" "$tok" "$why" >&2; bad=1
    fi
  done <<EOF
$CONTRACT
EOF
  [ "$bad" = 0 ] || die "gbOS86 at $head no longer matches what this script relies on (see above): not touching the image"
  say "gbOS86 contract checks: all passed"
}
[ -z "$CHECKOUT" ] || contract_checks "$CHECKOUT"

# ------------------------------------------------------------------ find the gbOS86 FAT volume
dump=$(sfdisk --dump "$IMG" 2>/dev/null) || die "$IMG has no readable partition table (is it compressed, or not a gbOS86 image?)"
grep -qx 'label: gpt' <<<"$dump" || die "$IMG is not a GPT disk image (gbOS86 images are GPT)"
SECT=$(printf '%s\n' "$dump" | sed -n 's/^sector-size: *\([0-9][0-9]*\)$/\1/p')
SECT=${SECT:-512}

say "Partitions of $(basename "$IMG") (sector size $SECT):"
found="" nfound=0 n=0
while IFS= read -r line; do
  start=$(printf '%s\n' "$line" | sed -n 's/.* : start= *\([0-9][0-9]*\),.*/\1/p')
  size=$(printf '%s\n' "$line" | sed -n 's/.*[ ,]size= *\([0-9][0-9]*\),.*/\1/p')
  [ -n "$start" ] || continue
  n=$((n + 1))
  name=$(printf '%s\n' "$line" | sed -n 's/.*name="\([^"]*\)".*/\1/p')
  off=$((start * SECT))
  label=$(mlabel -s -i "$IMG@@$off" :: 2>/dev/null | sed -n 's/^ *Volume label is \(.*\)$/\1/p' | sed 's/ *$//') || label=""
  printf '  p%d  offset %d  size %d MiB  GPT name "%s"  FAT label "%s"\n' "$n" "$off" $((size * SECT / 1048576)) "$name" "${label:-none}"
  for l in $LABELS; do
    if [ "$label" = "$l" ]; then found="$off $label p$n"; nfound=$((nfound + 1)); fi
  done
done <<EOF
$(printf '%s\n' "$dump" | grep ' : start=')
EOF
[ "$n" -gt 0 ] || die "$IMG has no partitions"
[ "$nfound" -gt 0 ] || die "no FAT partition labelled GBOS or GBOSSYS in $IMG: not a gbOS86 image (or not a finished one)"
[ "$nfound" = 1 ] || die "$nfound FAT partitions are labelled GBOS/GBOSSYS in $IMG: refusing to guess which one is gbOS86's"
read -r OFF LABEL PART <<EOF
$found
EOF
VOL="$IMG@@$OFF"
mdir -i "$VOL" ::/gbos/super.img >/dev/null 2>&1 || die "the $LABEL volume ($PART) has no ::/gbos/super.img: not a finished gbOS86 image"
# gbOS86's boot hook (gbos/hook.sh) only installs gbos/apps/*.apk through gbos/apps_install.sh; without either the APK
# would sit on the volume and silently never be installed.
for f in hook.sh apps_install.sh; do
  mdir -i "$VOL" "::/gbos/$f" >/dev/null 2>&1 \
    || die "the $LABEL volume ($PART) has no ::/gbos/$f: this gbOS86 image does not install gbos/apps/*.apk"
done
say "gbOS86 volume: $PART, FAT label $LABEL, offset $OFF bytes; ::/gbos/super.img, hook.sh and apps_install.sh present"

DEST=::/gbos/apps/$TARGET_NAME
TMPD=$(mktemp -d)
trap 'rm -rf "$TMPD"' EXIT
have_dir=0; mdir -i "$VOL" ::/gbos/apps >/dev/null 2>&1 && have_dir=1
same=0
if [ "$have_dir" = 1 ] && mcopy -n -i "$VOL" "$DEST" "$TMPD/old.apk" >/dev/null 2>&1; then
  if [ "$(sha "$TMPD/old.apk")" = "$APK_HASH" ]; then
    same=1; say "$DEST already exists with the same SHA-256"
  else
    say "$DEST already exists (another build): it will be replaced"
  fi
fi
SUMFILE="$IMG.sha256"
# gbOS86's NAME.img.sha256 is the reference checked before flashing. If the image no longer matches it (incomplete
# copy, damaged file, changed since it was built), stop here: regenerating it would make a bad image pass.
if [ -f "$SUMFILE" ]; then
  say "Checking $(basename "$IMG") against $(basename "$SUMFILE") (reads the whole image)..."
  old=$(awk 'NR == 1 { print tolower($1) }' "$SUMFILE")
  [ "$old" = "$(sha "$IMG")" ] || die "$IMG does not match $SUMFILE (incomplete copy, damaged, or changed since it was built): not touching it. Rebuild the image, or delete the stale $(basename "$SUMFILE") if you know why it differs"
  say "Image: SHA-256 matches $(basename "$SUMFILE")"
fi

# ------------------------------------------------------------------ plan / dry run
say ""
say "Plan:"
if [ "$have_dir" = 0 ]; then say "  - create ::/gbos/apps on the $LABEL volume"; fi
if [ "$same" = 1 ]; then
  say "  - nothing to copy: $DEST already holds this APK ($APK_HASH)"
else
  say "  - copy $(basename "$APK") ($APK_HASH) to $DEST and read it back"
  if [ -f "$SUMFILE" ]; then say "  - regenerate $(basename "$SUMFILE") (the image changes)"; fi
fi
if [ "$DRY" = 1 ]; then
  say ""
  say "(dry run: nothing changed)"
  exit 0
fi
if [ "$same" = 0 ]; then
  # On Linux gbOS86 assembles the image inside docker, so dist/*.img can be owned by root. Fix the owner, never run this as root.
  [ -w "$IMG" ] || die "$IMG is not writable by you (built in docker as root?): run 'sudo chown \"\$(id -u):\$(id -g)\" $IMG' and try again"
  if [ -f "$SUMFILE" ] && [ ! -w "$SUMFILE" ]; then die "cannot rewrite $SUMFILE (not writable by you): fix its owner first"; fi
fi

# ------------------------------------------------------------------ apply
if [ "$same" = 0 ]; then
  if [ "$have_dir" = 0 ]; then
    mmd -i "$VOL" ::/gbos/apps || die "could not create ::/gbos/apps on the $LABEL volume"
  fi
  mcopy -o -i "$VOL" "$APK" "$DEST" || die "copying the APK to $DEST failed (volume full?)"
  rm -f "$TMPD/back.apk"
  mcopy -n -i "$VOL" "$DEST" "$TMPD/back.apk" || die "could not read $DEST back from the image"
  back=$(sha "$TMPD/back.apk")
  [ "$back" = "$APK_HASH" ] || die "read-back mismatch: $DEST has SHA-256 $back, not $APK_HASH (the image may be damaged; rebuild it)"
  say "Copied and verified: $DEST ($APK_HASH)"
  if [ -f "$SUMFILE" ]; then
    # Same format gbOS86's make_gbos86_image.sh writes: "sha256sum NAME.img > NAME.img.sha256" from the image's folder.
    ( cd "$(dirname "$IMG")" && sha256sum "$(basename "$IMG")" > "$(basename "$IMG").sha256" ) || die "could not regenerate $SUMFILE"
    say "Regenerated $SUMFILE (the image changed): $(cut -c1-64 "$SUMFILE")"
  fi
else
  say "Nothing changed: the image already holds this APK."
fi

cat <<EOF

Done. Next steps (not tested on a device):
  * Flash the image as gbOS86's README says and boot it. At first boot (sys.boot_completed) gbOS86 installs
    ExperienceDesktopKit.apk as a normal app; open "Experience UI Desktop Kit" and apply the branding there.
  * After a gbOS86 over-the-air update the app stays installed (it lives in /data), although the update may
    delete ExperienceDesktopKit.apk from gbos/apps/ on the stick. Run this script again on a new image if you want it there.
  * Never use gbOS86's --auto, DEVICE_MODEL or DEVICE_SERIAL for branding: they change the device identity
    (ro.product.*, ro.serialno). The Desktop Kit changes only the device name, wallpaper and accent colour.
EOF
