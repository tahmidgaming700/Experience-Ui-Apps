# shellcheck shell=sh disable=SC2034
# Altura OS Mobile (Y9) initramfs: block discovery by GPT PARTNAME, filesystem detection by
# magic (never blkid), microSD detection and the read-only protection step (design D10 L2).
#
# Needs common.sh. Paths are prefixed with ALTURA_PREFIX for the unit tests.

SYSCB="$ALTURA_PREFIX/sys/class/block"
DEVDIR="$ALTURA_PREFIX/dev"

# Partitions left as stock (kernel-written BFM/log records), with or without _a.
PROTECT_EXCEPT="bootfail_info bootfail_info_a rrecord rrecord_a dfx dfx_a"
USERDATA_NAMES="userdata USERDATA UDA DATAFS"

# The block device table is read once per scan (few processes: this runs as PID 1 on a slow
# boot path). BLK_TABLE has one line per node: "<name> <disk> <partname or ->".
BLK_TABLE=""

# blk_scan: (re)read /sys/class/block into BLK_TABLE.
blk_scan() {
	BLK_TABLE=""
	for _bs in "$SYSCB"/*; do
		[ -e "$_bs" ] || continue
		_bs_n=${_bs##*/}
		_bs_d=$_bs_n
		if [ -e "$_bs/partition" ]; then
			_bs_d=$(readlink -f "$_bs")
			_bs_d=${_bs_d%/*}
			_bs_d=${_bs_d##*/}
		fi
		_bs_p=-
		if [ -r "$_bs/uevent" ]; then
			while IFS= read -r _bs_l; do
				case $_bs_l in
				PARTNAME=*) _bs_p=${_bs_l#PARTNAME=} ;;
				esac
			done <"$_bs/uevent"
		fi
		[ -n "$_bs_p" ] || _bs_p=-
		BLK_TABLE="$BLK_TABLE$_bs_n $_bs_d $_bs_p
"
	done
}

# part_name NAME: PARTNAME of NAME (empty if none).
part_name() {
	[ -n "$BLK_TABLE" ] || blk_scan
	while read -r _pn_n _pn_d _pn_p; do
		if [ "$_pn_n" = "$1" ]; then
			[ "$_pn_p" = - ] || printf '%s\n' "$_pn_p"
			return 0
		fi
	done <<EOF
$BLK_TABLE
EOF
	return 0
}

is_partition() {
	[ -e "$SYSCB/$1/partition" ]
}

# jkm_name PARTNAME: true for partition names of the JKM internal disk.
jkm_name() {
	case $1 in
	xloader* | fastboot* | dts* | dto* | oeminfo* | nvme* | modem* | secure_storage* | vbmeta* | \
		kernel* | recovery_* | erecovery_* | system* | vendor* | odm* | product* | cust* | cache* | \
		userdata | USERDATA | UDA | DATAFS | misc* | bootfail_info* | rrecord* | dfx* | preavs* | \
		version* | preload* | teeos* | trustfirmware* | sensorhub* | fw_* | hisee* | frp* | persist* | \
		splash* | reserved* | boot*) return 0 ;;
	esac
	return 1
}

# disk_of NAME: the whole-disk name that holds partition NAME (NAME itself for a disk).
disk_of() {
	[ -n "$BLK_TABLE" ] || blk_scan
	while read -r _do_n _do_d _do_p; do
		if [ "$_do_n" = "$1" ]; then
			printf '%s\n' "$_do_d"
			return 0
		fi
	done <<EOF
$BLK_TABLE
EOF
	printf '%s\n' "$1"
}

# list_disks: whole-disk block devices, without loop, ram, zram, dm, md, sr and nbd nodes.
list_disks() {
	[ -n "$BLK_TABLE" ] || blk_scan
	while read -r _ld_n _ld_d _ld_p; do
		[ -n "$_ld_n" ] || continue
		[ "$_ld_n" = "$_ld_d" ] || continue
		case $_ld_n in
		loop* | ram* | zram* | dm-* | md* | sr* | nbd*) continue ;;
		esac
		printf '%s\n' "$_ld_n"
	done <<EOF
