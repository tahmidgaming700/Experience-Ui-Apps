#!/usr/bin/env bash
# Quick QEMU boot check of a built Altura OS kernel package (no root fs needed).
#
#   scripts/altura/kernel/smoke-test.sh <linux-image-*-altura_*_amd64.deb> [uefi|bios|both]
#
# Boots the package's vmlinuz with a tiny busybox initramfs and checks, from
# inside the guest: the kernel version, UEFI + the firmware's ACPI BGRT boot
# logo table (OVMF draws a logo and publishes BGRT), DMI ids, binderfs mounting
# (mount -t binder binder /dev/binderfs), a simpledrm DRM device, and loading
# a signed module (virtio-gpu and its dependencies) without an "unsigned
# module" taint. Default mode: both (UEFI with OVMF, then BIOS with SeaBIOS).
# Uses KVM when /dev/kvm is usable, otherwise TCG (slow, a few minutes).
#
# Needs: qemu-system-x86_64, ovmf, a static busybox (busybox-static),
# dpkg-deb, cpio, gzip, xz, depmod (kmod), python3.
# Environment: ALTURA_SMOKE_WORK (scratch dir, default mktemp), OVMF_CODE,
# OVMF_VARS, BUSYBOX, ALTURA_SMOKE_TIMEOUT (seconds per boot, default 900).
# Every guest result line starts with "ALTURA-KT "; exit 0 only if all pass.
set -euo pipefail

die() { echo "smoke-test.sh: error: $*" >&2; exit 2; }
log() { echo "==> $*" >&2; }

if [ $# -lt 1 ] || [ $# -gt 2 ]; then die "usage: $0 <linux-image deb> [uefi|bios|both]"; fi
DEB=$(readlink -f "$1")
MODE=${2:-both}
case "$MODE" in uefi | bios | both) ;; *) die "mode must be uefi, bios or both" ;; esac
[ -f "$DEB" ] || die "no such file: $1"
TIMEOUT=${ALTURA_SMOKE_TIMEOUT:-900}

for tool in qemu-system-x86_64 dpkg-deb cpio gzip xz depmod python3 timeout; do
	command -v "$tool" >/dev/null 2>&1 || die "required tool '$tool' not found"
done

BUSYBOX=${BUSYBOX:-$(command -v busybox || true)}
if [ -z "$BUSYBOX" ] || [ ! -x "$BUSYBOX" ]; then die "busybox not found (apt-get install busybox-static)"; fi
if ldd "$BUSYBOX" >/dev/null 2>&1; then
	die "$BUSYBOX is dynamically linked; install busybox-static or set BUSYBOX"
fi

find_first() { for f in "$@"; do [ -f "$f" ] && { echo "$f"; return 0; }; done; return 1; }
if [ "$MODE" != bios ]; then
	OVMF_CODE=${OVMF_CODE:-$(find_first /usr/share/OVMF/OVMF_CODE_4M.fd /usr/share/OVMF/OVMF_CODE.fd /usr/share/ovmf/OVMF.fd || true)}
	OVMF_VARS=${OVMF_VARS:-$(find_first /usr/share/OVMF/OVMF_VARS_4M.fd /usr/share/OVMF/OVMF_VARS.fd || true)}
	[ -n "$OVMF_CODE" ] || die "OVMF firmware not found (apt-get install ovmf)"
fi

if [ -n "${ALTURA_SMOKE_WORK:-}" ]; then
	mkdir -p "$ALTURA_SMOKE_WORK"
	W=$(mktemp -d "$ALTURA_SMOKE_WORK/smoke.XXXXXX")
else
	W=$(mktemp -d "${TMPDIR:-/tmp}/altura-smoke.XXXXXX")
fi
log "work dir: $W"

