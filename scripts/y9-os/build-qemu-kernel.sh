#!/usr/bin/env bash
# Build the 4.9 QEMU TEST kernel of Altura OS Mobile (Y9) 1.0 (design 5.6). TEST ONLY: the images
# are never released and never run on a phone.
#
#   build-qemu-kernel.sh --cpio <initramfs.cpio> [--cpio-noinit <cpio without /init>] --out <dir>
#
# Steps:
#  1. shallow clone of AOSP common deprecated/android-4.9-q, check HEAD, its git tree and the content
#     hash of the work tree (scripts/y9-kernel/treehash.py) against mobile/y9-os/qemu/kernel49.lock;
#  2. the AOSP GCC 4.9 of mobile/y9-kernel/kernel.lock (content hash checked);
#  3. apply the phone kernel's init patch (mobile/y9-kernel/patches/0001-...) unchanged, then the
#     QEMU-only patches of kernel49.lock (KERNEL49_QEMU_PATCHES: the GCC >= 5.1 gate of 4.9.337 is
#     lifted so that the phone kernel's AOSP GCC 4.9 builds it);
#  4. arm64 defconfig + mobile/y9-os/qemu/qemu49.fragment + a generated initramfs fragment; every
#     fragment line must be in the final .config;
#  5. build Image with --cpio embedded -> <out>/Image-4.9-qemu (P1, P3, P4), then the same objects
#     with --cpio-noinit embedded -> <out>/Image-4.9-qemu-noinit (P2). The embedded archive is
#     decompressed and compared byte for byte with its input cpio;
#  6. <out>/kernel49-build.json (inputs, hashes, sizes, build time) and the two configs.
# Without --cpio-noinit the no-/init cpio is made from --cpio by "boottest.py strip-init" (drops
# /init, keeps /root and /dev/console).
#
# Environment (optional):
#   Y9_WORK           work directory         default: $RUNNER_TEMP/y9-qemu49 or /tmp/y9-qemu49
#   JOBS              parallel make jobs     default: nproc
#   Y9_TOOLCHAIN_DIR  an already unpacked AOSP GCC 4.9 (its content hash is still checked)
#   Y9_K49_KEEP=1     keep the source and object trees
set -euo pipefail

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
LOCK49=$REPO/mobile/y9-os/qemu/kernel49.lock
KLOCK=$REPO/mobile/y9-kernel/kernel.lock
TREEHASH=$REPO/scripts/y9-kernel/treehash.py
BOOTTEST=$REPO/scripts/y9-os/boottest.py

CPIO="" CPIO_NOINIT="" OUT=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --cpio) CPIO=$2; shift 2 ;;
    --cpio-noinit) CPIO_NOINIT=$2; shift 2 ;;
    --out) OUT=$2; shift 2 ;;
    -h|--help) sed -n '2,25p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

