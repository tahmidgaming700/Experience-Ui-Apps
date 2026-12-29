#!/usr/bin/env bash
# Build "Altura Kernel for Huawei Y9 2019" (JKM, EMUI 9.1, Kirin 710).
#
# Steps: fetch and verify the pinned kernel source, toolchain and mkbootimg
# (mobile/y9-kernel/kernel.lock), apply the profile's patch series, merge the
# profile's config fragments into the tree's defconfig, build Image.gz, pack it
# into a Huawei "kernel" partition image with the profile's header JSON, write
# kernel-build.json and run check.py.
#
# Profiles (mobile/y9-kernel/profiles/<name>.conf, KEY=VALUE, no shell eval):
#   android  (default) Altura Kernel 1.0: config/altura.fragment, bootimg.json,
#            AlturaKernel-Y9-1.0-JKM.img. Same .config and header as 1.0.
#   os       Altura OS Mobile kernel 4.9.148-altura-os: altura.fragment +
#            os.fragment + a generated initramfs.fragment, patches/os.series,
#            bootimg-os.json, our initramfs (INITRAMFS_CPIO) built in.
#
# Environment (all optional unless noted):
#   Y9_PROFILE      android | os                              default: android
#   INITRAMFS_CPIO  absolute path of a newc cpio; REQUIRED when the profile has NEEDS_INITRAMFS=1
#   Y9_WORK   work directory (downloads, source, objects)  default: $RUNNER_TEMP/y9-kernel or /tmp/y9-kernel
#   Y9_DIST   output directory              default: <repo>/out/y9-kernel (android), <repo>/out/y9-os-kernel (os)
#   JOBS      parallel make jobs                            default: nproc
#   Y9_KEEP_TREES=1  keep the unpacked source and object trees after the build
#
# Needs on the host: bash, curl, tar, gzip, make, gcc, bc, bison, flex, perl,
# python3, ccache (optional) and /usr/bin/python (the AOSP GCC 4.9 compiler
# wrapper starts with "#!/usr/bin/python"; on Ubuntu install python-is-python3).
# The os profile needs gzip (or lz4 if a profile ever turns RD_GZIP off) for the
# embedded initramfs.
set -euo pipefail

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
CONF_DIR=$REPO/mobile/y9-kernel
LOCK=$CONF_DIR/kernel.lock
TREEHASH=$REPO/scripts/y9-kernel/treehash.py
CHECK=$REPO/scripts/y9-kernel/check.py
HALIUM_CHECK=$REPO/scripts/y9-kernel/halium_check.py
# The packing arguments are proven against the tree's prebuilt image with the
# 1.0 header (bootimg.json), whatever the profile.
REF_BOOTIMG_JSON=$CONF_DIR/bootimg.json

