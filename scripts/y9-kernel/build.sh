#!/usr/bin/env bash
# Build "Altura Kernel for Huawei Y9 2019" (JKM, EMUI 9.1, Kirin 710).
#
# Steps: fetch and verify the pinned kernel source, toolchain and mkbootimg
# (mobile/y9-kernel/kernel.lock), apply mobile/y9-kernel/patches, merge
# mobile/y9-kernel/config/altura.fragment into the tree's defconfig, build
# Image.gz, pack it into a Huawei "kernel" partition image with the header in
# mobile/y9-kernel/bootimg.json, write kernel-build.json and run check.py.
#
# Environment (all optional):
#   Y9_WORK   work directory (downloads, source, objects)  default: $RUNNER_TEMP/y9-kernel or /tmp/y9-kernel
#   Y9_DIST   output directory                              default: <repo>/out/y9-kernel
#   JOBS      parallel make jobs                            default: nproc
#   Y9_KEEP_TREES=1  keep the unpacked source and object trees after the build
#
# Needs on the host: bash, curl, tar, gzip, make, gcc, bc, bison, flex, perl,
# python3, ccache (optional) and /usr/bin/python (the AOSP GCC 4.9 compiler
# wrapper starts with "#!/usr/bin/python"; on Ubuntu install python-is-python3).
set -euo pipefail

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
CONF_DIR=$REPO/mobile/y9-kernel
LOCK=$CONF_DIR/kernel.lock
BOOTIMG_JSON=$CONF_DIR/bootimg.json
FRAGMENT=$CONF_DIR/config/altura.fragment
SERIES=$CONF_DIR/patches/series
TREEHASH=$REPO/scripts/y9-kernel/treehash.py
CHECK=$REPO/scripts/y9-kernel/check.py

WORK=${Y9_WORK:-${RUNNER_TEMP:-/tmp}/y9-kernel}
DIST=${Y9_DIST:-$REPO/out/y9-kernel}
JOBS=${JOBS:-$(nproc)}

