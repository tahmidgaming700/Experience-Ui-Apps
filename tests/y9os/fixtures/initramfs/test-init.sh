#!/bin/sh
# SYNTHETIC QEMU test rootfs /sbin/init for the initramfs scenarios (TEST ONLY, never shipped).
# Reports what the initramfs handed over, then leaves through /run/initramfs/shutdown like
# systemd-shutdown does (or, with altura.test_action=crash, writes and fsyncs a file in the
# store and crashes so that the f2fs userdata is left unclean).
PATH=/bin
export PATH

k() {
	echo "<5>ALTURA-INIT-TEST $*" >/dev/kmsg
}

k reached
k "cmdline $(cat /proc/cmdline)"
while read -r l; do
	k "bootenv $l"
done </run/altura/boot.env
for b in /sys/class/block/*; do
	n=${b##*/}
	pn=$(sed -n 's/^PARTNAME=//p' "$b/uevent")
	k "ro $n ${pn:--} $(cat "$b/ro")"
done
k "mounts $(cut -d ' ' -f 1-4 /proc/mounts | tr '\n' ';')"
if [ -d /altura/store/altura ]; then
	cd /altura/store || exit 1
	find . -path ./altura -prune -o -type f -print | sort | while read -r f; do
		k "file $(sha256sum "$f" | cut -d ' ' -f 1) $f"
	done
	cd / || exit 1
fi
case " $(cat /proc/cmdline) " in
*" altura.test_action=crash "*)
	dd if=/proc/version of=/altura/store/altura/crash-test.txt conv=fsync 2>/dev/null
	k crash
	echo b >/proc/sysrq-trigger
	sleep 30
	;;
esac
k "done"
mkdir -p /run/initramfs/oldroot /run/initramfs/dev /run/initramfs/proc /run/initramfs/sys
mount --bind /run/initramfs /run/initramfs
cd /run/initramfs || exit 1
pivot_root . oldroot
/oldroot/bin/busybox mount --move /oldroot/dev /dev
/oldroot/bin/busybox mount --move /oldroot/proc /proc
/oldroot/bin/busybox mount --move /oldroot/sys /sys
exec /shutdown poweroff
