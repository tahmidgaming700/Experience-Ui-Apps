#!/usr/bin/env bash
#
# GPL corresponding source of the kernel Experience Desktop OS ships (the base's, unmodified):
# a git archive of the commit pinned in desktop-os/base.lock (kernel_source_url, kernel_source_ref), plus
# a git archive of every git submodule of that commit at the commit the kernel tree records (KernelSU,
# built in with CONFIG_KSU=y, is one: base.lock pins it as kernelsu_source_url/kernelsu_source_ref, and a
# different recorded commit or an unarchivable submodule stops the script).
#
#   kernel_source.sh --lock desktop-os/base.lock --out DIR [--kernel BASE_KERNEL]
#
# With --kernel (the base ISO's /kernel), the build configuration embedded in that kernel (IKCONFIG) is
# extracted (scripts/desktopos/ikconfig.py, same method as the kernel's scripts/extract-ikconfig) and
# written next to the tarball.
#
# Writes DIR/ExperienceDesktopOS-<version>-kernel-source-<kernel_release>.tar.xz (version: the VERSION file
# next to the lock, i.e. desktop-os/VERSION) and checks that the archived
# Makefile is the release the base kernel reports (VERSION.PATCHLEVEL.SUBLEVEL) and that its
# localversion file matches.
set -euo pipefail
LOCK="" OUT="" KERNEL=""
while [[ $# -gt 0 ]]; do
  case $1 in
    --lock) LOCK=$2; shift 2 ;;
    --out) OUT=$2; shift 2 ;;
    --kernel) KERNEL=$(realpath "$2"); shift 2 ;;
    *) echo "kernel_source: unknown argument $1" >&2; exit 2 ;;
  esac
done
[[ -f $LOCK && -n $OUT ]] || { echo "usage: kernel_source.sh --lock base.lock --out DIR" >&2; exit 2; }
get() { sed -n "s/^$1=//p" "$LOCK" | sed -n 1p; }
VFILE=$(dirname "$LOCK")/VERSION
[[ -f $VFILE ]] || { echo "kernel_source: $VFILE is missing" >&2; exit 2; }
VERSION=$(tr -d '[:space:]' < "$VFILE")
[[ $VERSION =~ ^[0-9]+(\.[0-9]+){1,3}$ ]] || { echo "kernel_source: bad version '$VERSION'" >&2; exit 2; }
url=$(get kernel_source_url); ref=$(get kernel_source_ref); rel=$(get kernel_release)
[[ $ref =~ ^[0-9a-f]{40}$ ]] || { echo "kernel_source: kernel_source_ref must be a full commit id" >&2; exit 1; }
mkdir -p "$OUT"; OUT=$(realpath "$OUT")
G=$(mktemp -d); trap 'rm -rf "$G"' EXIT
git -C "$G" init -q
ok=0
for t in 1 2 3 4; do
  if timeout 1800 git -C "$G" fetch -q --depth 1 "$url" "$ref"; then ok=1; break; fi
  echo "fetch retry $t"; sleep $((t * 20))