log() { printf '\n=== %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

[[ -n "$CPIO" && -n "$OUT" ]] || die "usage: build-qemu-kernel.sh --cpio <cpio> [--cpio-noinit <cpio>] --out <dir>"
[[ -f "$CPIO" ]] || die "no such cpio: $CPIO"
if [[ -n "$CPIO_NOINIT" ]]; then
  [[ -f "$CPIO_NOINIT" ]] || die "no such cpio: $CPIO_NOINIT"
fi

WORK=${Y9_WORK:-${RUNNER_TEMP:-/tmp}/y9-qemu49}
JOBS=${JOBS:-$(nproc)}
mkdir -p "$WORK" "$OUT"
WORK=$(cd "$WORK" && pwd)
OUT=$(cd "$OUT" && pwd)
CPIO=$(cd "$(dirname "$CPIO")" && pwd)/$(basename "$CPIO")

# --- read the locks (KEY=VALUE lines, no shell evaluation) -------------------------------------
declare -A L
read_lock() {
  local line
  while IFS= read -r line || [[ -n "$line" ]]; do
    [[ "$line" =~ ^([A-Z0-9_]+)=(.*)$ ]] || continue
    L[${BASH_REMATCH[1]}]=${BASH_REMATCH[2]}
  done < "$1"
}
read_lock "$KLOCK"
read_lock "$LOCK49"
for k in KERNEL49_REPO KERNEL49_BRANCH KERNEL49_COMMIT KERNEL49_GIT_TREE KERNEL49_TREEHASH \
         KERNEL49_DEFCONFIG KERNEL49_FRAGMENT KERNEL49_PATCH KERNEL49_TARGET KERNEL49_OUTPUT \
         KERNEL49_OUTPUT_NOINIT TOOLCHAIN_URL TOOLCHAIN_COMMIT TOOLCHAIN_CONTENT_SHA256 \
         TOOLCHAIN_CROSS_COMPILE; do
  [[ -n "${L[$k]:-}" ]] || die "lock files have no $k"
done
FRAGMENT=$REPO/${L[KERNEL49_FRAGMENT]}
PATCH=$REPO/${L[KERNEL49_PATCH]}
[[ -f "$FRAGMENT" ]] || die "missing $FRAGMENT"
[[ -f "$PATCH" ]] || die "missing $PATCH (owned by the phone kernel build)"

for t in git make gcc bc bison flex perl python3 sha256sum patch curl tar gzip cmp; do
  command -v "$t" >/dev/null || die "missing host tool: $t"
done
[[ -x /usr/bin/python ]] || die "/usr/bin/python is missing (the AOSP GCC wrapper needs it); on Ubuntu: sudo apt-get install python-is-python3"

T0=$(date +%s)

# --- 1. kernel source ----------------------------------------------------------------------------
PRISTINE=$WORK/src-${L[KERNEL49_COMMIT]}
if [[ -f "$PRISTINE.verified" && "$(cat "$PRISTINE.verified")" == "${L[KERNEL49_TREEHASH]}" && -d "$PRISTINE" ]]; then
  log "reusing verified source $PRISTINE"
else
  log "clone ${L[KERNEL49_REPO]} ${L[KERNEL49_BRANCH]} (depth 1)"
  rm -rf "$PRISTINE" "$PRISTINE.tmp" "$PRISTINE.verified" "$WORK/git-meta"
  ok=0
  for attempt in 1 2 3; do
    if git clone -q --depth 1 --branch "${L[KERNEL49_BRANCH]}" "${L[KERNEL49_REPO]}" "$PRISTINE.tmp"; then
      ok=1; break
    fi
    echo "clone attempt $attempt failed" >&2
    rm -rf "$PRISTINE.tmp"
    sleep 10
  done
  [[ $ok -eq 1 ]] || die "git clone failed"
  head=$(git -C "$PRISTINE.tmp" rev-parse HEAD)
  tree=$(git -C "$PRISTINE.tmp" rev-parse 'HEAD^{tree}')
  [[ "$head" == "${L[KERNEL49_COMMIT]}" ]] || die "branch head is $head, kernel49.lock pins ${L[KERNEL49_COMMIT]} (the branch moved: update the lock on purpose)"
  [[ "$tree" == "${L[KERNEL49_GIT_TREE]}" ]] || die "git tree $tree does not match kernel49.lock ${L[KERNEL49_GIT_TREE]}"
  mv "$PRISTINE.tmp/.git" "$WORK/git-meta"
  got=$(python3 -I "$TREEHASH" "$PRISTINE.tmp")
  rm -rf "$WORK/git-meta"
  [[ "$got" == "${L[KERNEL49_TREEHASH]}" ]] || die "work tree content hash $got does not match kernel49.lock ${L[KERNEL49_TREEHASH]}"
  mv "$PRISTINE.tmp" "$PRISTINE"
  echo "${L[KERNEL49_TREEHASH]}" > "$PRISTINE.verified"
fi

# --- 2. toolchain --------------------------------------------------------------------------------
if [[ -n "${Y9_TOOLCHAIN_DIR:-}" ]]; then
  TC=$(cd "$Y9_TOOLCHAIN_DIR" && pwd)
  log "toolchain from Y9_TOOLCHAIN_DIR=$TC"
  got=$(python3 -I "$TREEHASH" "$TC")
  [[ "$got" == "${L[TOOLCHAIN_CONTENT_SHA256]}" ]] || die "toolchain content hash $got does not match kernel.lock ${L[TOOLCHAIN_CONTENT_SHA256]}"
else
  TC=$WORK/toolchain-${L[TOOLCHAIN_COMMIT]}
  if [[ -f "$TC.verified" && "$(cat "$TC.verified")" == "${L[TOOLCHAIN_CONTENT_SHA256]}" && -d "$TC" ]]; then
    log "reusing verified toolchain $TC"
  else
    log "toolchain @ ${L[TOOLCHAIN_COMMIT]}"
    rm -rf "$TC" "$TC.tmp" "$TC.verified"
    mkdir -p "$TC.tmp"
    curl -fL --retry 5 --retry-delay 5 --connect-timeout 30 -o "$WORK/toolchain.tar.gz" "${L[TOOLCHAIN_URL]}"
    tar -xzf "$WORK/toolchain.tar.gz" -C "$TC.tmp"
    rm -f "$WORK/toolchain.tar.gz"
    got=$(python3 -I "$TREEHASH" "$TC.tmp")
    [[ "$got" == "${L[TOOLCHAIN_CONTENT_SHA256]}" ]] || die "toolchain content hash $got does not match kernel.lock ${L[TOOLCHAIN_CONTENT_SHA256]}"
    mv "$TC.tmp" "$TC"
    echo "${L[TOOLCHAIN_CONTENT_SHA256]}" > "$TC.verified"
  fi
fi
export PATH=$TC/bin:$PATH
export ARCH=arm64
export CROSS_COMPILE=${L[TOOLCHAIN_CROSS_COMPILE]}
# fixed build identity (no host user/name/time in the kernel banner)
export KBUILD_BUILD_USER=altura KBUILD_BUILD_HOST=qemu49 KBUILD_BUILD_TIMESTAMP="2026-12-24 00:00:00 UTC"
GCC_BANNER=$("${CROSS_COMPILE}gcc" --version 2>/dev/null | head -n1)
log "compiler: $GCC_BANNER"

# --- 3. patch --------------------------------------------------------------------------------------
SRC=$WORK/build-src
OBJ=$WORK/obj
# Y9_K49_REUSE_OBJ=1 (local development only): keep a patched tree and object dir from an
# earlier run with Y9_K49_KEEP=1, so only the embedded cpio and the final link are redone
if [[ "${Y9_K49_REUSE_OBJ:-0}" == 1 && -f "$SRC/.altura-patched" && -f "$OBJ/.config" ]]; then
  log "reusing the patched tree and objects (Y9_K49_REUSE_OBJ=1)"
  rm -f "$SRC/.altura-patched"
  mv "$SRC" "$SRC.keep"
fi
rm -rf "$SRC"
if [[ -d "$SRC.keep" ]]; then
  mv "$SRC.keep" "$SRC"
else
  rm -rf "$OBJ"
  cp -a "$PRISTINE" "$SRC"
fi
[[ -f "$SRC/init/initramfs.c" ]] || die "no source tree"
if grep -q 'EMBEDDED_INITRAMFS_OVERRIDES_SKIP' "$SRC/init/initramfs.c"; then
  log "tree already patched"
else
log "patch $(basename "$PATCH")"
patch -d "$SRC" -p1 --forward --batch < "$PATCH" | tee "$WORK/patch.log"
grep -q 'EMBEDDED_INITRAMFS_OVERRIDES_SKIP' "$SRC/init/initramfs.c" || die "patch did not reach init/initramfs.c"
for qp in ${L[KERNEL49_QEMU_PATCHES]:-}; do
  [[ -f "$REPO/$qp" ]] || die "missing $qp"
  log "QEMU-only patch $(basename "$qp")"
  patch -d "$SRC" -p1 --forward --batch < "$REPO/$qp" | tee -a "$WORK/patch.log"
done
fi
touch "$SRC/.altura-patched"

# --- 4. config -------------------------------------------------------------------------------------
mkdir -p "$OBJ"
cp "$CPIO" "$OBJ/altura-initramfs.cpio"
GEN_FRAG=$WORK/initramfs.fragment
{
  echo 'CONFIG_INITRAMFS_SOURCE="altura-initramfs.cpio"'
  echo 'CONFIG_INITRAMFS_ROOT_UID=0'
  echo 'CONFIG_INITRAMFS_ROOT_GID=0'
} > "$GEN_FRAG"
log "config: ${L[KERNEL49_DEFCONFIG]} + $(basename "$FRAGMENT") + initramfs.fragment"
make -s -C "$SRC" O="$OBJ" "${L[KERNEL49_DEFCONFIG]}" >/dev/null
( cd "$SRC" && scripts/kconfig/merge_config.sh -m -O "$OBJ" "$OBJ/.config" "$FRAGMENT" "$GEN_FRAG" ) > "$WORK/merge.log" 2>&1
make -s -C "$SRC" O="$OBJ" olddefconfig >/dev/null

missing=()
while IFS= read -r line || [[ -n "$line" ]]; do
  if [[ "$line" =~ ^(CONFIG_[A-Za-z0-9_]+)=(.*)$ ]]; then
    grep -qxF -- "$line" "$OBJ/.config" || missing+=("$line (have: $(grep -E "^(# )?${BASH_REMATCH[1]}[= ]" "$OBJ/.config" || echo unset))")
  elif [[ "$line" =~ ^#\ (CONFIG_[A-Za-z0-9_]+)\ is\ not\ set$ ]]; then
    if grep -qE "^${BASH_REMATCH[1]}=" "$OBJ/.config"; then
      missing+=("$line (but it is set)")
    fi
  fi
done < <(cat "$FRAGMENT" "$GEN_FRAG")
if [[ ${#missing[@]} -gt 0 ]]; then
  printf '  %s\n' "${missing[@]}" >&2
  die "fragment lines not in the final .config"
fi
grep -q '^CONFIG_INITRAMFS_SOURCE="altura-initramfs.cpio"$' "$OBJ/.config" || die "INITRAMFS_SOURCE is not the relative name"

# --- 5. build ----------------------------------------------------------------------------------------
embedded_check() { # <input cpio>: the archive kbuild embedded must decompress to exactly the input
  local want=$1 arch dec=$WORK/embedded.cpio
  arch=$(find "$OBJ/usr" -maxdepth 1 -name 'initramfs_data.cpio*' -type f | head -n1)
  [[ -n "$arch" ]] || die "no usr/initramfs_data.cpio* in the object tree"
  case "$(od -An -tx1 -N4 "$arch" | tr -d ' \n')" in
    1f8b*) gzip -dc "$arch" > "$dec"; COMPRESSOR=gzip ;;
    02214c18) lz4 -dc "$arch" > "$dec"; COMPRESSOR=lz4 ;;
    fd377a58) xz -dc "$arch" > "$dec"; COMPRESSOR=xz ;;
    30373037) cp "$arch" "$dec"; COMPRESSOR=none ;;
    *) die "unknown format of $arch" ;;
  esac
  cmp -s "$dec" "$want" || die "embedded initramfs differs from $want"
  rm -f "$dec"
}

build_image() { # <output name>
  local name=$1 t
  t=$(date +%s)
  log "make ${L[KERNEL49_TARGET]} -> $name"
  make -C "$SRC" O="$OBJ" -j"$JOBS" "${L[KERNEL49_TARGET]}" > "$WORK/make-$name.log" 2>&1 || {
    tail -n 60 "$WORK/make-$name.log" >&2
    die "kernel build failed (log: $WORK/make-$name.log)"
  }
  cp "$OBJ/arch/arm64/boot/${L[KERNEL49_TARGET]}" "$OUT/$name"
  echo "  $name built in $(( $(date +%s) - t )) s"
}

COMPRESSOR=""
build_image "${L[KERNEL49_OUTPUT]}"
embedded_check "$CPIO"
RELEASE=$(cat "$OBJ/include/config/kernel.release")
cp "$OBJ/.config" "$OUT/config-$RELEASE"

if [[ -z "$CPIO_NOINIT" ]]; then
  CPIO_NOINIT=$WORK/noinit.cpio
  python3 -I "$BOOTTEST" strip-init "$CPIO" "$CPIO_NOINIT"
fi
cp "$CPIO_NOINIT" "$OBJ/altura-initramfs.cpio"
build_image "${L[KERNEL49_OUTPUT_NOINIT]}"
embedded_check "$CPIO_NOINIT"

T1=$(date +%s)
K49_OUT=$OUT K49_RELEASE=$RELEASE K49_REPO=${L[KERNEL49_REPO]} K49_BRANCH=${L[KERNEL49_BRANCH]} \
K49_COMMIT=${L[KERNEL49_COMMIT]} K49_TREEHASH=${L[KERNEL49_TREEHASH]} K49_PATCH_REL=${L[KERNEL49_PATCH]} \
K49_PATCH=$PATCH K49_FRAGMENT=$FRAGMENT K49_TC_COMMIT=${L[TOOLCHAIN_COMMIT]} K49_GCC=$GCC_BANNER \
K49_COMPRESSOR=$COMPRESSOR K49_CPIO=$CPIO K49_CPIO_NOINIT=$CPIO_NOINIT K49_SECONDS=$(( T1 - T0 )) \
K49_IMAGES="${L[KERNEL49_OUTPUT]} ${L[KERNEL49_OUTPUT_NOINIT]}" K49_QEMU_PATCHES="${L[KERNEL49_QEMU_PATCHES]:-}" \
python3 -I - <<'EOF'
import hashlib, json, os
e = os.environ
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()
imgs = {}
for n in e["K49_IMAGES"].split():
    p = os.path.join(e["K49_OUT"], n)
    imgs[n] = {"size": os.path.getsize(p), "sha256": sha(p)}
doc = {"format": 1, "test_only": True, "never_released": True, "release": e["K49_RELEASE"],
       "source": {"repo": e["K49_REPO"], "branch": e["K49_BRANCH"], "commit": e["K49_COMMIT"],
                  "treehash": e["K49_TREEHASH"]},
       "patch": {"file": e["K49_PATCH_REL"], "sha256": sha(e["K49_PATCH"])},
       "qemu_only_patches": e["K49_QEMU_PATCHES"].split(),
       "fragment_sha256": sha(e["K49_FRAGMENT"]),
       "toolchain": {"commit": e["K49_TC_COMMIT"], "banner": e["K49_GCC"]},
       "initramfs_compressor": e["K49_COMPRESSOR"],
       "cpio": {"sha256": sha(e["K49_CPIO"]), "size": os.path.getsize(e["K49_CPIO"])},
       "cpio_noinit": {"sha256": sha(e["K49_CPIO_NOINIT"]), "size": os.path.getsize(e["K49_CPIO_NOINIT"])},
       "images": imgs, "build_seconds": int(e["K49_SECONDS"])}
with open(os.path.join(e["K49_OUT"], "kernel49-build.json"), "w") as f:
    json.dump(doc, f, indent=1)
EOF
cat "$OUT/kernel49-build.json"
if [[ "${Y9_K49_KEEP:-0}" != 1 ]]; then
  rm -rf "$SRC" "$OBJ"
fi
log "done in $(( T1 - T0 )) s: $OUT/${L[KERNEL49_OUTPUT]} $OUT/${L[KERNEL49_OUTPUT_NOINIT]}"