log "unpack $(basename "$DEB")"
dpkg-deb -x "$DEB" "$W/pkg"
VMLINUZ=$(find "$W/pkg/boot" -maxdepth 1 -name 'vmlinuz-*' | head -n1)
[ -n "$VMLINUZ" ] || die "no /boot/vmlinuz-* in the package"
KREL=${VMLINUZ##*/vmlinuz-}
# shellcheck disable=SC2001,SC2016  # escape regex metacharacters (6.18.70-altura, 6.12.1+deb13-amd64)
KREL_RE=$(sed 's/[][\.*^$()+?{}|]/\\&/g' <<<"$KREL")
if [ -d "$W/pkg/usr/lib/modules/$KREL" ]; then MODBASE="$W/pkg/usr"; else MODBASE="$W/pkg"; fi
MODDIR="$MODBASE/lib/modules/$KREL"
[ -d "$MODDIR" ] || die "no /lib/modules/$KREL or /usr/lib/modules/$KREL in the package"
[ -f "$MODDIR/modules.dep" ] || depmod -b "$MODBASE" "$KREL"

# virtio-gpu plus its dependencies, in load order, decompressed (insmod does
# not need to know about xz; the signature is inside the uncompressed .ko).
mkdir -p "$W/initrd/mods"
python3 -I - "$MODDIR/modules.dep" virtio-gpu >"$W/initrd/mods/order" <<'PY'
import os, sys
deps = {}
with open(sys.argv[1]) as handle:
    for line in handle:
        mod, _, rest = line.partition(":")
        deps[mod.strip()] = rest.split()
def name(path):
    base = os.path.basename(path)
    return base.split(".ko")[0]
by_name = {name(p): p for p in deps}
target = by_name.get(sys.argv[2]) or by_name.get(sys.argv[2].replace("-", "_"))
if target is None:
    sys.exit("module %s not in modules.dep" % sys.argv[2])
order, seen = [], set()
def visit(path):
    if path in seen:
        return
    seen.add(path)
    for dep in deps.get(path, []):
        visit(dep)
    order.append(path)
visit(target)
print("\n".join(order))
PY
while read -r rel; do
	src="$MODDIR/$rel"
	dst="$W/initrd/mods/$(basename "${rel%.xz}")"
	case "$rel" in
		*.xz) xz -dc "$src" >"$dst" ;;
		*.zst) zstd -dcq "$src" >"$dst" ;;
		*.gz) gzip -dc "$src" >"$dst" ;;
		*) cp "$src" "$dst" ;;
	esac
done <"$W/initrd/mods/order"
sed -i -E 's#.*/##; s#\.(xz|zst|gz)$##' "$W/initrd/mods/order"

mkdir -p "$W/initrd/bin" "$W/initrd/dev" "$W/initrd/proc" "$W/initrd/sys" "$W/initrd/tmp"
cp "$BUSYBOX" "$W/initrd/bin/busybox"
cat >"$W/initrd/init" <<'INIT'
#!/bin/busybox sh
/bin/busybox --install -s /bin
export PATH=/bin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
say() { echo "ALTURA-KT $*"; }
echo
say version "$(cat /proc/version)"
if [ -d /sys/firmware/efi ]; then say efi yes; else say efi no; fi
B=/sys/firmware/acpi/bgrt
if [ -d "$B" ]; then
	say bgrt "present status=$(cat $B/status) type=$(cat $B/type) xoffset=$(cat $B/xoffset) yoffset=$(cat $B/yoffset) image_bytes=$(wc -c <$B/image) image_magic=$(head -c 2 $B/image)"
else
	say bgrt missing
fi
D=/sys/class/dmi/id
if [ -r $D/sys_vendor ]; then
	say dmi "sys_vendor=$(cat $D/sys_vendor) product_name=$(cat $D/product_name) board_vendor=$(cat $D/board_vendor 2>/dev/null)"
else
	say dmi missing
fi
mkdir -p /dev/binderfs
if grep -qw binder /proc/filesystems && mount -t binder binder /dev/binderfs && [ -c /dev/binderfs/binder-control ]; then
	say binderfs "ok $(ls /dev/binderfs | tr '\n' ' ')"
else
	say binderfs fail