log() { printf '\n=== %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# --- read KEY=VALUE files (kernel.lock, profiles; no shell evaluation) -------
declare -A L P
while IFS= read -r line || [[ -n "$line" ]]; do
  [[ "$line" =~ ^([A-Z0-9_]+)=(.*)$ ]] || continue
  L[${BASH_REMATCH[1]}]=${BASH_REMATCH[2]}
done < "$LOCK"

# --- profile --------------------------------------------------------------------
PROFILE=${Y9_PROFILE:-android}
[[ "$PROFILE" =~ ^[a-z0-9]+$ ]] || die "bad Y9_PROFILE '$PROFILE'"
PROFILE_FILE=$CONF_DIR/profiles/$PROFILE.conf
[[ -f "$PROFILE_FILE" ]] || die "no profile file $PROFILE_FILE"
while IFS= read -r line || [[ -n "$line" ]]; do
  [[ "$line" =~ ^([A-Z0-9_]+)=(.*)$ ]] || continue
  P[${BASH_REMATCH[1]}]=${BASH_REMATCH[2]}
done < "$PROFILE_FILE"
for k in FRAGMENTS SERIES BOOTIMG_JSON OUTPUT_IMAGE EXPECT_RELEASE_SUFFIX CHECK_PROFILE \
         NEEDS_INITRAMFS CHANGES_NAME VERSION; do
  [[ -n "${P[$k]:-}" ]] || die "profile $PROFILE has no $k"
done
[[ "${P[NEEDS_INITRAMFS]}" == 0 || "${P[NEEDS_INITRAMFS]}" == 1 ]] || die "profile $PROFILE: NEEDS_INITRAMFS must be 0 or 1"
BOOTIMG_JSON=$CONF_DIR/${P[BOOTIMG_JSON]}
SERIES=$CONF_DIR/${P[SERIES]}
read -r -a FRAG_NAMES <<<"${P[FRAGMENTS]}"
FRAGMENTS=()
for f in "${FRAG_NAMES[@]}"; do
  [[ -f "$CONF_DIR/$f" ]] || die "profile $PROFILE: fragment $f not found"
  FRAGMENTS+=("$CONF_DIR/$f")
done
[[ -f "$BOOTIMG_JSON" ]] || die "profile $PROFILE: $BOOTIMG_JSON not found"
[[ -f "$SERIES" ]] || die "profile $PROFILE: $SERIES not found"
NEEDS_INITRAMFS=${P[NEEDS_INITRAMFS]}

WORK=${Y9_WORK:-${RUNNER_TEMP:-/tmp}/y9-kernel}
if [[ "$PROFILE" == android ]]; then
  DIST=${Y9_DIST:-$REPO/out/y9-kernel}
else
  DIST=${Y9_DIST:-$REPO/out/y9-$PROFILE-kernel}
fi
JOBS=${JOBS:-$(nproc)}
log "profile $PROFILE ($PROFILE_FILE)"

INITRAMFS_IN=
if [[ "$NEEDS_INITRAMFS" == 1 ]]; then
  INITRAMFS_IN=${INITRAMFS_CPIO:-}
  [[ -n "$INITRAMFS_IN" ]] || die "profile $PROFILE needs INITRAMFS_CPIO=<absolute path of the initramfs cpio>"
  [[ "$INITRAMFS_IN" == /* ]] || die "INITRAMFS_CPIO must be an absolute path: $INITRAMFS_IN"
  [[ -f "$INITRAMFS_IN" && -s "$INITRAMFS_IN" ]] || die "INITRAMFS_CPIO $INITRAMFS_IN is not a file"
  [[ "$(head -c 6 "$INITRAMFS_IN")" == 070701 ]] || die "INITRAMFS_CPIO $INITRAMFS_IN is not an uncompressed newc cpio (070701)"
fi
for k in SOURCE_TARBALL_URL SOURCE_TARBALL_NAME SOURCE_TARBALL_SHA256 SOURCE_TARBALL_TOPDIR \
         SOURCE_REPO SOURCE_COMMIT DEFCONFIG KERNEL_BASE_VERSION OUTPUT_IMAGE ALTURA_KERNEL_VERSION \
         TOOLCHAIN_URL TOOLCHAIN_COMMIT TOOLCHAIN_CONTENT_SHA256 TOOLCHAIN_CROSS_COMPILE \
         MKBOOTIMG_URL MKBOOTIMG_COMMIT MKBOOTIMG_CONTENT_SHA256 REFERENCE_IMAGE REFERENCE_IMAGE_SHA256; do
  [[ -n "${L[$k]:-}" ]] || die "kernel.lock has no $k"
done

# --- host checks --------------------------------------------------------------
for t in curl tar gzip make gcc bc bison flex perl python3 sha256sum patch strings cmp; do
  command -v "$t" >/dev/null || die "missing host tool: $t"
done
[[ -x /usr/bin/python ]] || die "/usr/bin/python is missing (the AOSP GCC wrapper needs it); on Ubuntu: sudo apt-get install python-is-python3"

mkdir -p "$WORK/dl" "$DIST"
WORK=$(cd "$WORK" && pwd)
DIST=$(cd "$DIST" && pwd)

fetch() { # url dest
  local url=$1 dest=$2
  curl -fL --retry 5 --retry-delay 5 --connect-timeout 30 -o "$dest.part" "$url"
  mv "$dest.part" "$dest"
}

# Fetch an AOSP "+archive" tarball and check the content hash of what it holds.
fetch_tree() { # name url commit content_sha256 -> prints directory
  local name=$1 url=$2 commit=$3 want=$4
  local dir=$WORK/$name-$commit
  if [[ -f "$dir.verified" && "$(cat "$dir.verified")" == "$want" && -d "$dir" ]]; then
    echo "$dir"; return
  fi
  rm -rf "$dir" "$dir.tmp" "$dir.verified"
  mkdir -p "$dir.tmp"
  fetch "$url" "$WORK/dl/$name.tar.gz" >&2
  tar -xzf "$WORK/dl/$name.tar.gz" -C "$dir.tmp"
  rm -f "$WORK/dl/$name.tar.gz"
  local got
  got=$(python3 -I "$TREEHASH" "$dir.tmp")
  [[ "$got" == "$want" ]] || die "$name content hash $got does not match kernel.lock $want"
  mv "$dir.tmp" "$dir"
  echo "$want" > "$dir.verified"
  echo "$dir"
}

# --- 1. kernel source ---------------------------------------------------------
log "kernel source ${L[SOURCE_REPO]} @ ${L[SOURCE_COMMIT]}"
SRC_TGZ=$WORK/dl/${L[SOURCE_TARBALL_NAME]}
if [[ ! -f "$SRC_TGZ" ]] || ! echo "${L[SOURCE_TARBALL_SHA256]}  $SRC_TGZ" | sha256sum -c --status; then
  fetch "${L[SOURCE_TARBALL_URL]}" "$SRC_TGZ"
fi
echo "${L[SOURCE_TARBALL_SHA256]}  $SRC_TGZ" | sha256sum -c - || die "kernel source tarball sha256 mismatch"

# --- 2. toolchain and mkbootimg ----------------------------------------------
log "toolchain ${L[TOOLCHAIN_NAME]:-gcc} @ ${L[TOOLCHAIN_COMMIT]}"
TC=$(fetch_tree toolchain "${L[TOOLCHAIN_URL]}" "${L[TOOLCHAIN_COMMIT]}" "${L[TOOLCHAIN_CONTENT_SHA256]}")
log "mkbootimg @ ${L[MKBOOTIMG_COMMIT]}"
MKB=$(fetch_tree mkbootimg "${L[MKBOOTIMG_URL]}" "${L[MKBOOTIMG_COMMIT]}" "${L[MKBOOTIMG_CONTENT_SHA256]}")

export PATH=$TC/bin:$PATH
export ARCH=arm64
CROSS=${L[TOOLCHAIN_CROSS_COMPILE]}
export CROSS_COMPILE=$CROSS
GCC_VERSION=$("${CROSS}gcc" -dumpversion 2>/dev/null)
GCC_BANNER=$("${CROSS}gcc" --version 2>/dev/null | head -n1)
log "compiler: $GCC_BANNER"

# --- 3. unpack and patch ------------------------------------------------------
SRC=$WORK/src
OBJ=$WORK/obj
log "unpacking source to $SRC"
rm -rf "${SRC:?}" "${WORK:?}/${L[SOURCE_TARBALL_TOPDIR]}"
tar -xzf "$SRC_TGZ" -C "$WORK"
mv "$WORK/${L[SOURCE_TARBALL_TOPDIR]}" "$SRC"
grep -q "^SUBLEVEL = ${L[KERNEL_BASE_VERSION]##*.}$" "$SRC/Makefile" || die "source is not Linux ${L[KERNEL_BASE_VERSION]}"
REF_IMG=$SRC/${L[REFERENCE_IMAGE]}
echo "${L[REFERENCE_IMAGE_SHA256]}  $REF_IMG" | sha256sum -c - || die "reference image sha256 mismatch"

PATCHES=()
while IFS= read -r p || [[ -n "$p" ]]; do
  p=${p%%#*}; p=${p//[[:space:]]/}
  [[ -n "$p" ]] && PATCHES+=("$p")
done < "$SERIES"
PATCH_LIST="${PATCHES[*]:-}"
for p in ${PATCHES[@]+"${PATCHES[@]}"}; do
  log "patch $p"
  patch -d "$SRC" -p1 --forward --batch < "$CONF_DIR/patches/$p"
done

# --- 4. config ----------------------------------------------------------------
rm -rf "$OBJ" "$WORK/obj-plain"
mkdir -p "$OBJ"
# os profile: the initramfs goes into the object tree and is named by a path
# relative to it (IKCONFIG embeds CONFIG_INITRAMFS_SOURCE, so no host path).
INITRAMFS_SOURCE=
if [[ "$NEEDS_INITRAMFS" == 1 ]]; then
  INITRAMFS_SOURCE=altura-initramfs.cpio
  cp "$INITRAMFS_IN" "$OBJ/$INITRAMFS_SOURCE"
  printf '%s\n' "# Generated by scripts/y9-kernel/build.sh from INITRAMFS_CPIO." \
    "CONFIG_INITRAMFS_SOURCE=\"$INITRAMFS_SOURCE\"" \
    "CONFIG_INITRAMFS_ROOT_UID=0" "CONFIG_INITRAMFS_ROOT_GID=0" > "$WORK/initramfs.fragment"
  FRAGMENTS+=("$WORK/initramfs.fragment")
fi
FRAG_LIST=$(for f in "${FRAGMENTS[@]}"; do basename "$f"; done | paste -sd' ')
log "config: ${L[DEFCONFIG]} + $FRAG_LIST"
MERGE_LOG=$WORK/merge_config.log
# Same first step as the tree's Build_kernel.sh ("make <defconfig>"), then our
# fragments on top in order (merge only; a later fragment wins for a key), then
# olddefconfig. This keeps every other value exactly as in the tree's own builds.
make -s -C "$SRC" O="$OBJ" "${L[DEFCONFIG]}" >/dev/null
( cd "$SRC" && scripts/kconfig/merge_config.sh -m -O "$OBJ" "$OBJ/.config" "${FRAGMENTS[@]}" ) 2>&1 | tee "$MERGE_LOG"
make -s -C "$SRC" O="$OBJ" olddefconfig >/dev/null
# The effective fragment lines: for a key set by several fragments the last one
# wins. KEYS keeps the first-seen order.
declare -A EFFECTIVE EFF_FROM
KEYS=()
for f in "${FRAGMENTS[@]}"; do
  fname=$(basename "$f")
  while IFS= read -r opt || [[ -n "$opt" ]]; do
    key=
    if [[ "$opt" =~ ^#\ (CONFIG_[A-Za-z0-9_]+)\ is\ not\ set$ ]]; then
      key=${BASH_REMATCH[1]}
    elif [[ "$opt" =~ ^(CONFIG_[A-Za-z0-9_]+)= ]]; then
      key=${BASH_REMATCH[1]}
    fi
    [[ -n "$key" ]] || continue
    [[ -n "${EFFECTIVE[$key]+x}" ]] || KEYS+=("$key")
    EFFECTIVE[$key]=$opt
    EFF_FROM[$key]=$fname
  done < "$f"
done
# The tree's defconfig itself has a few lines that Kconfig drops (merge_config.sh
# reports them too); only the options of our fragments must survive exactly.
for key in "${KEYS[@]}"; do
  opt=${EFFECTIVE[$key]}
  if [[ "$opt" == "# "* ]]; then
    ! grep -q "^$key=" "$OBJ/.config" || die "$key is set in .config, ${EFF_FROM[$key]} wants it off"
  else
    grep -qxF "$opt" "$OBJ/.config" || die "'$opt' from ${EFF_FROM[$key]} is not in .config"
  fi
done
# Which compressor the kernel build uses for the embedded cpio: usr/Makefile
# assigns suffix_$(CONFIG_RD_*) in the order bzip2, lzma, xz, lzo, lz4, gzip, so
# the LAST enabled one in that list wins (gzip here, because RD_GZIP=y), and
# scripts/gen_initramfs_list.sh silently falls back if the tool is missing.
EXPECT_COMPRESSION=
if [[ -n "$INITRAMFS_SOURCE" ]]; then
  grep -qxF "CONFIG_INITRAMFS_SOURCE=\"$INITRAMFS_SOURCE\"" "$OBJ/.config" || die "CONFIG_INITRAMFS_SOURCE did not stick"
  for rd in BZIP2:bz2 LZMA:lzma XZ:xz LZO:lzo LZ4:lz4 GZIP:gz; do
    if grep -qx "CONFIG_RD_${rd%%:*}=y" "$OBJ/.config"; then EXPECT_COMPRESSION=${rd##*:}; fi
  done
  case "$EXPECT_COMPRESSION" in
    gz) command -v gzip >/dev/null || die "the embedded initramfs needs gzip" ;;
    lz4) command -v lz4 >/dev/null || die "the embedded initramfs is lz4 (RD_LZ4 without RD_GZIP) and needs the lz4 tool (Ubuntu: sudo apt-get install lz4); without it the kernel build would silently fall back to another compressor" ;;
    *) die "the embedded initramfs would use '${EXPECT_COMPRESSION:-none}'; this build supports only gzip or lz4 (RD_GZIP/RD_LZ4)" ;;
  esac
  echo "embedded initramfs compressor: $EXPECT_COMPRESSION"
fi
# The tree's own config, unchanged, to record exactly what our fragment changed.
make -s -C "$SRC" O="$WORK/obj-plain" "${L[DEFCONFIG]}" >/dev/null
CONFIG_DIFF=$(diff <(grep -v '^#\( Linux\| Automatically\|$\)' "$WORK/obj-plain/.config") \
                   <(grep -v '^#\( Linux\| Automatically\|$\)' "$OBJ/.config") | grep '^[<>]' || true)
rm -rf "$WORK/obj-plain"
printf 'config changes vs %s:\n%s\n' "${L[DEFCONFIG]}" "$CONFIG_DIFF"
# Stay conservative: only options named in one of our fragments may differ.
while IFS= read -r d; do
  [[ -n "$d" ]] || continue
  # menu comment lines (e.g. "# Console display driver support") name no option
  opt=$(grep -o 'CONFIG_[A-Za-z0-9_]*' <<<"$d" | head -n1 || true)
  [[ -n "$opt" ]] || continue
  [[ -n "${EFFECTIVE[$opt]+x}" ]] || die "config option $opt changed but is not named in any fragment ($FRAG_LIST): $d"
done <<<"$CONFIG_DIFF"

# --- 5. build -----------------------------------------------------------------
CC_CMD="${CROSS}gcc"
if command -v ccache >/dev/null; then
  CC_CMD="ccache ${CROSS}gcc"
  export CCACHE_BASEDIR=$WORK
  ccache -z >/dev/null || true
fi
export KBUILD_BUILD_USER=altura KBUILD_BUILD_HOST=altura-build
BUILD_LOG=$WORK/build.log
log "building with $JOBS jobs (log: $BUILD_LOG)"
START=$(date +%s)
# the AOSP GCC wrapper prints a deprecation notice on every call; drop it from the log
make -C "$SRC" O="$OBJ" -j"$JOBS" CC="$CC_CMD" 2>&1 \
  | grep --line-buffered -v -e 'deprecated in favor of Clang' -e '^Android in 2020-01' \
         -e 'GCC_4_9_DEPRECATION' -e '^$' | tee "$BUILD_LOG"
BUILD_SECONDS=$(( $(date +%s) - START ))
if command -v ccache >/dev/null; then ccache -s | head -n 8 || true; fi

IMAGE_GZ=$OBJ/arch/arm64/boot/Image.gz
[[ -s "$IMAGE_GZ" ]] || die "no Image.gz was built"
RELEASE=$(make -s -C "$SRC" O="$OBJ" kernelrelease 2>/dev/null | tail -n1)
WANT_RELEASE=${L[KERNEL_BASE_VERSION]}${P[EXPECT_RELEASE_SUFFIX]}
[[ "$RELEASE" == "$WANT_RELEASE" ]] || die "kernel release is '$RELEASE', expected $WANT_RELEASE"
BANNER=$(grep -m1 '^Linux version ' < <(strings "$OBJ/vmlinux") || true)
log "kernel release $RELEASE"

# --- 5b. embedded initramfs (os profile) ----------------------------------------
EMBEDDED=
INITRAMFS_COMPRESSION=
if [[ "$NEEDS_INITRAMFS" == 1 ]]; then
  mapfile -t ARCHIVES < <(find "$OBJ/usr" -maxdepth 1 -name 'initramfs_data.cpio.*' -type f | sort)
  [[ "${#ARCHIVES[@]}" == 1 ]] || die "expected exactly one usr/initramfs_data.cpio.* in the object tree, found ${#ARCHIVES[@]}"
  ARCHIVE=${ARCHIVES[0]}
  MAGIC=$(head -c 4 "$ARCHIVE" | od -An -tx1 | tr -d ' \n')
  case "$MAGIC" in
    02214c18) INITRAMFS_COMPRESSION=lz4; lz4 -dc < "$ARCHIVE" > "$WORK/embedded.cpio" ;;
    1f8b*)    INITRAMFS_COMPRESSION=gz;  gzip -dc < "$ARCHIVE" > "$WORK/embedded.cpio" ;;
    *)        die "embedded initramfs $ARCHIVE has an unknown format (magic $MAGIC; want lz4 legacy 02214c18 or gzip 1f8b)" ;;
  esac
  [[ "$INITRAMFS_COMPRESSION" == "$EXPECT_COMPRESSION" ]] || die "embedded initramfs is $INITRAMFS_COMPRESSION, expected $EXPECT_COMPRESSION"
  cmp "$WORK/embedded.cpio" "$INITRAMFS_IN" || die "the initramfs built into the kernel is not INITRAMFS_CPIO"
  rm -f "$WORK/embedded.cpio"
  EMBEDDED=$DIST/embedded-initramfs.$INITRAMFS_COMPRESSION
  rm -f "$DIST"/embedded-initramfs.*
  cp "$ARCHIVE" "$EMBEDDED"
  echo "embedded initramfs: $INITRAMFS_COMPRESSION, $(stat -c %s "$ARCHIVE") bytes, decompresses to INITRAMFS_CPIO byte for byte"
fi
[[ -s "$OBJ/System.map" ]] || die "no System.map was built"

# --- 6. pack ------------------------------------------------------------------
IMG=$DIST/${P[OUTPUT_IMAGE]}
log "packing $IMG"
mapfile -t MKARGS < <(python3 -I "$CHECK" --print-mkargs "$BOOTIMG_JSON")
mapfile -t REF_MKARGS < <(python3 -I "$CHECK" --print-mkargs "$REF_BOOTIMG_JSON")
[[ "${#MKARGS[@]}" -gt 10 && "${#REF_MKARGS[@]}" -gt 10 ]] || die "could not read the mkbootimg arguments"
# Pack with the tree's own tools/mkbootimg, the tool its Build_kernel.sh uses.
# (AOSP's current mkbootimg writes ramdisk/second load addresses as 0 when
# there is no ramdisk; the community images and the stock kernel keep them.)
# First prove the arguments: repacking the tree's own Image.gz must give its
# prebuilt enforcing image byte for byte.
python3 -I "$SRC/tools/mkbootimg" --kernel "$SRC/Image.gz" "${REF_MKARGS[@]}" --output "$WORK/repack-reference.img"
cmp "$WORK/repack-reference.img" "$REF_IMG" || die "packing arguments do not reproduce ${L[REFERENCE_IMAGE]}"
echo "repacking the tree's Image.gz reproduces ${L[REFERENCE_IMAGE]} byte for byte"
rm -f "$WORK/repack-reference.img" "$IMG"
python3 -I "$SRC/tools/mkbootimg" --kernel "$IMAGE_GZ" "${MKARGS[@]}" --output "$IMG"
# Independent parser: AOSP unpack_bootimg (pinned). The kernel inside must be our Image.gz.
# (not -I: the AOSP tools import modules from their own directory, which is content-pinned)
rm -rf "$WORK/unpacked"
python3 "$MKB/unpack_bootimg.py" --boot_img "$IMG" --out "$WORK/unpacked" | tee "$WORK/unpack_bootimg.txt"
cmp "$WORK/unpacked/kernel" "$IMAGE_GZ" || die "unpack_bootimg: kernel in the image is not our Image.gz"

CONFIG_OUT=$DIST/config-$RELEASE
cp "$OBJ/.config" "$CONFIG_OUT"
rm -f "$DIST/System.map"
if [[ "$PROFILE" == android ]]; then
  # flashing notes of the 1.0 kernel (the os kernel is installed by its own zips);
  # the 1.0 outputs stay exactly as they were (no System.map).
  cp "$REPO/docs/y9-kernel/FLASHING.txt" "$DIST/FLASHING.txt"
else
  cp "$OBJ/System.map" "$DIST/System.map"
fi

# os profile: Halium's kernel-config check with our allow-list.
if [[ "$PROFILE" == os ]]; then
  log "Halium check-kernel-config"
  python3 -I "$HALIUM_CHECK" --config "$CONFIG_OUT" --out "$DIST/halium-check.txt"
fi

# Our changes (fragments, patches, pins, header values, scripts) as one tarball.
CHANGES=$DIST/${P[CHANGES_NAME]}
tar -C "$REPO" --sort=name --owner=0 --group=0 --numeric-owner --mtime='2026-12-24 00:00Z' \
    -cf - mobile/y9-kernel scripts/y9-kernel | gzip -n > "$CHANGES"

# --- 7. kernel-build.json -----------------------------------------------------
sha() { sha256sum "$1" | cut -d' ' -f1; }
# fragment_sha256 stays the sha256 of the first fragment (altura.fragment);
# fragments lists every merged fragment with its sha256.
B_FRAGMENTS=$(for f in "${FRAGMENTS[@]}"; do printf '%s %s\n' "$(basename "$f")" "$(sha "$f")"; done)
B_INITRAMFS_SHA=; B_INITRAMFS_SIZE=0; B_EMBEDDED=; B_EMBEDDED_SHA=
if [[ "$NEEDS_INITRAMFS" == 1 ]]; then
  B_INITRAMFS_SHA=$(sha "$INITRAMFS_IN"); B_INITRAMFS_SIZE=$(stat -c %s "$INITRAMFS_IN")
  B_EMBEDDED=$(basename "$EMBEDDED"); B_EMBEDDED_SHA=$(sha "$EMBEDDED")
fi
export B_FRAGMENTS B_INITRAMFS_SHA B_INITRAMFS_SIZE B_EMBEDDED B_EMBEDDED_SHA
B_SYSTEM_MAP_SHA=$(sha "$OBJ/System.map")
export B_PROFILE=$PROFILE B_VERSION=${P[VERSION]} B_INITRAMFS_SOURCE=$INITRAMFS_SOURCE \
       B_INITRAMFS_COMPRESSION=$INITRAMFS_COMPRESSION B_SYSTEM_MAP_SHA
B_CONFIG_SHA=$(sha "$CONFIG_OUT"); B_FRAG_SHA=$(sha "${FRAGMENTS[0]}"); B_IMG_SHA=$(sha "$IMG")
B_IMG_SIZE=$(stat -c %s "$IMG"); B_KSHA=$(sha "$IMAGE_GZ"); B_KSIZE=$(stat -c %s "$IMAGE_GZ")
B_CHANGES=$(basename "$CHANGES"); B_CHANGES_SHA=$(sha "$CHANGES"); B_CONFIG_NAME=$(basename "$CONFIG_OUT")
export B_CONFIG_SHA B_FRAG_SHA B_IMG_SHA B_IMG_SIZE B_KSHA B_KSIZE B_CHANGES B_CHANGES_SHA B_CONFIG_NAME
export B_RELEASE=$RELEASE B_BANNER=$BANNER B_GCC_VERSION=$GCC_VERSION B_GCC_BANNER=$GCC_BANNER \
       B_IMG=$IMG B_SECONDS=$BUILD_SECONDS B_CONFIG_DIFF=$CONFIG_DIFF B_PATCHES=$PATCH_LIST B_JOBS=$JOBS
python3 -I - "$LOCK" "$DIST/kernel-build.json" <<'PY'
import json, os, platform, re, sys, datetime
lock = {}
for line in open(sys.argv[1]):
    m = re.match(r"^([A-Z0-9_]+)=(.*)$", line.rstrip("\n"))
    if m:
        lock[m.group(1)] = m.group(2)
E = os.environ
is_os = E["B_PROFILE"] == "os"
data = {
    "name": ("Altura OS Mobile for Huawei Y9 2019 - kernel" if is_os
             else "Altura Kernel for Huawei Y9 2019"),
    "version": E["B_VERSION"],
    "profile": E["B_PROFILE"],
    "device": "Huawei Y9 2019 (JKM, e.g. JKM-LX2), EMUI 9.1 firmware with a GSI",
    "kernel_release": E["B_RELEASE"],
    "linux_banner": E["B_BANNER"],
    "boot_tested": False,
    "boot_test_result": "Not tested on any phone. Only compiled; nobody has booted it.",
    "source": {
        "repo": lock["SOURCE_REPO"], "commit": lock["SOURCE_COMMIT"],
        "tarball_url": lock["SOURCE_TARBALL_URL"],
        "tarball_sha256": lock["SOURCE_TARBALL_SHA256"],
        "defconfig": lock["DEFCONFIG"],
    },
    "toolchain": {
        "name": lock["TOOLCHAIN_NAME"], "repo": lock["TOOLCHAIN_REPO"],
        "tag": lock["TOOLCHAIN_TAG"], "commit": lock["TOOLCHAIN_COMMIT"],
        "content_sha256": lock["TOOLCHAIN_CONTENT_SHA256"],
        "gcc_version": E["B_GCC_VERSION"], "gcc_banner": E["B_GCC_BANNER"],
    },
    "packing": {
        "tool": "tools/mkbootimg of the kernel source (as in its Build_kernel.sh)",
        "reference_image": lock["REFERENCE_IMAGE"],
        "reference_repack_byte_identical": True,
        "verified_with": "AOSP unpack_bootimg " + lock["MKBOOTIMG_REPO"] + " @ " + lock["MKBOOTIMG_COMMIT"],
    },
    "fragment_sha256": E["B_FRAG_SHA"],
    "fragments": [{"file": l.split()[0], "sha256": l.split()[1]}
                  for l in E["B_FRAGMENTS"].splitlines() if l.strip()],
    "config_file": E["B_CONFIG_NAME"],
    "config_sha256": E["B_CONFIG_SHA"],
    "config_changes_vs_defconfig": [l for l in E["B_CONFIG_DIFF"].splitlines() if l],
    "patches": E["B_PATCHES"].split(),
    "initramfs": ({"sha256": E["B_INITRAMFS_SHA"], "size": int(E["B_INITRAMFS_SIZE"]),
                   "embedded_file": E["B_EMBEDDED"], "embedded_sha256": E["B_EMBEDDED_SHA"]}
                  if is_os else None),
    "initramfs_source": E["B_INITRAMFS_SOURCE"] or None,
    "initramfs_compression": E["B_INITRAMFS_COMPRESSION"] or None,
    "system_map_sha256": E["B_SYSTEM_MAP_SHA"],
    "changes_tarball": {"file": E["B_CHANGES"], "sha256": E["B_CHANGES_SHA"]},
    "kernel_payload": {"file": "Image.gz", "size": int(E["B_KSIZE"]), "sha256": E["B_KSHA"]},
    "image": {"file": os.path.basename(E["B_IMG"]), "size": int(E["B_IMG_SIZE"]),
              "sha256": E["B_IMG_SHA"]},
    "build": {"seconds": int(E["B_SECONDS"]), "jobs": int(E["B_JOBS"]),
              "host": platform.platform(),
              "finished_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "github_run": (E.get("GITHUB_SERVER_URL", "") + "/" + E.get("GITHUB_REPOSITORY", "")
                             + "/actions/runs/" + E["GITHUB_RUN_ID"]) if E.get("GITHUB_RUN_ID") else None},
}
with open(sys.argv[2], "w") as f:
    json.dump(data, f, indent=2)
    f.write("\n")
PY

# --- 8. check -----------------------------------------------------------------
log "check (profile ${P[CHECK_PROFILE]})"
CHECK_EXTRA=()
if [[ "$NEEDS_INITRAMFS" == 1 ]]; then
  CHECK_EXTRA=(--embedded-initramfs "$EMBEDDED" --initramfs-cpio "$INITRAMFS_IN")
fi
python3 -I "$CHECK" --expected "$BOOTIMG_JSON" --img "$IMG" --config "$CONFIG_OUT" \
  --build-json "$DIST/kernel-build.json" --reference "$REF_IMG" \
  --base-version "${L[KERNEL_BASE_VERSION]}" --table "$DIST/header-compare.md" \
  --profile "${P[CHECK_PROFILE]}" ${CHECK_EXTRA[@]+"${CHECK_EXTRA[@]}"}

SUMS=("$(basename "$IMG")" "$(basename "$CONFIG_OUT")" kernel-build.json "$(basename "$CHANGES")")
case "$PROFILE" in
  android) SUMS+=(FLASHING.txt) ;;
  os)      SUMS+=(System.map "$(basename "$EMBEDDED")" halium-check.txt) ;;
  *)       SUMS+=(System.map) ;;  # permissive and any future non-os profile: System.map only
esac
( cd "$DIST" && sha256sum "${SUMS[@]}" > SHA256SUMS )
cat "$DIST/SHA256SUMS"

if [[ "${Y9_KEEP_TREES:-0}" != 1 ]]; then
  rm -rf "$SRC" "$OBJ"
fi
log "done: $IMG ($RELEASE, built in ${BUILD_SECONDS}s)"
