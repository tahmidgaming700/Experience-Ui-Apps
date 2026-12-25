#!/bin/sh
# P4 (design 5.6): the Android container's block-device rules on a cgroup-v1 devices hierarchy.
# TEST ONLY: runs as /init's child inside a QEMU test guest on the 4.9 QEMU test kernel, on a
# synthetic test disk. It never writes a byte to any device: the write test only OPENS a partition
# of the test disk read-write (and expects the open to be refused).
#
#   cgroup-devices-test.sh <lxc-android-blockdev.conf> [<disk, default vda>]
#
# 1. mounts the cgroup-v1 devices controller and creates a child group;
# 2. every "lxc.cgroup.devices.deny = X" line of the conf becomes "echo X > devices.deny" in the
#    child, plus "b <maj:min> rwm" for the whole disk (what lxc-blockdev-rules generates at start
#    for every internal whole-disk node; the conf's lxc.include points at that generated file);
# 3. moves itself into the child and checks:
#      opening a partition of the disk for writing fails with EPERM;
#      reading that partition works;
#      opening the whole disk for reading fails with EPERM.
# Output: "ALTURA-P4 <key> <value>" lines; the last is "ALTURA-P4 result pass|fail".
set -u
CONF=${1:-}
DISK=${2:-vda}
say() { echo "ALTURA-P4 $*"; }
if [ -z "$CONF" ] || [ ! -r "$CONF" ]; then
	say result "fail no-conf"
	exit 1
fi
fail=0

mkdir -p /sys/fs/cgroup
mount -t tmpfs cgroup_root /sys/fs/cgroup 2>/dev/null
mkdir -p /sys/fs/cgroup/devices
if ! mount -t cgroup -o devices devices /sys/fs/cgroup/devices; then
	say result "fail cannot-mount-devices-cgroup"
	exit 1
fi
CHILD=/sys/fs/cgroup/devices/altura-p4
mkdir -p "$CHILD"

if [ ! -r "/sys/block/$DISK/dev" ]; then
	say result "fail no-disk-$DISK"
	exit 1
fi
MAJMIN=$(cat "/sys/block/$DISK/dev")
PART=""
for p in "/sys/block/$DISK/$DISK"*; do
	[ -r "$p/partition" ] || continue
	PART=/dev/$(basename "$p")
	break
done
if [ -z "$PART" ] || [ ! -b "$PART" ]; then
	say result "fail no-partition-on-$DISK"
	exit 1
fi
say disk "/dev/$DISK $MAJMIN partition $PART"

RULES=/tmp/altura-p4-rules
sed -n 's/^[[:space:]]*lxc\.cgroup\.devices\.deny[[:space:]]*=[[:space:]]*//p' "$CONF" | sed 's/[[:space:]]*$//' > "$RULES"
if [ ! -s "$RULES" ]; then
	say result "fail no-deny-lines"
	exit 1
fi
if grep -q '^[[:space:]]*lxc\.include' "$CONF"; then
	say include "conf includes a generated file: using its whole-disk line for $DISK"
fi
echo "b $MAJMIN rwm" >> "$RULES"
while IFS= read -r rule; do
	[ -n "$rule" ] || continue
	if echo "$rule" > "$CHILD/devices.deny"; then
		say rule "ok $rule"
	else
		say rule "error $rule"
		fail=1
	fi
done < "$RULES"
say devices_list "$(tr '\n' ';' < "$CHILD/devices.list")"

echo "$$" > "$CHILD/tasks"
if grep -q "altura-p4" "/proc/$$/cgroup"; then
	say moved yes
else
	say moved no
	fail=1
fi

# write open of a partition (O_RDWR, nothing is written): must be refused with EPERM
out=$( (exec 3<>"$PART") 2>&1 )
rc=$?
case "$out" in
	*"Operation not permitted"*) say write_open "refused-eperm" ;;
	*)
		if [ $rc -eq 0 ]; then say write_open "ALLOWED"; else say write_open "refused-other $out"; fi
		fail=1
		;;
esac

# read of the same partition: must work
n=$(head -c 4096 "$PART" 2>/dev/null | wc -c)
if [ "$n" -eq 4096 ]; then
	say partition_read ok
else
	say partition_read "failed ($n bytes)"
	fail=1
fi

# read open of the whole disk: must be refused with EPERM (b maj:min rwm)
out=$( { head -c 512 "/dev/$DISK" | wc -c; } 2>&1 )
case "$out" in
	*"Operation not permitted"*) say wholedisk_read "refused-eperm" ;;
	*)
		say wholedisk_read "NOT-REFUSED $(echo "$out" | tr '\n' ' ')"
		fail=1
		;;
esac

if [ $fail -eq 0 ]; then say result pass; else say result fail; fi
exit $fail
