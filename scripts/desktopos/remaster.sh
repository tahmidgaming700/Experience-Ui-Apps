#!/usr/bin/env bash
#
# Experience Desktop OS: remaster the BlissOS 16.9.7 FOSS ISO (Android 13, x86_64) into
# ExperienceDesktopOS-<version>-x86_64.iso. The version is DESKTOP_OS_DIR/VERSION (desktop-os/VERSION, the
# one source of the product version). Runs unprivileged: the system image is edited with debugfs, never
# mounted.
#
#   remaster.sh --base BASE.iso --apks APK_DIR --branding BRANDING_DIR --out OUT_DIR
#               [--work WORK_DIR] [--config DESKTOP_OS_DIR] [--lock BASE_LOCK] [--split]
#               [--max-bytes N] [--keep-work] [--sfs-comp xz|zstd]
#
#   APK_DIR       signed APKs named <Name>.apk for every line of desktop-os/apps.txt
#   BRANDING_DIR  output of scripts/desktopos/make_branding.py (grub/theme, isolinux/*.png,
#                 media/bootanimation.zip, banner.txt, info.txt)
#   --split       if the ISO is 2 GiB or larger, also write it as parts of 2000 MiB (GitHub's
#                 per-asset limit) instead of failing
#   --sfs-comp    compression of system.sfs: zstd (default, level 19) or xz. Measured on the real base:
#                 zstd is 5% larger (1704 vs 1625 MB) and decompresses about 8x faster, which is what
#                 the live system reads its system image through
#
# Writes to OUT_DIR: ExperienceDesktopOS-<version>-x86_64.iso, ...manifest.json, ...sources.tar.xz,
# checks/ (El Torito, system area, file listing, system image verification) and SHA256SUMS.
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
LABEL=u:object_r:system_file:s0
MAX_BYTES=2147483648   # 2 GiB: GitHub release assets must be smaller

BASE="" APKS="" BRANDING="" OUT="" WORK="" CONFIG="$REPO/desktop-os" LOCK="" SPLIT=0 KEEP=0 SFS_COMP=zstd
while [[ $# -gt 0 ]]; do
  case $1 in
    --base) BASE=$2; shift 2 ;;
    --apks) APKS=$2; shift 2 ;;
    --branding) BRANDING=$2; shift 2 ;;
    --out) OUT=$2; shift 2 ;;
    --work) WORK=$2; shift 2 ;;
    --config) CONFIG=$2; shift 2 ;;
    --lock) LOCK=$2; shift 2 ;;
    --split) SPLIT=1; shift ;;
    --max-bytes) MAX_BYTES=$2; shift 2 ;;
    --keep-work) KEEP=1; shift ;;
    --sfs-comp) SFS_COMP=$2; shift 2 ;;
    -h|--help) sed -n '2,25p' "$0"; exit 0 ;;
    *) echo "remaster: unknown argument $1" >&2; exit 2 ;;
  esac
done
LOCK=${LOCK:-$CONFIG/base.lock}
# the product version: desktop-os/VERSION (dotted numbers, e.g. 1.0.1)
[[ -f $CONFIG/VERSION ]] || { echo "remaster: $CONFIG/VERSION is missing" >&2; exit 2; }
VERSION=$(tr -d '[:space:]' < "$CONFIG/VERSION")
[[ $VERSION =~ ^[0-9]+(\.[0-9]+){1,3}$ ]] || { echo "remaster: VERSION '$VERSION' is not a dotted version" >&2; exit 2; }
NAME=ExperienceDesktopOS-$VERSION-x86_64
VOLID=EXPERIENCE_DESKTOP_${VERSION//./_}
case $SFS_COMP in xz|zstd) ;; *) echo "remaster: --sfs-comp xz|zstd" >&2; exit 2 ;; esac
for v in BASE APKS BRANDING OUT; do
  [[ -n ${!v} ]] || { echo "remaster: --${v,,} is required" >&2; exit 2; }
done

log() { printf '[remaster %(%H:%M:%S)T] %s\n' -1 "$*"; }
die() { printf 'remaster: ERROR: %s\n' "$*" >&2; exit 1; }
need() { local t; for t in "$@"; do command -v "$t" >/dev/null || die "missing tool: $t"; done; }
need xorriso debugfs e2fsck e2image fsck.erofs mksquashfs unsquashfs mdir mcopy python3 sha256sum tar xz

