#!/usr/bin/env bash
# Take a UTM virtual machine bundle (LineageOS virtio build) apart, without root.
#
#   utm-extract.sh <UTM zip | https URL of the zip | extracted .utm directory> <out dir>
#
# Produces in <out dir>:
#   kernel, ramdisk          kernel and generic ramdisk from the 'boot' partition
#   vendor_ramdisk           vendor ramdisk from 'vendor_boot'
#   bootconfig.txt           bootconfig section of 'vendor_boot'
#   initrd.img               ramdisk + vendor ramdisk + bootconfig trailer, i.e. what the
#                            VM's GRUB hands to the kernel (ready for qemu -initrd)
#   cmdline.txt              kernel command line from boot + vendor_boot
#   vendor.img               the logical 'vendor' partition (raw ext4 or erofs)
#   disks/*.qcow2            the VM's disk images (needed by gsi-vm-boot.sh)
#   config/                  small text evidence: config.plist, grub.cfg, GPT, LP metadata,
#                            boot image headers, vendor build.prop / VINTF / sepolicy
#                            version / fstab, the VM's own system build.prop
#   system-info.json         everything above as one machine-readable description
#
# Needs: qemu-img (qemu-utils), mtools, e2fsprogs (debugfs), erofs-utils (only for erofs
# partitions), lz4, cpio, unzip, curl, python3. Peak disk use is about 6 GiB for the
# LineageOS 24.0 virtio_arm64only bundle (2.2 GiB of qcow2 plus temporary partitions).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
die() { echo "utm-extract: $*" >&2; exit 2; }
[[ $# -eq 2 ]] || die "usage: utm-extract.sh <utm zip | URL | .utm directory> <out dir>"
SRC="$1"
mkdir -p "$2"
OUT="$(cd "$2" && pwd)"
for tool in qemu-img mcopy debugfs lz4 cpio unzip python3; do
  command -v "$tool" >/dev/null || die "$tool not found"
done
TMP="$OUT/tmp"
rm -rf "$TMP"
mkdir -p "$TMP" "$OUT/config" "$OUT/disks"

# ---- 1. get the bundle -----------------------------------------------------------
SOURCE_DESC="$SRC" ZIP_SHA="" ZIP_SIZE=""
if [[ "$SRC" =~ ^https:// ]]; then
  command -v curl >/dev/null || die "curl not found"
  echo "Downloading $SRC"
  for attempt in 1 2 3 4 5; do
    # A stalled transfer (under 10 kB/s for 60 s) is aborted and resumed, not waited for.
    curl -fsSL --connect-timeout 30 --speed-limit 10000 --speed-time 60 -C - -o "$TMP/utm.zip" "$SRC" && break
    [[ $attempt -lt 5 ]] || die "download failed"
    sleep 5
  done
  SRC="$TMP/utm.zip"
fi
if [[ -f "$SRC" ]]; then
  ZIP_SHA="$(sha256sum "$SRC" | cut -d' ' -f1)"
  ZIP_SIZE="$(stat -c %s "$SRC")"
  echo "Bundle zip: $ZIP_SIZE bytes, sha256 $ZIP_SHA"
  unzip -Z1 "$SRC" > "$OUT/config/zip-listing.txt"
  # Refuse absolute paths and '..' before extracting a third-party archive.
  if grep -Eq '(^/|(^|/)\.\.(/|$))' "$OUT/config/zip-listing.txt"; then die "unsafe path in the zip"; fi
  mkdir -p "$TMP/bundle"
  unzip -q -o "$SRC" -d "$TMP/bundle"
  [[ "$SRC" == "$TMP/utm.zip" ]] && rm -f "$SRC"
  # A zip can carry symbolic links; a link named like a disk image would make the tools
  # below read whatever it points at on this machine. A VM bundle has no use for them.
  LINKS="$(find "$TMP/bundle" -type l | head -5)"
  [[ -z "$LINKS" ]] || die "the zip contains symbolic links, refusing to use it: $(tr '\n' ' ' <<<"$LINKS")"
  BUNDLE="$(find "$TMP/bundle" -maxdepth 2 -type d -name '*.utm' | head -1)"
elif [[ -d "$SRC" ]]; then
  BUNDLE="$(realpath "$SRC")"
  (cd "$BUNDLE" && find . -type f | sed 's|^\./||' | sort) > "$OUT/config/zip-listing.txt"
else
  die "$SRC: not a file, directory or https URL"
fi
[[ -n "${BUNDLE:-}" && -f "$BUNDLE/config.plist" ]] || die "no .utm bundle with a config.plist found"
cp "$BUNDLE/config.plist" "$OUT/config/config.plist"

# ---- 2. disk images ---------------------------------------------------------------
: > "$OUT/config/disks.txt"
for img in "$BUNDLE"/Data/*; do
  [[ -f "$img" ]] || continue
  name="$(basename "$img")"
  case "$name" in
    *.qcow2|*.img|*.raw)
      [[ ! -L "$img" ]] || die "$name is a symbolic link, refusing to use it"
      # qemu-img info reads only this file's header (it does not open a backing file).
      qemu-img info --output=json "$img" > "$OUT/config/qemu-img-info.$name.json"
      # The images come from a third party. A qcow2 header can name a backing file or an
      # external data file anywhere on this machine, which qemu-img and QEMU would then
      # open and read; other formats (vmdk, ...) can reference further files too. Only
      # self-contained qcow2 or raw images are accepted.
      python3 -I - "$OUT/config/qemu-img-info.$name.json" "$name" <<'PYEOF' || die "$name: not a self-contained disk image"
import json, sys
info, name = json.load(open(sys.argv[1])), sys.argv[2]
problems = []
if info.get("format") not in ("qcow2", "raw"):
    problems.append(f"format {info.get('format')!r} is not qcow2 or raw")
for key in ("backing-filename", "full-backing-filename", "backing-filename-format"):
    if info.get(key):
        problems.append(f"has a backing file ({key}: {info[key]!r})")
data = (info.get("format-specific") or {}).get("data") or {}
if data.get("data-file"):
    problems.append(f"uses an external data file ({data['data-file']!r})")
if info.get("encrypted") or data.get("encrypt"):
    problems.append("is encrypted")
for p in problems:
    print(f"utm-extract: {name}: {p}", file=sys.stderr)
sys.exit(1 if problems else 0)
PYEOF
      if [[ "$img" == "$TMP"/* ]]; then mv "$img" "$OUT/disks/$name"; else ln -f "$img" "$OUT/disks/$name" 2>/dev/null || cp "$img" "$OUT/disks/$name"; fi
      echo "$name" >> "$OUT/config/disks.txt"
      ;;
  esac
done
[[ -s "$OUT/config/disks.txt" ]] || die "no disk images under Data/"
rm -rf "$TMP/bundle"

# carve <disk> <byte offset> <byte length> <output>: copy a byte range out of a disk image
# as a sparse raw file, straight from qcow2 (no full raw conversion of the disk).
carve() {
  local disk="$1" off="$2" len="$3" dst="$4" fmt
  fmt="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["format"])' "$OUT/config/qemu-img-info.$(basename "$disk").json")"
  qemu-img convert -O raw --image-opts \
    "driver=raw,offset=$off,size=$len,file.driver=$fmt,file.file.driver=file,file.file.filename=$disk" "$dst"
}

# ---- 3. partition tables (own GPT reader; works on the first MiB of each disk) ------
MAIN_DISK=""
while read -r name; do
  size="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["virtual-size"])' "$OUT/config/qemu-img-info.$name.json")"
  head_len=$(( size < 1048576 ? size : 1048576 ))
  carve "$OUT/disks/$name" 0 "$head_len" "$TMP/head.$name.bin"
  python3 -I "$HERE/utm-info.py" gpt "$TMP/head.$name.bin" "$size" > "$OUT/config/gpt.$name.json"
  if [[ -z "$MAIN_DISK" ]] && grep -q '"name": "super"' "$OUT/config/gpt.$name.json"; then MAIN_DISK="$name"; fi
done < "$OUT/config/disks.txt"
[[ -n "$MAIN_DISK" ]] || die "no disk with a GPT 'super' partition found"
echo "Main disk: $MAIN_DISK"

part() {  # part <name> -> "offset length" of a GPT partition on the main disk (empty if absent)
  python3 -I -c '
import json, sys
for p in json.load(open(sys.argv[1]))["partitions"]:
    if p["name"] == sys.argv[2]:
        print(p["offset"], p["size"])
        break' "$OUT/config/gpt.$MAIN_DISK.json" "$1"
}
carve_part() {  # carve_part <name> <output> -> 0 if the partition exists
  local spec
  spec="$(part "$1")"
  [[ -n "$spec" ]] || return 1
  # shellcheck disable=SC2086
  carve "$OUT/disks/$MAIN_DISK" $spec "$2"
}

# ---- 4. boot chain ------------------------------------------------------------------
if carve_part EFI "$TMP/efi.img"; then
  mdir -i "$TMP/efi.img" -/ -b ::/ > "$OUT/config/esp-files.txt" 2>/dev/null || true
  mcopy -n -i "$TMP/efi.img" ::/boot/grub/grub.cfg "$OUT/config/grub.cfg" 2>/dev/null || true
  mcopy -n -i "$TMP/efi.img" ::/.grub_kernel_version.cfg "$OUT/config/grub_kernel_version.cfg" 2>/dev/null || true
  rm -f "$TMP/efi.img"
fi
if carve_part persist "$TMP/persist.img"; then
  mcopy -n -i "$TMP/persist.img" ::/grubenv "$OUT/config/grubenv" 2>/dev/null || true
  rm -f "$TMP/persist.img"
fi
carve_part boot "$TMP/boot.img" || die "no 'boot' partition"
python3 -I "$HERE/bootimg.py" extract "$TMP/boot.img" "$TMP/boot" > /dev/null
cp "$TMP/boot/kernel" "$OUT/kernel"
cp "$TMP/boot/ramdisk" "$OUT/ramdisk"
cp "$TMP/boot/header.json" "$OUT/config/boot-header.json"
: > "$OUT/bootconfig.txt"
VENDOR_CMDLINE=""
if carve_part vendor_boot "$TMP/vendor_boot.img"; then
  python3 -I "$HERE/bootimg.py" extract "$TMP/vendor_boot.img" "$TMP/boot" > /dev/null
  cp "$TMP/boot/vendor_header.json" "$OUT/config/vendor_boot-header.json"
  [[ -f "$TMP/boot/vendor_ramdisk" ]] && cp "$TMP/boot/vendor_ramdisk" "$OUT/vendor_ramdisk"
  [[ -f "$TMP/boot/vendor_bootconfig" ]] && cp "$TMP/boot/vendor_bootconfig" "$OUT/bootconfig.txt"
  VENDOR_CMDLINE="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["cmdline"])' "$OUT/config/vendor_boot-header.json")"
fi
BOOT_CMDLINE="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["cmdline"])' "$OUT/config/boot-header.json")"
echo "$BOOT_CMDLINE $VENDOR_CMDLINE" | sed 's/^ *//; s/ *$//' > "$OUT/cmdline.txt"
# initrd = generic ramdisk + vendor ramdisk (+ bootconfig with the kernel's trailer)
cat "$OUT/ramdisk" > "$OUT/initrd.img"
[[ -f "$OUT/vendor_ramdisk" ]] && cat "$OUT/vendor_ramdisk" >> "$OUT/initrd.img"
if [[ -s "$OUT/bootconfig.txt" ]]; then
  python3 -I "$HERE/bootimg.py" bootconfig-trailer "$OUT/bootconfig.txt" "$TMP/bootconfig.bin"
  cat "$TMP/bootconfig.bin" >> "$OUT/initrd.img"
fi
# Ramdisk listings and the first-stage fstab files (lz4 legacy or gzip cpio archives).
unpack_list() {  # unpack_list <archive> <label>
  local dec=(lz4 -dc)
  [[ "$(head -c2 "$1" | od -An -tx1 | tr -d ' ')" == "1f8b" ]] && dec=(gzip -dc)
  "${dec[@]}" "$1" 2>/dev/null | cpio -t 2>/dev/null > "$OUT/config/$2-files.txt" || true
  mkdir -p "$TMP/rd-$2"
  ( cd "$TMP/rd-$2" && "${dec[@]}" "$1" 2>/dev/null | cpio -id --no-absolute-filenames --quiet '*fstab*' 2>/dev/null ) || true
  find "$TMP/rd-$2" -type f -name '*fstab*' | while read -r f; do
    cp "$f" "$OUT/config/$2.$(basename "$f")"
  done
}
unpack_list "$OUT/ramdisk" ramdisk
[[ -f "$OUT/vendor_ramdisk" ]] && unpack_list "$OUT/vendor_ramdisk" vendor_ramdisk
rm -rf "${TMP:?}/boot" "$TMP/boot.img" "$TMP/vendor_boot.img" "$TMP"/rd-*

# ---- 5. super and its logical partitions ---------------------------------------------
carve_part super "$TMP/super.img" || die "no 'super' partition"
python3 -I "$HERE/lpunpack.py" info "$TMP/super.img" > "$OUT/config/super-metadata.json"
SUFFIX="$(python3 -I -c '
import json, sys
names = [p["name"] for p in json.load(open(sys.argv[1]))["partitions"]]
print("_a" if "vendor_a" in names and "vendor" not in names else "")' "$OUT/config/super-metadata.json")"

# fs_type <image>: ext4 | erofs | unknown
fs_type() {
  python3 -I -c '
import struct, sys
with open(sys.argv[1], "rb") as f:
    f.seek(1024); sb = f.read(64)
if len(sb) >= 58 and struct.unpack_from("<H", sb, 56)[0] == 0xEF53: print("ext4")
elif len(sb) >= 4 and struct.unpack_from("<I", sb, 0)[0] == 0xE0F5E1E2: print("erofs")
else: print("unknown")' "$1"
}
# pull <image> <path inside> <destination>: copy one file or directory out of ext4/erofs
pull() {
  local img="$1" path="$2" dst="$3" type
  type="$(fs_type "$img")"
  if [[ "$type" == ext4 ]]; then
    if debugfs -R "stat $path" "$img" 2>/dev/null | grep -q 'Type: directory'; then
      mkdir -p "$dst"
      debugfs -R "rdump $path $dst" "$img" >/dev/null 2>&1 || true
      # rdump creates <dst>/<basename>; flatten it
      local base; base="$(basename "$path")"
      if [[ -d "$dst/$base" ]]; then cp -r "$dst/$base/." "$dst/" && rm -rf "${dst:?}/$base"; fi
    elif debugfs -R "stat $path" "$img" 2>/dev/null | grep -q 'Type: regular'; then
      mkdir -p "$(dirname "$dst")"
      debugfs -R "dump $path $dst" "$img" >/dev/null 2>&1 || true
    fi
  elif [[ "$type" == erofs ]]; then
    command -v fsck.erofs >/dev/null || die "erofs partition: fsck.erofs (erofs-utils) not found"
    local tree
    tree="$TMP/erofs-$(basename "$img")"
    [[ -d "$tree" ]] || fsck.erofs --extract="$tree" --no-preserve --force "$img" >/dev/null 2>&1 || true
    if [[ -e "$tree$path" ]]; then mkdir -p "$(dirname "$dst")"; cp -r "$tree$path" "$dst"; fi
  fi
  chmod -R u+rwX "$dst" 2>/dev/null || true
}

for lp in vendor odm system; do
  python3 -I "$HERE/lpunpack.py" extract "$TMP/super.img" "$TMP/lp" --only "$lp$SUFFIX" > /dev/null
  img="$TMP/lp/$lp$SUFFIX.img"
  [[ -f "$img" ]] || continue
  echo "$lp: $(fs_type "$img"), $(stat -c %s "$img") bytes"
  fs_type "$img" > "$OUT/config/$lp.fstype"
  case "$lp" in
    vendor)
      pull "$img" /build.prop "$OUT/config/vendor/build.prop"
      pull "$img" /default.prop "$OUT/config/vendor/default.prop"
      pull "$img" /etc/vintf "$OUT/config/vendor/etc/vintf"
      pull "$img" /etc/selinux/plat_sepolicy_vers.txt "$OUT/config/vendor/etc/selinux/plat_sepolicy_vers.txt"
      if [[ "$(fs_type "$img")" == ext4 ]]; then
        for f in $(debugfs -R "ls -p /etc" "$img" 2>/dev/null | awk -F/ '$6 ~ /^fstab\./ {print $6}'); do
          pull "$img" "/etc/$f" "$OUT/config/vendor/etc/$f"
        done
      else
        for f in "$TMP/erofs-$(basename "$img")"/etc/fstab.*; do [[ -f "$f" ]] && cp "$f" "$OUT/config/vendor/etc/"; done
      fi
      mv "$img" "$OUT/vendor.img"
      ;;
    odm)
      pull "$img" /etc/build.prop "$OUT/config/odm/etc/build.prop"
      pull "$img" /etc/vintf "$OUT/config/odm/etc/vintf"
      ;;
    system)
      # system-as-root images keep the properties in /system/build.prop
      pull "$img" /system/build.prop "$OUT/config/system/build.prop"
      [[ -f "$OUT/config/system/build.prop" ]] || pull "$img" /build.prop "$OUT/config/system/build.prop"
      debugfs -R "ls -p /" "$img" 2>/dev/null | awk -F/ 'NF>6 {print $6}' | grep -v '^\.\.\?$' > "$OUT/config/system-root-files.txt" || true
      ;;
  esac
  rm -rf "$TMP/lp" "$TMP"/erofs-*
done
rm -f "$TMP/super.img"
[[ -f "$OUT/vendor.img" ]] || die "no logical 'vendor' partition in super"

# ---- 6. one description of everything -------------------------------------------------
python3 -I "$HERE/utm-info.py" describe "$OUT" --source "$SOURCE_DESC" --zip-sha256 "$ZIP_SHA" --zip-size "$ZIP_SIZE" \
  --main-disk "$MAIN_DISK" > "$OUT/system-info.json"
rm -rf "$TMP"
python3 -I "$HERE/utm-info.py" summary "$OUT/system-info.json"