log() { printf '\n=== %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# --- read kernel.lock (KEY=VALUE lines, no shell evaluation) -----------------
declare -A L
while IFS= read -r line || [[ -n "$line" ]]; do
  [[ "$line" =~ ^([A-Z0-9_]+)=(.*)$ ]] || continue
  L[${BASH_REMATCH[1]}]=${BASH_REMATCH[2]}
done < "$LOCK"
for k in SOURCE_TARBALL_URL SOURCE_TARBALL_NAME SOURCE_TARBALL_SHA256 SOURCE_TARBALL_TOPDIR \
         SOURCE_REPO SOURCE_COMMIT DEFCONFIG KERNEL_BASE_VERSION OUTPUT_IMAGE ALTURA_KERNEL_VERSION \
         TOOLCHAIN_URL TOOLCHAIN_COMMIT TOOLCHAIN_CONTENT_SHA256 TOOLCHAIN_CROSS_COMPILE \
         MKBOOTIMG_URL MKBOOTIMG_COMMIT MKBOOTIMG_CONTENT_SHA256 REFERENCE_IMAGE REFERENCE_IMAGE_SHA256; do
  [[ -n "${L[$k]:-}" ]] || die "kernel.lock has no $k"
done

# --- host checks --------------------------------------------------------------
for t in curl tar gzip make gcc bc bison flex perl python3 sha256sum patch strings; do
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
log "config: ${L[DEFCONFIG]} + altura.fragment"
rm -rf "$OBJ" "$WORK/obj-plain"
mkdir -p "$OBJ"
MERGE_LOG=$WORK/merge_config.log
# Same first step as the tree's Build_kernel.sh ("make <defconfig>"), then our
# fragment on top (merge only), then olddefconfig. This keeps every other value
# exactly as in the tree's own builds.
make -s -C "$SRC" O="$OBJ" "${L[DEFCONFIG]}" >/dev/null
( cd "$SRC" && scripts/kconfig/merge_config.sh -m -O "$OBJ" "$OBJ/.config" "$FRAGMENT" ) 2>&1 | tee "$MERGE_LOG"
make -s -C "$SRC" O="$OBJ" olddefconfig >/dev/null
# The tree's defconfig itself has a few lines that Kconfig drops (merge_config.sh
# reports them too); only the options of our fragment must survive exactly.
while IFS= read -r opt; do
  if [[ "$opt" =~ ^#\ (CONFIG_[A-Za-z0-9_]+)\ is\ not\ set$ ]]; then
    ! grep -q "^${BASH_REMATCH[1]}=" "$OBJ/.config" || die "${BASH_REMATCH[1]} is set in .config, altura.fragment wants it off"
  elif [[ "$opt" =~ ^CONFIG_ ]]; then
    grep -qxF "$opt" "$OBJ/.config" || die "'$opt' from altura.fragment is not in .config"
  fi
done < "$FRAGMENT"
# The tree's own config, unchanged, to record exactly what our fragment changed.
make -s -C "$SRC" O="$WORK/obj-plain" "${L[DEFCONFIG]}" >/dev/null
CONFIG_DIFF=$(diff <(grep -v '^#\( Linux\| Automatically\|$\)' "$WORK/obj-plain/.config") \
                   <(grep -v '^#\( Linux\| Automatically\|$\)' "$OBJ/.config") | grep '^[<>]' || true)
rm -rf "$WORK/obj-plain"
printf 'config changes vs %s:\n%s\n' "${L[DEFCONFIG]}" "$CONFIG_DIFF"
# Stay conservative: only options named in our fragment may differ.
while IFS= read -r d; do
  [[ -n "$d" ]] || continue
  opt=$(grep -o 'CONFIG_[A-Za-z0-9_]*' <<<"$d" | head -n1)
  grep -q "\\b$opt\\b" "$FRAGMENT" || die "config option $opt changed but is not in altura.fragment: $d"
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
[[ "$RELEASE" == "${L[KERNEL_BASE_VERSION]}-altura" ]] || die "kernel release is '$RELEASE', expected ${L[KERNEL_BASE_VERSION]}-altura"
BANNER=$(grep -m1 '^Linux version ' < <(strings "$OBJ/vmlinux") || true)
log "kernel release $RELEASE"

# --- 6. pack ------------------------------------------------------------------
IMG=$DIST/${L[OUTPUT_IMAGE]}
log "packing $IMG"
mapfile -t MKARGS < <(python3 -I - "$BOOTIMG_JSON" <<'PY'
import json, sys
e = json.load(open(sys.argv[1]))
args = ["--base", "0x%x" % e["base"], "--cmdline", e["cmdline"],
        "--tags_offset", "0x%08x" % e["tags_offset"],
        "--kernel_offset", "0x%08x" % e["kernel_offset"],
        "--ramdisk_offset", "0x%08x" % e["ramdisk_offset"],
        "--second_offset", "0x%08x" % e["second_offset"],
        "--pagesize", str(e["page_size"]), "--board", e["board"],
        "--header_version", str(e["header_version"]),
        "--os_version", e["os_version_arg"], "--os_patch_level", e["os_patch_level_arg"]]
print("\n".join(args))
PY
)
# Pack with the tree's own tools/mkbootimg, the tool its Build_kernel.sh uses.
# (AOSP's current mkbootimg writes ramdisk/second load addresses as 0 when
# there is no ramdisk; the community images and the stock kernel keep them.)
# First prove the arguments: repacking the tree's own Image.gz must give its
# prebuilt enforcing image byte for byte.
python3 -I "$SRC/tools/mkbootimg" --kernel "$SRC/Image.gz" "${MKARGS[@]}" --output "$WORK/repack-reference.img"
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
cp "$REPO/docs/y9-kernel/FLASHING.txt" "$DIST/FLASHING.txt"

# Our changes (fragment, patches, pins, header values, scripts) as one tarball.
CHANGES=$DIST/altura-y9-kernel-${L[ALTURA_KERNEL_VERSION]}-changes.tar.gz
tar -C "$REPO" --sort=name --owner=0 --group=0 --numeric-owner --mtime='2026-12-24 00:00Z' \
    -cf - mobile/y9-kernel scripts/y9-kernel | gzip -n > "$CHANGES"

# --- 7. kernel-build.json -----------------------------------------------------
sha() { sha256sum "$1" | cut -d' ' -f1; }
B_CONFIG_SHA=$(sha "$CONFIG_OUT"); B_FRAG_SHA=$(sha "$FRAGMENT"); B_IMG_SHA=$(sha "$IMG")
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
data = {
    "name": "Altura Kernel for Huawei Y9 2019",
    "version": lock["ALTURA_KERNEL_VERSION"],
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
    "config_file": E["B_CONFIG_NAME"],
    "config_sha256": E["B_CONFIG_SHA"],
    "config_changes_vs_defconfig": [l for l in E["B_CONFIG_DIFF"].splitlines() if l],
    "patches": E["B_PATCHES"].split(),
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
log "check"
python3 -I "$CHECK" --expected "$BOOTIMG_JSON" --img "$IMG" --config "$CONFIG_OUT" \
  --build-json "$DIST/kernel-build.json" --reference "$REF_IMG" \
  --base-version "${L[KERNEL_BASE_VERSION]}" --table "$DIST/header-compare.md"

( cd "$DIST" && sha256sum "$(basename "$IMG")" "$(basename "$CONFIG_OUT")" kernel-build.json \
    "$(basename "$CHANGES")" FLASHING.txt > SHA256SUMS )
cat "$DIST/SHA256SUMS"

if [[ "${Y9_KEEP_TREES:-0}" != 1 ]]; then
  rm -rf "$SRC" "$OBJ"
fi
log "done: $IMG ($RELEASE, built in ${BUILD_SECONDS}s)"