fi
drm_list() {
	for c in /sys/class/drm/card[0-9]; do
		[ -e "$c" ] || continue
		drv=$(readlink "$c/device/driver" 2>/dev/null)
		printf '%s:%s ' "${c##*/}" "${drv##*/}"
	done
}
say drm_boot "$(drm_list)"
modok=yes
for m in $(cat /mods/order); do
	if ! insmod "/mods/$m" 2>/tmp/insmod.err; then
		modok="no ($m: $(cat /tmp/insmod.err))"
		break
	fi
done
say module_load "$modok $(cat /mods/order | tr '\n' ' ')"
sleep 2
say drm_after_modules "$(drm_list)"
if dmesg | grep -q 'module verification failed'; then say module_sig unsigned; else say module_sig ok; fi
say tainted "$(cat /proc/sys/kernel/tainted)"
say done
sync
poweroff -f
INIT
chmod +x "$W/initrd/init"
(cd "$W/initrd" && find . | LC_ALL=C sort | cpio -o -H newc --quiet | gzip -9) >"$W/initrd.gz"

ACCEL=(-accel tcg)
if [ -w /dev/kvm ]; then ACCEL=(-accel kvm -cpu host); else ACCEL+=(-cpu max); fi

FAILED=0
# check <file> <key> <pattern>: the guest line for key must match the regex
check() {
	local line
	# firmware may leave escape sequences in front of the first guest line
	line=$(tr -d '\r' <"$1" | grep -aoE "ALTURA-KT $2( .*|$)" | head -n1 || true)
	if [ -n "$line" ] && grep -Eq -- "$3" <<<"$line"; then
		echo "PASS $2: ${line#ALTURA-KT "$2" }"
	else
		echo "FAIL $2: ${line:-<no line>} (wanted /$3/)"
		FAILED=1
	fi
}

boot() {
	local mode=$1 log="$W/serial-$1.log" fw=() display=()
	if [ "$mode" = uefi ]; then
		cp "$OVMF_VARS" "$W/vars.fd" 2>/dev/null || true
		fw=(-drive "if=pflash,format=raw,readonly=on,file=$OVMF_CODE")
		[ -f "$W/vars.fd" ] && fw+=(-drive "if=pflash,format=raw,file=$W/vars.fd")
	fi
	display=(-vga none -device virtio-vga)
	log "boot ($mode, ${ACCEL[1]}), timeout ${TIMEOUT}s"
	local start=$SECONDS
	timeout "$TIMEOUT" qemu-system-x86_64 -machine q35 "${ACCEL[@]}" -m 1536 -smp 2 \
		"${fw[@]}" "${display[@]}" -display none -monitor none -no-reboot \
		-serial "file:$log" -kernel "$VMLINUZ" -initrd "$W/initrd.gz" \
		-append "console=ttyS0,115200 loglevel=4 panic=-1" || true
	log "$mode boot finished in $((SECONDS - start)) s; serial log $log"
	echo "--- $mode ---"
	check "$log" version "Linux version $KREL_RE "
	check "$log" binderfs '^ALTURA-KT binderfs ok .*binder-control'
	check "$log" module_load '^ALTURA-KT module_load yes '
	check "$log" module_sig '^ALTURA-KT module_sig ok$'
	check "$log" dmi 'sys_vendor=.+'
	if [ "$mode" = uefi ]; then
		check "$log" efi '^ALTURA-KT efi yes$'
		check "$log" bgrt '^ALTURA-KT bgrt present status=1 .*image_magic=BM'
		check "$log" drm_boot 'simple-framebuffer'
		check "$log" drm_after_modules 'virtio'
	else
		check "$log" efi '^ALTURA-KT efi no$'
	fi
	check "$log" "done" '^ALTURA-KT done$'
}

case "$MODE" in
	uefi) boot uefi ;;
	bios) boot bios ;;
	both) boot uefi; boot bios ;;
esac

if [ "$FAILED" = 0 ]; then echo "SMOKE TEST PASSED ($KREL)"; else echo "SMOKE TEST FAILED ($KREL)"; fi
exit "$FAILED"
