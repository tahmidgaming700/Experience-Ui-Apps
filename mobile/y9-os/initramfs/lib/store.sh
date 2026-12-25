# shellcheck shell=sh disable=SC2034
# Altura OS Mobile (Y9) initramfs: store selection (microSD first, then userdata), the read-only
# userdata probe (design D10 L3), state and boot counter, mode choice and capped logs.
#
# Needs common.sh and blockdev.sh. Writes only below an EXISTING <store>/altura/ folder.

: "${ALTURA_MNT:=/altura/mnt}"
LOG_MAX_DIRS=10
LOG_MAX_KB=65536
LOG_MIN_FREE_KB=2097152

STORE_MNT=""
STORE_KIND=""
STORE_DEV=""
STORE_FSTYPE=""
USERDATA_STATE=not-probed
USERDATA_DISK_RW=""
RESCUE_REASON=""
PREV_ALTURA=0

# fs_opts FSTYPE ro|rw: mount options for a probe (ro) or a store (rw) mount.
fs_opts() {
	case $1:$2 in
	f2fs:ro) echo ro,noatime ;;
	ext4:ro) echo ro,noload ;;
	*:ro) echo ro ;;
	*:rw) echo rw,noatime,nosuid,nodev ;;
	esac
}

# ---- microSD store --------------------------------------------------------------------------

# try_sd INTERNAL_DISKS: select an SD card store if one has an altura/ folder.
try_sd() {
	_ts_mnt="$ALTURA_MNT/sd"
	for _ts_p in $(sd_candidates "$1"); do
		_ts_dev="$DEVDIR/$_ts_p"
		_ts_fs=$(fs_magic "$_ts_dev")
		case $_ts_fs in
		exfat | ext4 | vfat) ;;
		*)
			log "sd $_ts_p: no exfat/ext4/vfat magic ($_ts_fs), skipped"
			continue
			;;
		esac
		mkdir -p "$_ts_mnt"
		if ! mount -t "$_ts_fs" -o "$(fs_opts "$_ts_fs" ro)" "$_ts_dev" "$_ts_mnt" 2>/dev/null; then
			log "sd $_ts_p: read-only mount as $_ts_fs failed"
			continue
		fi
		if [ ! -d "$_ts_mnt/altura" ]; then
			log "sd $_ts_p: no altura/ folder, not used"
			umount "$_ts_mnt"
			continue
		fi
		umount "$_ts_mnt"
		if ! mount -t "$_ts_fs" -o "$(fs_opts "$_ts_fs" rw)" "$_ts_dev" "$_ts_mnt" 2>/dev/null; then
			log "sd $_ts_p: read-write mount as $_ts_fs failed"
			continue
		fi
		STORE_MNT=$_ts_mnt
		STORE_DEV=$_ts_dev
		STORE_FSTYPE=$_ts_fs
		if [ -f "$_ts_mnt/altura/rootfs.img" ] && [ "$_ts_fs" != vfat ]; then
			STORE_KIND=sdcard
		else
			STORE_KIND=sdcard-logs
		fi
		return 0
	done
	return 1
}

# ---- previous boot (pstore) ------------------------------------------------------------------

# pstore_scan DIR: list the pstore files (PSTORE_FILES) and set PREV_ALTURA=1 only when the
# previous boot was Altura running on the userdata store (F27). "ALTURA-INIT start" is printed on
# every Altura boot (charger, rescue, kernel test, SD store); those never mount userdata, so an
# unclean f2fs after them is Android's and must stay read-only. The marker is looked for in the
# console log and in the pmsg buffer (written by pmsg_mark, kept whatever the loglevel is).
pstore_scan() {
	for _ps_f in "$1"/*; do
		[ -f "$_ps_f" ] || continue
		PSTORE_FILES="$PSTORE_FILES $_ps_f"
		case ${_ps_f##*/} in
		console-ramoops* | pmsg-ramoops*)
			if grep -q "ALTURA-INIT userdata_probe rw" "$_ps_f" 2>/dev/null; then
				PREV_ALTURA=1
			fi
			;;
		esac
	done
}

# ---- userdata probe -------------------------------------------------------------------------

# probe_classify MOUNT_RC MOUNT_ERROR HAS_ALTURA PREV_ALTURA FSTYPE: decision table of 5.2 step 9.
#   rw | probe-no-altura | rollforward | unclean | error
probe_classify() {
	if [ "$1" = 0 ]; then
		if [ "$3" = 1 ]; then
			echo rw
		else
			echo probe-no-altura
		fi
		return 0
	fi
	case $5:$2 in
	f2fs:*"Read-only file system"*)
		if [ "$4" = 1 ]; then
			echo rollforward
		else
			echo unclean
		fi
		;;
	*) echo error ;;
	esac
}

