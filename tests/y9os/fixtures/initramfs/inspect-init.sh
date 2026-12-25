#!/bin/sh
# SYNTHETIC QEMU inspector /init (TEST ONLY, never shipped). Boots with the test disk attached
# READ-ONLY, mounts one filesystem read-only and prints the sha256 of every file, so the host can
# compare the store and Android's files before/after a scenario without mounting f2fs itself.
# Kernel command line: inspect.dev=<name or PARTNAME:name> inspect.fs=f2fs|ext4|vfat|exfat
PATH=/bin
export PATH
mkdir -p /proc /sys /dev /mnt
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
p() {
	echo "<5>INSPECT $*" >/dev/kmsg
}
kv=$(uname -r)
while read -r m; do
	insmod "/altura/test/lib/modules/$kv/$m" 2>/dev/null
done </altura/test/modules.list
arg() {
	read -r cl </proc/cmdline
	for w in $cl; do
		case $w in "$1"=*) echo "${w#*=}" ;; esac
	done
}
want=$(arg inspect.dev)
fs=$(arg inspect.fs)
dev=""
i=0
while [ -z "$dev" ] && [ "$i" -lt 40 ]; do
	case $want in
	PARTNAME:*)
		for u in /sys/class/block/*/uevent; do
			if grep -qx "PARTNAME=${want#PARTNAME:}" "$u"; then
				d=${u%/uevent}
				dev=/dev/${d##*/}
			fi
		done
		;;
	*) [ -e "/sys/class/block/$want" ] && dev=/dev/$want ;;
	esac
	[ -n "$dev" ] || sleep 0.5
	i=$((i + 1))
done
case $fs in
ext4) opts=ro,noload ;;
*) opts=ro ;;
esac
if [ -n "$dev" ] && mount -t "$fs" -o "$opts" "$dev" /mnt; then
	p "mounted $dev $fs"
	cd /mnt || exit 1
	find . -type d | sort | while read -r f; do p "dir $f"; done
	find . -type f | sort | while read -r f; do p "file $(sha256sum "$f" | cut -d ' ' -f 1) $f"; done
	cd /
	umount /mnt
else
	p "mount-failed ${dev:-nodev} $fs"
fi
p "done"
poweroff -f