BASE=$(realpath "$BASE"); APKS=$(realpath "$APKS"); BRANDING=$(realpath "$BRANDING"); CONFIG=$(realpath "$CONFIG")
LOCK=$(realpath "$LOCK")
mkdir -p "$OUT"; OUT=$(realpath "$OUT")
WORK=${WORK:-$OUT/.work}
mkdir -p "$WORK"; WORK=$(realpath "$WORK")
[[ $WORK != "$OUT" ]] || die "--work must differ from --out"
cleanup() { if [[ $KEEP == 0 ]]; then rm -rf "$WORK"; fi; }
trap cleanup EXIT

# Reproducible timestamps: the commit time of the repository (CI exports SOURCE_DATE_EPOCH too).
if [[ -z ${SOURCE_DATE_EPOCH:-} ]]; then
  SOURCE_DATE_EPOCH=$(git -C "$REPO" log -1 --format=%ct 2>/dev/null || echo 1728691200)
fi
export SOURCE_DATE_EPOCH TZ=UTC LC_ALL=C
# e2fsprogs: debugfs/libext2fs and e2fsck stamp the superblock with these instead of the clock
export E2FSPROGS_FAKE_TIME=$SOURCE_DATE_EPOCH E2FSCK_TIME=$SOURCE_DATE_EPOCH

# ---------------------------------------------------------------------------------------------
# 1. the base, exactly as pinned
lock() { local v; v=$(sed -n "s/^$1=//p" "$LOCK" | sed -n 1p); [[ -n $v ]] || die "base.lock lacks $1"; echo "$v"; }
[[ $(lock format) == 1 ]] || die "unsupported base.lock format"
want_bytes=$(lock bytes); want_sha=$(lock sha256); base_label=$(lock base_label)
have_bytes=$(stat -c %s "$BASE")
[[ $have_bytes == "$want_bytes" ]] || die "base ISO is $have_bytes bytes, base.lock says $want_bytes"
log "verifying base sha256"
have_sha=$(sha256sum "$BASE" | cut -d' ' -f1)
[[ $have_sha == "$want_sha" ]] || die "base ISO sha256 $have_sha != $want_sha"
log "base OK: $(lock name) ($have_bytes bytes, sha256 $have_sha)"

for f in grub/theme/theme.txt isolinux/android-x86.png isolinux/android-x86_480p.png media/bootanimation.zip banner.txt info.txt; do
  [[ -s $BRANDING/$f ]] || die "branding output lacks $f"
done

ISO=$WORK/iso
rm -rf "$ISO" "$WORK/efs" "$WORK/sfs" "$WORK/tmp"
mkdir -p "$ISO" "$WORK/tmp" "$OUT/checks"
log "extracting the base ISO"
xorriso -osirrox on -indev "$BASE" -extract / "$ISO" 2>"$WORK/tmp/xorriso-extract.log" \
  || { cat "$WORK/tmp/xorriso-extract.log" >&2; die "xorriso extraction failed"; }
chmod -R u+w "$ISO"
for f in kernel initrd.img install.img system.efs isolinux/isolinux.bin isolinux/isolinux.cfg \
         boot/grub/grub.cfg boot/grub/efi.img efi/boot/android.cfg .disk/info; do
  [[ -e $ISO/$f ]] || die "base ISO lacks /$f"
done

log "unpacking system.efs (EROFS)"
fsck.erofs --extract="$WORK/efs" --no-preserve "$ISO/system.efs" >"$WORK/tmp/erofs.log" 2>&1 \
  || { tail -20 "$WORK/tmp/erofs.log" >&2; die "fsck.erofs failed"; }
rm -f "$ISO/system.efs"
IMG=$WORK/efs/system.img
[[ -f $IMG ]] || die "system.efs holds no system.img"
img_bytes=$(stat -c %s "$IMG")
log "system.img: $img_bytes bytes"
e2fsck -fn "$IMG" >"$WORK/tmp/e2fsck-base.log" 2>&1 || { cat "$WORK/tmp/e2fsck-base.log" >&2; die "base system.img is not clean"; }