# probe_userdata PART: read-only probe; switches the device to rw only when altura/ exists.
probe_userdata() {
	_pu_dev="$DEVDIR/$1"
	_pu_mnt="$ALTURA_MNT/userdata"
	_pu_fs=$(fs_magic "$_pu_dev")
	case $_pu_fs in
	f2fs | ext4) ;;
	*)
		log "userdata $1: unknown filesystem magic ($_pu_fs), never mounted"
		USERDATA_STATE=not-probed
		RESCUE_REASON=userdata-unknown-fs
		return 1
		;;
	esac
	if [ "$(cat "$SYSCB/$1/ro" 2>/dev/null)" != 1 ] && ! setro_one "$1"; then
		log "userdata $1: cannot mark the device read-only, not probed"
		USERDATA_STATE=not-probed
		RESCUE_REASON=userdata-not-ro
		return 1
	fi
	mkdir -p "$_pu_mnt"
	_pu_err=$(mount -t "$_pu_fs" -o "$(fs_opts "$_pu_fs" ro)" "$_pu_dev" "$_pu_mnt" 2>&1)
	_pu_rc=$?
	_pu_has=0
	if [ "$_pu_rc" = 0 ] && [ -d "$_pu_mnt/altura" ]; then
		_pu_has=1
	fi
	_pu_class=$(probe_classify "$_pu_rc" "$_pu_err" "$_pu_has" "$PREV_ALTURA" "$_pu_fs")
	log "userdata probe: fs=$_pu_fs rc=$_pu_rc altura=$_pu_has prev_altura=$PREV_ALTURA -> $_pu_class ${_pu_err:+($_pu_err)}"
	if [ "$_pu_rc" = 0 ]; then
		umount "$_pu_mnt" || log "userdata probe: umount failed"
	fi
	case $_pu_class in
	probe-no-altura)
		USERDATA_STATE=probe-no-altura
		RESCUE_REASON=not-installed
		return 1
		;;
	unclean)
		USERDATA_STATE=unclean
		RESCUE_REASON=userdata-unclean
		return 1
		;;
	error)
		USERDATA_STATE=not-probed
		RESCUE_REASON=userdata-mount-failed
		return 1
		;;
	esac
	# rw or rollforward: the only place where a device is switched back to read-write.
	blockdev --setrw "$_pu_dev"
	if [ "$(cat "$SYSCB/$1/ro" 2>/dev/null)" != 0 ]; then
		# Kernels >= 5.x make every partition read-only while the whole disk is (4.9 does not):
		# then the whole-disk node of userdata's disk goes back to rw too. Every other partition
		# keeps its own read-only flag (checked by the QEMU scenarios).
		_pu_disk=$(disk_of "$1")
		log "userdata: still read-only after setrw (whole-disk flag inherited); setting $_pu_disk rw, its partitions stay read-only"
		blockdev --setrw "$DEVDIR/$_pu_disk"
		USERDATA_DISK_RW=$_pu_disk
	fi
	if ! mount -t "$_pu_fs" -o "$(fs_opts "$_pu_fs" rw)" "$_pu_dev" "$_pu_mnt" 2>/dev/null ||
		! mount_is_rw "$_pu_mnt"; then
		is_mounted "$_pu_mnt" && umount "$_pu_mnt"
		log "userdata: read-write mount failed"
		setro_one "$1" || log "userdata: could not mark read-only again"
		if [ -n "$USERDATA_DISK_RW" ]; then
			setro_one "$USERDATA_DISK_RW" || log "userdata: could not mark $USERDATA_DISK_RW read-only again"
		fi
		USERDATA_STATE=not-probed
		RESCUE_REASON=userdata-mount-failed
		return 1
	fi
	if [ ! -d "$_pu_mnt/altura" ]; then
		log "userdata: altura/ missing after the read-write mount"
		umount "$_pu_mnt"
		setro_one "$1" || log "userdata: could not mark read-only again"
		if [ -n "$USERDATA_DISK_RW" ]; then
			setro_one "$USERDATA_DISK_RW" || log "userdata: could not mark $USERDATA_DISK_RW read-only again"
		fi
		USERDATA_STATE=probe-no-altura
		RESCUE_REASON=not-installed
		return 1
	fi
	if [ "$_pu_class" = rollforward ]; then
		USERDATA_STATE=rw-after-rollforward
	else
		USERDATA_STATE=rw
	fi
	STORE_MNT=$_pu_mnt
	STORE_DEV=$_pu_dev
	STORE_FSTYPE=$_pu_fs
	STORE_KIND=userdata
	return 0
}

# select_store INTERNAL_DISKS USERDATA_PART: order SD, then userdata (altura.store=sdcard or
# altura.store=userdata selects only that one).
select_store() {
	_ss_order="sdcard userdata"
	case $(cmdarg altura.store) in
	sdcard) _ss_order=sdcard ;;
	userdata) _ss_order=userdata ;;
	esac
	for _ss in $_ss_order; do
		case $_ss in
		sdcard)
			if try_sd "$1"; then
				RESCUE_REASON=""
				return 0
			fi
			;;
		userdata)
			if [ -z "$2" ]; then
				RESCUE_REASON=no-userdata
				continue
			fi
			if probe_userdata "$2"; then
				return 0
			fi
			return 1
			;;
		esac
	done
	[ -n "$RESCUE_REASON" ] || RESCUE_REASON=no-store
	return 1
}