$BLK_TABLE
EOF
}

# partitions_of DISK: partition names of DISK.
partitions_of() {
	[ -n "$BLK_TABLE" ] || blk_scan
	while read -r _po_n _po_d _po_p; do
		if [ -n "$_po_n" ] && [ "$_po_d" = "$1" ] && [ "$_po_n" != "$1" ]; then
			printf '%s\n' "$_po_n"
		fi
	done <<EOF
$BLK_TABLE
EOF
}

# find_part NAME...: a partition whose PARTNAME is NAME (the first NAME found wins).
find_part() {
	[ -n "$BLK_TABLE" ] || blk_scan
	for _fp_w in "$@"; do
		while read -r _fp_n _fp_d _fp_p; do
			if [ -n "$_fp_n" ] && [ "$_fp_p" = "$_fp_w" ]; then
				printf '%s\n' "$_fp_n"
				return 0
			fi
		done <<EOF
$BLK_TABLE
EOF
	done
	return 1
}

# in_list WORD LIST: true if WORD is one of the space-separated LIST.
in_list() {
	for _il in $2; do
		if [ "$_il" = "$1" ]; then
			return 0
		fi
	done
	return 1
}

# internal_disks USERDATA_PART EXCLUDED_DISK: the disk holding userdata plus every
# non-removable disk with a JKM partition name (UFS LUNs), never EXCLUDED_DISK.
internal_disks() {
	_id_out=""
	if [ -n "$1" ]; then
		_id_out=$(disk_of "$1")
	fi
	for _id_d in $(list_disks); do
		[ "$_id_d" = "$2" ] && continue
		in_list "$_id_d" "$_id_out" && continue
		[ "$(cat "$SYSCB/$_id_d/removable" 2>/dev/null)" = 1 ] && continue
		for _id_p in $(partitions_of "$_id_d"); do
			if jkm_name "$(part_name "$_id_p")"; then
				_id_out="$_id_out $_id_d"
				break
			fi
		done
	done
	printf '%s\n' "$_id_out"
}

# protect_list DISKS: every node to mark read-only: each disk, its boot0/boot1/rpmb nodes and
# its partitions, except the PROTECT_EXCEPT names.
protect_list() {
	for _pl_d in $1; do
		printf '%s\n' "$_pl_d"
		for _pl_x in boot0 boot1 rpmb; do
			if [ -e "$SYSCB/$_pl_d$_pl_x" ]; then
				printf '%s\n' "$_pl_d$_pl_x"
			fi
		done
		for _pl_p in $(partitions_of "$_pl_d"); do
			if in_list "$(part_name "$_pl_p")" "$PROTECT_EXCEPT"; then
				continue
			fi
			printf '%s\n' "$_pl_p"
		done
	done
}

# protect DISKS ROFILE: blockdev --setro on every protect_list node, verify sysfs ro = 1.
# Sets RO_COUNT and RO_FAILED; writes one line per node to ROFILE.
RO_COUNT=0
RO_FAILED=""
protect() {
	RO_COUNT=0
	RO_FAILED=""
	: >"$2"
	for _pr in $(protect_list "$1"); do
		blockdev --setro "$DEVDIR/$_pr" 2>/dev/null
		_pr_rc=$?
		_pr_ro=$(cat "$SYSCB/$_pr/ro" 2>/dev/null)
		if [ "$_pr_ro" = 1 ]; then
			RO_COUNT=$((RO_COUNT + 1))
			_pr_res=ok
		else
			RO_FAILED="$RO_FAILED${RO_FAILED:+,}$_pr"
			_pr_res=FAILED
		fi
		printf '%s partname=%s setro_rc=%s ro=%s %s\n' "$_pr" "$(part_name "$_pr")" "$_pr_rc" \
			"${_pr_ro:-?}" "$_pr_res" >>"$2"
	done
	for _pr in $1; do
		for _pr_p in $(partitions_of "$_pr"); do
			if in_list "$(part_name "$_pr_p")" "$PROTECT_EXCEPT"; then
				printf '%s partname=%s ro=%s left-as-stock\n' "$_pr_p" "$(part_name "$_pr_p")" \
					"$(cat "$SYSCB/$_pr_p/ro" 2>/dev/null)" >>"$2"
			fi
		done
	done
	[ -z "$RO_FAILED" ]
}

