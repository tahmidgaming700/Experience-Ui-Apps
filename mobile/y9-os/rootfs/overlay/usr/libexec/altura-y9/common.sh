#!/bin/bash
# Altura OS Mobile (Y9): helpers shared by the /usr/libexec/altura-y9 scripts (sourced, bash).
#
# ALTURA_Y9_TEST_ROOT (tests only) prefixes every absolute path that is read or written
# (/run, /sys, /proc, /etc, /usr, /var, /android, /altura, /home), so the scripts can run
# against fake trees. It is never set on the phone.

AY_ROOT=${ALTURA_Y9_TEST_ROOT:-}
AY_RUN=$AY_ROOT/run/altura
AY_BOOTENV=$AY_RUN/boot.env
AY_SYS=$AY_ROOT/sys
# shellcheck disable=SC2034
AY_PROC_MOUNTS=${ALTURA_Y9_PROC_MOUNTS:-$AY_ROOT/proc/self/mounts}

# Partitions the kernel itself writes (BFM records, logs). Left writable as on stock (D10 L2).
# shellcheck disable=SC2034
AY_KERNEL_WRITTEN_PARTS="bootfail_info rrecord dfx bootfail_info_a rrecord_a dfx_a"
# Partitions that may be mounted on the host besides the store (always read-only).
# shellcheck disable=SC2034
AY_RO_MOUNT_PARTS="vendor vendor_a odm odm_a preavs preavs_a"

ay_log() {
	printf '%s: %s\n' "${AY_PROG:-altura-y9}" "$*"
}

# Read /run/altura/boot.env into variables named ALTURA_*. The file is never sourced: only
# lines KEY=VALUE with an upper-case ALTURA_ key and a plain value are accepted.
ay_load_bootenv() {
	local line key val
	[ -f "$AY_BOOTENV" ] || return 1
	while IFS= read -r line || [ -n "$line" ]; do
		case $line in
			ALTURA_*=*) ;;
			*) continue ;;
		esac
		key=${line%%=*}
		val=${line#*=}
		val=${val%%[[:space:]]#*}
		[[ $key =~ ^ALTURA_[A-Z0-9_]+$ ]] || continue
		[[ $val =~ ^[A-Za-z0-9_./:,+-]*$ ]] || continue
		printf -v "$key" '%s' "$val"
	done < "$AY_BOOTENV"
	return 0
}

# Name of the block device behind a /dev path ("" if none).
ay_devname() {
	local p=$1 r
	case $p in
		/dev/*) ;;
		*) return 0 ;;
	esac
	if [ -z "$AY_ROOT" ] && [ -e "$p" ]; then
		r=$(readlink -f -- "$p" 2>/dev/null) || r=$p
	else
		r=$p
	fi
	printf '%s\n' "${r##*/}"
}

ay_partname() {
	local u=$AY_SYS/class/block/$1/uevent line
	[ -f "$u" ] || return 0
	while IFS= read -r line; do
		case $line in
			PARTNAME=*) printf '%s\n' "${line#PARTNAME=}"; return 0 ;;
		esac
	done < "$u"
}

# Whole disk that holds partition $1 (or $1 itself if it is a disk).
ay_disk_of() {
	local n=$1 real
	if [ -d "$AY_SYS/block/$n" ]; then
		printf '%s\n' "$n"
		return 0
	fi
	if [ -e "$AY_SYS/class/block/$n/partition" ]; then
		real=$(cd -P "$AY_SYS/class/block/$n/.." 2>/dev/null && pwd) || return 0
		printf '%s\n' "${real##*/}"
	fi
}

# Internal whole disks, one per line:
#  - mmcblkN whose device type is not "SD" (eMMC), plus its mmcblkNbootM and mmcblkNrpmb nodes;
#  - sd* disks with removable = 0 (UFS LUNs);
#  - any other disk that holds the userdata store or the vendor partition (QEMU: vda).
# loop, ram, zram, dm, md, nbd and sr devices are never disks of internal storage.
ay_internal_disks() {
	local d n t rem extra=""
	if [ "${ALTURA_STORE_KIND:-}" = userdata ] && [ -n "${ALTURA_STORE_DEV:-}" ]; then
		extra="$extra $(ay_disk_of "$(ay_devname "$ALTURA_STORE_DEV")")"
	fi
	if [ -n "${ALTURA_VENDOR_DEV:-}" ]; then
		extra="$extra $(ay_disk_of "$(ay_devname "$ALTURA_VENDOR_DEV")")"
	fi
	for d in "$AY_SYS"/block/*; do
		[ -e "$d" ] || continue
		n=${d##*/}
		case $n in
			loop*|ram*|zram*|dm-*|md*|nbd*|sr*) continue ;;
			mmcblk*boot*|mmcblk*rpmb)
				t=$(cat "$AY_SYS/block/${n%%[br]*}/device/type" 2>/dev/null || echo unknown)
				[ "$t" = SD ] || printf '%s\n' "$n"
				;;
			mmcblk*)
				t=$(cat "$d/device/type" 2>/dev/null || echo unknown)
				[ "$t" = SD ] || printf '%s\n' "$n"
				;;
			sd*)
				rem=$(cat "$d/removable" 2>/dev/null || echo 0)
				[ "$rem" = 1 ] || printf '%s\n' "$n"
				;;
			*)
				case " $extra " in
					*" $n "*) printf '%s\n' "$n" ;;
				esac
				;;
		esac
	done
}

# Partitions of disk $1, one per line.
ay_partitions() {
	local p
	for p in "$AY_SYS/block/$1"/"$1"*; do
		[ -e "$p/partition" ] && printf '%s\n' "${p##*/}"
	done
	return 0
}

ay_sha256() {
	sha256sum -- "$1" 2>/dev/null | cut -d' ' -f1
}