# ---- state, boot counter, mode --------------------------------------------------------------

BOOT_SEQ=0
BOOT_COUNT=0
BOOT_MODE=normal
MODE_REASON=default

# store_state DIR: boot-seq += 1, boot-count += 1 inside the existing DIR (= <store>/altura).
# Creates only state/ and logs/ (config/ is the installer's; it is read when present).
store_state() {
	[ -d "$1" ] || return 1
	mkdir -p "$1/state" "$1/logs"
	BOOT_SEQ=$(($(read_int "$1/state/boot-seq") + 1))
	BOOT_COUNT=$(($(read_int "$1/state/boot-count") + 1))
	echo "$BOOT_SEQ" >"$1/state/boot-seq"
	echo "$BOOT_COUNT" >"$1/state/boot-count"
	sync
}

# decide_mode DIR: config/mode > altura.mode > boot-count (>= 2 safe, >= 4 rescue).
decide_mode() {
	_dm=""
	if [ -n "$1" ] && [ -f "$1/config/mode" ]; then
		_dm=$(head -n 1 "$1/config/mode" | tr -cd 'abcdefghijklmnopqrstuvwxyz')
	fi
	case $_dm in
	normal | safe | rescue)
		BOOT_MODE=$_dm
		MODE_REASON=config
		return 0
		;;
	esac
	_dm=$(cmdarg altura.mode)
	case $_dm in
	normal | safe | rescue)
		BOOT_MODE=$_dm
		MODE_REASON=cmdline
		return 0
		;;
	esac
	if [ "$BOOT_COUNT" -ge 4 ]; then
		BOOT_MODE=rescue
		MODE_REASON=bootcount
	elif [ "$BOOT_COUNT" -ge 2 ]; then
		BOOT_MODE=safe
		MODE_REASON=bootcount
	else
		BOOT_MODE=normal
		MODE_REASON=default
	fi
}

# ---- logs -----------------------------------------------------------------------------------

LOGS=ram
LOGDIR=""

# free_kb DIR: available KiB on the filesystem of DIR (df -Pk), 0 if unknown.
free_kb() {
	_fk=$(df -Pk "$1" 2>/dev/null | tail -n 1)
	set -f
	# shellcheck disable=SC2086
	set -- $_fk
	set +f
	case ${4:-x} in
	*[!0-9]*) echo 0 ;;
	*) echo "$4" ;;
	esac
}

# log_dirs LOGSDIR: boot-N dirs, oldest (lowest N) first.
log_dirs() {
	for _ld_d in "$1"/boot-*; do
		[ -d "$_ld_d" ] || continue
		_ld_d=${_ld_d##*/}
		case ${_ld_d#boot-} in
		'' | *[!0-9]*) continue ;;
		esac
		printf '%s %s\n' "${_ld_d#boot-}" "$_ld_d"
	done | sort -n | cut -d ' ' -f 2
}

# prune_logs LOGSDIR KEEP MAXDIRS MAXKB: delete the oldest boot-N dirs (never KEEP) until at most
# MAXDIRS dirs and MAXKB KiB remain.
prune_logs() {
	while :; do
		_pl_n=$(log_dirs "$1" | wc -l)
		_pl_kb=$(du -sk "$1" 2>/dev/null | cut -f 1)
		_pl_kb=$((${_pl_kb:-0} + 0))
		if [ "$_pl_n" -le "$3" ] && [ "$_pl_kb" -le "$4" ]; then
			return 0
		fi
		_pl_old=""
		for _pl_d in $(log_dirs "$1"); do
			if [ "$_pl_d" != "$2" ]; then
				_pl_old=$_pl_d
				break
			fi
		done
		if [ -z "$_pl_old" ]; then
			return 0
		fi
		log "logs: pruning $_pl_old (dirs=$_pl_n kib=$_pl_kb)"
		rm -rf "${1:?}/$_pl_old"
	done
}

# setup_logs DIR: per-boot log dir below DIR/logs, or off when free space < 2 GiB.
setup_logs() {
	LOGDIR=""
	_sl_min=$LOG_MIN_FREE_KB
	# QEMU tests only (small synthetic disks): altura.test_logs_min_free_kib with altura.boottest=1
	if _sl_t=$(testarg altura.test_logs_min_free_kib) && [ -n "$_sl_t" ]; then
		case $_sl_t in
		*[!0-9]*) ;;
		*) _sl_min=$_sl_t ;;
		esac
	fi
	_sl_free=$(free_kb "$1")
	if [ "$_sl_free" -lt "$_sl_min" ]; then
		LOGS=off-lowspace
		log "logs: store has ${_sl_free} KiB free (< $_sl_min), logs stay in RAM"
		return 1
	fi
	_sl_name="boot-$(pad4 "$BOOT_SEQ")"
	LOGDIR="$1/logs/$_sl_name"
	mkdir -p "$LOGDIR"
	prune_logs "$1/logs" "$_sl_name" "$LOG_MAX_DIRS" "$LOG_MAX_KB"
	LOGS=on
	return 0
}