done
[[ $ok == 1 ]] || { echo "kernel_source: cannot fetch $ref from $url" >&2; exit 1; }
[[ $(git -C "$G" rev-parse FETCH_HEAD) == "$ref" ]] || { echo "kernel_source: fetched commit differs" >&2; exit 1; }
git -C "$G" show "$ref:Makefile" > "$G/Makefile.pinned"
mk=$(sed -n '1,8p' "$G/Makefile.pinned")
v=$(awk '/^VERSION =/{print $3}' <<<"$mk").$(awk '/^PATCHLEVEL =/{print $3}' <<<"$mk").$(awk '/^SUBLEVEL =/{print $3}' <<<"$mk")
lv=$(git -C "$G" show "$ref:localversion" 2>/dev/null | tr -d '\n' || true)
[[ $rel == "$v"* && $rel == *"$lv" ]] || { echo "kernel_source: $ref is $v$lv, the base kernel is $rel" >&2; exit 1; }
name=ExperienceDesktopOS-$VERSION-kernel-source-$rel
git -C "$G" archive --format=tar --prefix="$name/" -o "$G/src.tar" "$ref"
# submodules: git archive leaves them out (an empty directory), so archive each one at its recorded commit
git -C "$G" show "$ref:.gitmodules" > "$G/gitmodules" 2>/dev/null || : > "$G/gitmodules"
subs=$(git -C "$G" ls-tree -r "$ref" | awk '$1 == "160000" && $2 == "commit" {print $3 "\t" $4}')
ksu_url=$(get kernelsu_source_url); ksu_ref=$(get kernelsu_source_ref)
sub_lines=""
while IFS=$'\t' read -r scommit spath; do
  [[ -n $scommit ]] || continue
  [[ $spath =~ ^[A-Za-z0-9._/-]+$ && $scommit =~ ^[0-9a-f]{40}$ ]] || { echo "kernel_source: odd submodule $spath" >&2; exit 1; }
  sname=$(git config -f "$G/gitmodules" --get-regexp '^submodule\..*\.path$' | awk -v p="$spath" '$2 == p {print $1}' | sed 's/^submodule\.//; s/\.path$//' | head -1)
  surl=$(git config -f "$G/gitmodules" --get "submodule.$sname.url" || true)
  [[ $surl =~ ^https:// ]] || { echo "kernel_source: no https URL for submodule $spath" >&2; exit 1; }
  if [[ $spath == KernelSU ]]; then
    [[ $surl == "$ksu_url" && $scommit == "$ksu_ref" ]] \
      || { echo "kernel_source: KernelSU is $surl $scommit, base.lock pins $ksu_url $ksu_ref" >&2; exit 1; }
  fi
  S=$G/sub-${spath//\//_}; git init -q "$S"
  ok=0
  for t in 1 2 3; do
    if timeout 900 git -C "$S" fetch -q --depth 1 "$surl" "$scommit"; then ok=1; break; fi
    echo "submodule fetch retry $t"; sleep $((t * 20))
  done
  [[ $ok == 1 && $(git -C "$S" rev-parse FETCH_HEAD) == "$scommit" ]] || { echo "kernel_source: cannot fetch $spath $scommit" >&2; exit 1; }
  if [[ -n $(git -C "$S" ls-tree -r "$scommit" | awk '$1 == "160000"') ]]; then
    echo "kernel_source: nested submodules in $spath are not supported" >&2; exit 1
  fi
  git -C "$S" archive --format=tar --prefix="$name/$spath/" -o "$S/sub.tar" "$scommit"
  tar --concatenate -f "$G/src.tar" "$S/sub.tar"
  grep -q "^$name/$spath/." <<<"$(tar -tf "$G/src.tar")" || { echo "kernel_source: $spath not in the tarball" >&2; exit 1; }
  sub_lines+="submodule:  $spath = $surl commit $scommit (git archive, in $spath/)"$'\n'
  rm -rf "$S"
done <<<"$subs"
[[ -z $ksu_ref || $sub_lines == *"KernelSU = "* ]] || { echo "kernel_source: base.lock pins KernelSU but the kernel tree has no KernelSU submodule" >&2; exit 1; }
xz -T0 -6 < "$G/src.tar" > "$OUT/$name.tar.xz"
cfgnote="the base's own kernel configuration (CONFIG_LOCALVERSION=\"-gloria\"), readable from /proc/config.gz"
if [[ -n $KERNEL ]]; then
  python3 "$(dirname "${BASH_SOURCE[0]}")/ikconfig.py" "$KERNEL" > "$OUT/$name.config" \
    || { echo "kernel_source: no IKCONFIG in $KERNEL" >&2; exit 1; }
  grep -q '^CONFIG_LOCALVERSION="-gloria"$' "$OUT/$name.config" || { echo "kernel_source: unexpected kernel config" >&2; exit 1; }
  if grep -q '^CONFIG_KSU=y$' "$OUT/$name.config" && [[ $sub_lines != *"KernelSU = "* ]]; then
    echo "kernel_source: the kernel has CONFIG_KSU=y but no KernelSU source was archived" >&2; exit 1
  fi
  cfgnote="$name.config (the configuration embedded in the shipped kernel, CONFIG_IKCONFIG)"
fi
cat > "$OUT/$name.txt" <<EOF
Kernel source for Experience Desktop OS $VERSION (base kernel $rel, shipped unmodified)
repository: $url
commit:     $ref ($(get kernel_source_branch))
archive:    git archive of that commit ($name.tar.xz)
${sub_lines}build config: $cfgnote
EOF
ls -l "$OUT/$name.tar.xz"