# ---------------------------------------------------------------------------------------------
# 2. system.img: remove, install, brand (debugfs, unmounted)
sysimg() { python3 "$HERE/sysimg.py" "$@"; }
# replace every boot animation the base has
mapfile -t anims < <(sysimg find --image "$IMG" --name bootanimation.zip /system/media /system/product/media /system/system_ext/media)
[[ ${#anims[@]} -gt 0 && -n ${anims[0]} ]] || die "no bootanimation.zip found in the base"
log "boot animation(s) in the base: ${anims[*]}"
anim_args=(); for a in "${anims[@]}"; do anim_args+=(--bootanimation-dst "$a"); done

# fonts removed by remove.txt: drop every family of fonts_customization.xml that names them
FC=/system/product/etc/fonts_customization.xml
replace_args=()
sed -n 's#^/system/product/fonts/\([^/[:space:]#]*\)[[:space:]]*\(\#.*\)\{0,1\}$#\1#p' "$CONFIG/remove.txt" > "$WORK/tmp/removed-fonts.txt"
if [[ -s $WORK/tmp/removed-fonts.txt ]]; then
  grep -qxF fonts_customization.xml <<<"$(sysimg ls --image "$IMG" /system/product/etc)" || die "base lacks $FC"
  sysimg get --image "$IMG" "$FC" "$WORK/tmp/fonts_customization.orig.xml"
  python3 "$HERE/fonts_prune.py" --in "$WORK/tmp/fonts_customization.orig.xml" --out "$WORK/tmp/fonts_customization.xml" \
    --removed "$WORK/tmp/removed-fonts.txt" --report "$OUT/checks/fonts-customization.json"
  replace_args+=(--replace "$WORK/tmp/fonts_customization.xml=$FC")
fi

# adb: the base has ro.adb.secure=0, and its init always turns adb on (debuggable build), so adbd listens
# on TCP 5555 and gives a shell to anyone on the network. ro.adb.secure=1 makes adbd ask the user to
# approve a computer's key first (the only base property changed; see PROP_OVERRIDES in sysimg.py). It is
# set in every prop file that defines it.
prop_files=(/system/build.prop /system/system_ext/etc/build.prop /system/product/etc/build.prop
            /system/system_dlkm/etc/build.prop /system/vendor/build.prop /system/vendor/default.prop
            /system/vendor/etc/device.prop /system/vendor/odm/etc/build.prop /system/vendor/odm_dlkm/etc/build.prop
            /system/vendor/vendor_dlkm/etc/build.prop /system/etc/prop.default)
prop_args=(--prop-override ro.adb.secure=1)
for f in "${prop_files[@]}"; do prop_args+=(--prop-file "$f"); done

sysimg plan --config "$CONFIG" --apks "$APKS" --epoch "$SOURCE_DATE_EPOCH" --label "$LABEL" \
  --bootanimation "$BRANDING/media/bootanimation.zip" "${anim_args[@]}" "${replace_args[@]}" "${prop_args[@]}" \
  --prop "ro.experience.desktop.version=$VERSION" --prop "ro.experience.desktop.base=$base_label" \
  --keep /system/system_ext/priv-app/Launcher3QuickStep --keep /system/system_ext/priv-app/BlissSystemUI \
  --keep /system/system_ext/priv-app/Settings --keep /system/build.prop \
  --out "$WORK/plan.json"
sysimg prune-dirs --image "$IMG" --plan "$WORK/plan.json"

# the shell is privileged and the base enforces ro.control_privapp_permissions: it must be allow-listed
if grep -qE '^desktopos[[:space:]]+system/priv-app[[:space:]]' "$CONFIG/apps.txt"; then
  pp=$CONFIG/overlay/system/etc/permissions/privapp-permissions-com.experience.desktopos.xml
  [[ -f $pp ]] || die "overlay lacks system/etc/permissions/privapp-permissions-com.experience.desktopos.xml"
  grep -q 'package="com.experience.desktopos"' "$pp" || die "the privapp allow-list does not name com.experience.desktopos"
fi

log "editing system.img"
sysimg edit --image "$IMG" --plan "$WORK/plan.json"
set +e; e2fsck -fy "$IMG" >"$WORK/tmp/e2fsck-fix.log" 2>&1; rc=$?; set -e
cp "$WORK/tmp/e2fsck-fix.log" "$OUT/checks/e2fsck-after-edit.log"; echo "rc=$rc" >> "$OUT/checks/e2fsck-after-edit.log"
[[ $rc -le 1 ]] || { cat "$WORK/tmp/e2fsck-fix.log" >&2; die "e2fsck -fy returned $rc"; }
[[ $rc == 0 ]] || log "e2fsck adjusted summary counters after the edit (rc 1)"

# reproducible superblock: the last check time from SOURCE_DATE_EPOCH, not from the build machine's clock
debugfs -w -R "ssv lastcheck @$SOURCE_DATE_EPOCH" "$IMG" >/dev/null 2>&1
log "zero-filling free space (e2image -ra copies only used blocks)"
e2image -ra -p "$IMG" "$IMG.z" 2>"$WORK/tmp/e2image.log" || { cat "$WORK/tmp/e2image.log" >&2; die "e2image failed"; }
mv -f "$IMG.z" "$IMG"
truncate -s "$img_bytes" "$IMG"     # same size as the base image: the installer copies it as is
e2fsck -fn "$IMG" >"$WORK/tmp/e2fsck-final.log" 2>&1 || { cat "$WORK/tmp/e2fsck-final.log" >&2; die "system.img not clean after the edit"; }
sysimg verify --image "$IMG" --plan "$WORK/plan.json" --report "$OUT/checks/system-image.json"
dumpe2fs -h "$IMG" 2>/dev/null | grep -E '^(Block count|Free blocks|Block size|Free inodes):' | tee "$OUT/checks/system-image-free.txt"

# ---------------------------------------------------------------------------------------------
# 3. system.sfs: squashfs (xz or zstd, 1 MiB blocks) holding system.img; the initrd mounts it before
#    system.efs (the kernel has SQUASHFS_XZ and SQUASHFS_ZSTD built in)
log "packing system.sfs (squashfs $SFS_COMP)"
comp_args=(-comp xz)
[[ $SFS_COMP == zstd ]] && comp_args=(-comp zstd -Xcompression-level 19)
mkdir -p "$WORK/sfs"
mv "$IMG" "$WORK/sfs/system.img"
chmod 0644 "$WORK/sfs/system.img"
# (mksquashfs takes its file and filesystem times from SOURCE_DATE_EPOCH, exported above)
mksquashfs "$WORK/sfs" "$ISO/system.sfs" "${comp_args[@]}" -b 1M -no-xattrs -noappend -all-root -no-progress -quiet \
  >"$WORK/tmp/mksquashfs.log" 2>&1 || { cat "$WORK/tmp/mksquashfs.log" >&2; die "mksquashfs failed"; }
unsquashfs -lls "$ISO/system.sfs" > "$OUT/checks/system-sfs.txt"
grep -qE "[[:space:]]${img_bytes}[[:space:]].*/system.img\$" "$OUT/checks/system-sfs.txt" || die "system.sfs does not hold system.img of $img_bytes bytes"
sys_sha=$(sha256sum "$WORK/sfs/system.img" | cut -d' ' -f1)
rm -rf "$WORK/sfs" "$WORK/efs"
log "system.sfs: $(stat -c %s "$ISO/system.sfs") bytes"

# ---------------------------------------------------------------------------------------------
# 4. initrd and installer: our banner and names (text only, GPL sources go into the sources tarball)
log "rebranding initrd.img and install.img"
T=$WORK/tmp
cpio_patch() { python3 "$HERE/cpio_patch.py" "$@"; }
brand() { python3 "$HERE/brand_boot.py" "$@"; }
cpio_patch "$ISO/initrd.img" --extract init="$T/init.orig" --extract scripts/00-ver="$T/00-ver.orig"
brand init "$T/init.orig" "$T/init" --banner "$BRANDING/banner.txt"
brand ver "$T/00-ver.orig" "$T/00-ver" --version "$VERSION"
cpio_patch "$ISO/initrd.img" "$T/initrd.img" --replace init="$T/init" --replace scripts/00-ver="$T/00-ver"
mv "$T/initrd.img" "$ISO/initrd.img"
cpio_patch "$ISO/install.img" --extract scripts/1-install="$T/1-install.orig"
brand installer "$T/1-install.orig" "$T/1-install" --version "$VERSION"
# the boot menus are templates: @VERSION@ becomes the version
mkdir -p "$T/boot"
for f in grub.cfg android.cfg isolinux.cfg; do
  sed "s/@VERSION@/$VERSION/g" "$CONFIG/boot/$f" > "$T/boot/$f"
  ! grep -q '@[A-Z_]*@' "$T/boot/$f" || die "boot/$f has an unfilled placeholder"
done
brand grubtmpl "$T/boot/android.cfg" "$T/android.cfg.install"
# rEFInd (an installer option) is removed with its files: its icons and themes are other vendors' and
# distributions' logos. The installer then offers GRUB only on UEFI (brand_boot.py installer).
INSTALL_DELETE=(refind)
del_args=(); for d in "${INSTALL_DELETE[@]}"; do del_args+=(--delete "$d"); done
cpio_patch "$ISO/install.img" "$T/install.img" --replace scripts/1-install="$T/1-install" \
  --replace grub2/efi/boot/android.cfg="$T/android.cfg.install" "${del_args[@]}"
mv "$T/install.img" "$ISO/install.img"
cpio_patch "$ISO/install.img" --list > "$OUT/checks/install-img.txt"
cpio_patch "$ISO/initrd.img" --list > "$OUT/checks/initrd-img.txt"
if grep -qiE ' (refind|.*/(os|tool|boot)_(mac|win|apple|chrome|android|ubuntu)[^/ ]*\.(png|svg|icns))' "$OUT/checks/install-img.txt"; then
  die "install.img still carries rEFInd or vendor logo files"
fi

# ---------------------------------------------------------------------------------------------
# 5. boot menus, themes, disk info
log "boot menus and themes"
install -m 0644 "$T/boot/grub.cfg" "$ISO/boot/grub/grub.cfg"
install -m 0644 "$T/boot/android.cfg" "$ISO/efi/boot/android.cfg"
install -m 0644 "$T/boot/isolinux.cfg" "$ISO/isolinux/isolinux.cfg"
rm -rf "$ISO/boot/grub/theme"
cp -R "$BRANDING/grub/theme" "$ISO/boot/grub/theme"
install -m 0644 "$BRANDING/isolinux/android-x86.png" "$ISO/isolinux/android-x86.png"
install -m 0644 "$BRANDING/isolinux/android-x86_480p.png" "$ISO/isolinux/android-x86_480p.png"
head -1 "$BRANDING/info.txt" > "$ISO/.disk/info"
rm -f "$ISO/isolinux/boot.cat"   # regenerated by xorriso
# GRUB EFI reads /boot/grub/grub.cfg from the ISO; check that efi.img carries no menu of its own
mdir -/ -b -i "$ISO/boot/grub/efi.img" ::/ > "$OUT/checks/efi-img.txt"
if grep -qiE '\.cfg$' "$OUT/checks/efi-img.txt"; then
  while read -r f; do
    mcopy -n -i "$ISO/boot/grub/efi.img" "$f" "$T/efi.cfg"
    if grep -q 'BlissOS' "$T/efi.cfg"; then
      sed -i "s/BlissOS-16\\.9\\.7 [0-9-]*/Experience Desktop OS $VERSION/g; s/BlissOS/Experience Desktop OS/g" "$T/efi.cfg"
      mcopy -o -i "$ISO/boot/grub/efi.img" "$T/efi.cfg" "$f"
      log "efi.img: rebranded $f"
    fi
    rm -f "$T/efi.cfg"
  done < <(grep -iE '\.cfg$' "$OUT/checks/efi-img.txt")
else
  log "efi.img holds only EFI binaries (no GRUB config): nothing to change there"
fi
find "$ISO" -type d -exec chmod 0755 {} + ; find "$ISO" -type f -exec chmod 0644 {} +

# ---------------------------------------------------------------------------------------------
# 6. the ISO: BIOS (isolinux, isohybrid MBR taken from the base) + UEFI (efi.img, GPT), so it boots
#    from a DVD and from a USB stick written with dd, Rufus (dd mode) or Ventoy
log "building $NAME.iso"
moddate=$(date -u -d "@$SOURCE_DATE_EPOCH" +%Y%m%d%H%M%S00)
rm -f "$OUT/$NAME.iso"
xorriso -as mkisofs -o "$OUT/$NAME.iso" -V "$VOLID" -iso-level 3 -R -J -joliet-long \
  --modification-date="$moddate" \
  -isohybrid-mbr "--interval:local_fs:0s-15s:zero_mbrpt,zero_gpt:$BASE" \
  -partition_cyl_align off -partition_offset 0 --mbr-force-bootable --gpt-iso-not-ro -iso_mbr_part_type 0x00 \
  -c isolinux/boot.cat -b isolinux/isolinux.bin -no-emul-boot -boot-load-size 4 -boot-info-table \
  -eltorito-alt-boot -e boot/grub/efi.img -no-emul-boot -isohybrid-gpt-basdat \
  "$ISO" >"$T/xorriso.log" 2>&1 || { tail -30 "$T/xorriso.log" >&2; die "xorriso failed"; }
iso_bytes=$(stat -c %s "$OUT/$NAME.iso")
log "$NAME.iso: $iso_bytes bytes"

# ---------------------------------------------------------------------------------------------
# 7. checks on the result
C=$OUT/checks
xorriso -indev "$OUT/$NAME.iso" -report_el_torito plain 2>/dev/null > "$C/el-torito.txt"
xorriso -indev "$OUT/$NAME.iso" -report_system_area plain 2>/dev/null > "$C/system-area.txt"
xorriso -indev "$OUT/$NAME.iso" -pvd_info 2>/dev/null > "$C/pvd.txt"
xorriso -indev "$OUT/$NAME.iso" -find / -type f 2>/dev/null | sed "s/^'//; s/'$//" | sort > "$C/files.txt"
grep -qE 'El Torito boot img :[[:space:]]+1[[:space:]]+BIOS[[:space:]]+y[[:space:]]+none' "$C/el-torito.txt" || die "no BIOS El Torito image"
grep -qE 'El Torito boot img :[[:space:]]+2[[:space:]]+UEFI[[:space:]]+y[[:space:]]+none' "$C/el-torito.txt" || die "no UEFI El Torito image"
grep -qE 'El Torito img path :[[:space:]]+1[[:space:]]+/isolinux/isolinux.bin' "$C/el-torito.txt" || die "BIOS image is not isolinux.bin"
grep -qE 'El Torito img path :[[:space:]]+2[[:space:]]+/boot/grub/efi.img' "$C/el-torito.txt" || die "UEFI image is not efi.img"
grep -qE 'El Torito img opts :[[:space:]]+1[[:space:]]+boot-info-table isohybrid-suitable' "$C/el-torito.txt" || die "isolinux.bin lacks boot-info-table"
grep -q 'System area summary: MBR isohybrid' "$C/system-area.txt" || die "no isohybrid MBR"
grep -q 'GPT' "$C/system-area.txt" || die "no GPT for UEFI USB boot"
grep -qE "^Volume Id[[:space:]]+: $VOLID\$" "$C/pvd.txt" || die "volume id is not $VOLID"
for f in /kernel /initrd.img /install.img /system.sfs /isolinux/isolinux.bin /boot/grub/efi.img \
         /boot/grub/grub.cfg /efi/boot/android.cfg /efi/boot/BOOTx64.EFI /boot/grub/theme/theme.txt /.disk/info; do
  grep -qxF "$f" "$C/files.txt" || die "ISO lacks $f"
done
! grep -qxF /system.efs "$C/files.txt" || die "ISO still carries system.efs"
xorriso -osirrox on -indev "$OUT/$NAME.iso" -extract /efi/boot/android.cfg "$T/check-android.cfg" \
  -extract /isolinux/isolinux.cfg "$T/check-isolinux.cfg" -extract /boot/grub/grub.cfg "$T/check-grub.cfg" >/dev/null 2>&1
cmp -s "$T/check-android.cfg" "$T/boot/android.cfg" || die "android.cfg in the ISO differs"
cmp -s "$T/check-isolinux.cfg" "$T/boot/isolinux.cfg" || die "isolinux.cfg in the ISO differs"
cmp -s "$T/check-grub.cfg" "$T/boot/grub.cfg" || die "grub.cfg in the ISO differs"

if [[ $iso_bytes -ge $MAX_BYTES ]]; then
  if [[ $SPLIT == 1 ]]; then
    log "ISO is $iso_bytes bytes (>= $MAX_BYTES): splitting into 2000 MiB parts"
    split -b 2000M -d -a 2 "$OUT/$NAME.iso" "$OUT/$NAME.iso.part"
    rm -f "$OUT/$NAME.iso"
  else
    rm -f "$OUT/$NAME.iso"
    die "ISO is $iso_bytes bytes, not below $MAX_BYTES (GitHub's asset limit); use --split"
  fi
fi

# ---------------------------------------------------------------------------------------------
# 8. sources (GPL: our initrd/installer scripts as shipped, the remaster tooling) and the manifest
log "sources tarball and manifest"
SRC=$WORK/src/$NAME-sources
rm -rf "$WORK/src"; mkdir -p "$SRC/initrd" "$SRC/install"
cp "$T/init" "$T/00-ver" "$SRC/initrd/"; cp "$T/init.orig" "$SRC/initrd/init.base"; cp "$T/00-ver.orig" "$SRC/initrd/00-ver.base"
cp "$T/1-install" "$T/android.cfg.install" "$SRC/install/"; cp "$T/1-install.orig" "$SRC/install/1-install.base"
mkdir -p "$SRC/repo/scripts" "$SRC/repo/.github/workflows" "$SRC/repo/apps/experience-suite"
cp -R "$REPO/scripts/desktopos" "$SRC/repo/scripts/"
cp -R "$CONFIG" "$SRC/repo/desktop-os"
# the Experience apps (the shell and the suite apps preinstalled from apps.txt), without build outputs
tar -C "$REPO/apps/experience-suite" --exclude=./build --exclude='./*/build' --exclude=.gradle --exclude=.kotlin \
  --exclude=local.properties --exclude='*.jks' --exclude='*.keystore' --exclude='.idea' -cf - . \
  | tar -C "$SRC/repo/apps/experience-suite" -xf -
[[ -f $SRC/repo/apps/experience-suite/settings.gradle.kts ]] || die "app sources missing from the sources tarball"
cp "$REPO/.github/workflows/experience-desktop-os.yml" "$SRC/repo/.github/workflows/" 2>/dev/null || true
find "$SRC" -name __pycache__ -prune -exec rm -rf {} +
ksrc=$(lock kernel_source_url); kref=$(lock kernel_source_ref); krel=$(lock kernel_release)
sed -e "s|@BASE_NAME@|$(lock name)|g" -e "s|@BASE_URL@|$(lock url)|g" -e "s|@BASE_SHA256@|$want_sha|g" \
    -e "s|@KERNEL_RELEASE@|$krel|g" -e "s|@KERNEL_URL@|$ksrc|g" -e "s|@KERNEL_REF@|$kref|g" \
    -e "s|@KERNELSU_URL@|$(lock kernelsu_source_url)|g" -e "s|@KERNELSU_REF@|$(lock kernelsu_source_ref)|g" \
    -e "s|@INSTALLER_URL@|$(lock installer_source_url)|g" -e "s|@INSTALLER_REF@|$(lock installer_source_ref)|g" \
    "$HERE/NOTICE.in" > "$SRC/NOTICE"
if [[ -f $CONFIG/third-party-sources.txt ]]; then
  { echo; echo; sed -e "s|@KERNEL_RELEASE@|$krel|g" "$CONFIG/third-party-sources.txt"; } >> "$SRC/NOTICE"
fi
sed -i "s|@VERSION@|$VERSION|g" "$SRC/NOTICE"
grep -q '@[A-Z_]*@' "$SRC/NOTICE" && die "NOTICE has an unfilled placeholder"
cp "$SRC/NOTICE" "$OUT/NOTICE.txt"
tar --sort=name --mtime="@$SOURCE_DATE_EPOCH" --owner=0 --group=0 --numeric-owner -C "$WORK/src" -cf - "$NAME-sources" \
  | xz -9e -T1 > "$OUT/${NAME%-x86_64}-sources.tar.xz"

python3 "$HERE/manifest.py" --plan "$WORK/plan.json" --lock "$LOCK" --config "$CONFIG" --out-dir "$OUT" \
  --name "$NAME" --system-img-bytes "$img_bytes" --system-img-sha256 "$sys_sha" \
  --system-sfs-bytes "$(stat -c %s "$ISO/system.sfs")" --iso-bytes "$iso_bytes" --epoch "$SOURCE_DATE_EPOCH" \
  --volid "$VOLID" --version "$VERSION" --sfs-comp "$SFS_COMP" "${INSTALL_DELETE[@]/#/--install-img-deleted=}" > "$OUT/$NAME.manifest.json"

mapfile -t outs < <(cd "$OUT" && find . -maxdepth 1 -type f ! -name SHA256SUMS -printf '%f\n' | sort)
( cd "$OUT" && sha256sum "${outs[@]}" > SHA256SUMS.tmp && mv SHA256SUMS.tmp SHA256SUMS )
log "done:"
( cd "$OUT" && ls -l )