# setro_one NAME: mark one node read-only and verify.
setro_one() {
	blockdev --setro "$DEVDIR/$1" 2>/dev/null
	[ "$(cat "$SYSCB/$1/ro" 2>/dev/null)" = 1 ]
}

# blockdevs_report FILE: name, PARTNAME, size (512-byte sectors), ro for every block device.
blockdevs_report() {
	: >"$1"
	for _br in "$SYSCB"/*; do
		[ -e "$_br" ] || continue
		_br=${_br##*/}
		printf '%s partname=%s size=%s ro=%s removable=%s\n' "$_br" "$(part_name "$_br")" \
			"$(cat "$SYSCB/$_br/size" 2>/dev/null)" "$(cat "$SYSCB/$_br/ro" 2>/dev/null)" \
			"$(cat "$SYSCB/$(disk_of "$_br")/removable" 2>/dev/null)" >>"$1"
	done
}

# ---- filesystem magic -----------------------------------------------------------------------

# hex_at FILE OFFSET COUNT: COUNT bytes at OFFSET as lowercase hex without spaces (read only).
hex_at() {
	dd if="$1" bs=1 skip="$2" count="$3" 2>/dev/null | od -An -tx1 -v | tr -d ' \n'
}

# fs_magic DEV: f2fs | ext4 | erofs | exfat | vfat | unknown.
fs_magic() {
	if [ "$(hex_at "$1" 1024 4)" = 1020f5f2 ]; then
		echo f2fs
	elif [ "$(hex_at "$1" 1024 4)" = e2e1f5e0 ]; then
		echo erofs
	elif [ "$(hex_at "$1" 1080 2)" = 53ef ]; then
		echo ext4
	elif [ "$(hex_at "$1" 3 8)" = 4558464154202020 ]; then
		echo exfat
	elif [ "$(hex_at "$1" 510 2)" = 55aa ] &&
		{ [ "$(hex_at "$1" 54 3)" = 464154 ] || [ "$(hex_at "$1" 82 3)" = 464154 ]; }; then
		echo vfat
	else
		echo unknown
	fi
}

# ---- microSD --------------------------------------------------------------------------------

# sd_disks INTERNAL: disks that look like a microSD card (device/type SD or removable 1) and are
# not internal. With altura.boottest=1, altura.sdcard=<dev> names the disk instead.
sd_disks() {
	_sd_force=$(testarg altura.sdcard) || _sd_force=""
	_sd_force=${_sd_force#/dev/}
	if [ -n "$_sd_force" ]; then
		in_list "$_sd_force" "$1" || printf '%s\n' "$_sd_force"
		return 0
	fi
	for _sd in $(list_disks); do
		in_list "$_sd" "$1" && continue
		if [ "$(cat "$SYSCB/$_sd/device/type" 2>/dev/null)" = SD ] ||
			[ "$(cat "$SYSCB/$_sd/removable" 2>/dev/null)" = 1 ]; then
			printf '%s\n' "$_sd"
		fi
	done
}

# sd_candidates INTERNAL: partitions of the SD disks (the disk itself if it has none).
sd_candidates() {
	for _sc_d in $(sd_disks "$1"); do
		_sc_p=$(partitions_of "$_sc_d")
		if [ -n "$_sc_p" ]; then
			printf '%s\n' "$_sc_p"
		else
			printf '%s\n' "$_sc_d"
		fi
	done
}
