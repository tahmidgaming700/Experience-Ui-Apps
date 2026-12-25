# shellcheck shell=sh disable=SC2034
# Altura OS Mobile (Y9) initramfs: mounts for the Android (Halium 9) container (5.2 step 14).
# vendor, odm and preavs are mounted read-only only (erofs: ro; ext4: ro,noload), by magic.
# Missing pieces are logged, never fatal. Needs common.sh and blockdev.sh.

ANDROID_STATE=missing
VENDOR_DEV=""
VENDOR_FSTYPE=none
ODM_DEV=""

# mount_android_part PART TARGET: read-only mount of an Android partition by magic.
# Prints the filesystem type on success.
mount_android_part() {
	_ma_dev="$DEVDIR/$1"
	_ma_fs=$(fs_magic "$_ma_dev")
	case $_ma_fs in
	erofs) _ma_opts=ro ;;
	ext4) _ma_opts=ro,noload ;;
	*)
		log "android: $1 has no erofs/ext4 magic ($_ma_fs), not mounted"
		return 1
		;;
	esac
	if [ ! -d "$2" ]; then
		log "android: mount point $2 missing, $1 not mounted"
		return 1
	fi
	if ! mount -t "$_ma_fs" -o "$_ma_opts" "$_ma_dev" "$2"; then
		log "android: mounting $1 ($_ma_fs, $_ma_opts) failed"
		return 1
	fi
	echo "$_ma_fs"
}

# android_mounts NEWROOT VENDOR_PART ODM_PART PREAVS_PART
android_mounts() {
	_am_nr=$1
	_am_img="$_am_nr/var/lib/lxc/android/android-rootfs.img"
	_am_rootfs="$_am_nr/var/lib/lxc/android/rootfs"
	ANDROID_STATE=missing
	if [ ! -f "$_am_img" ]; then
		log "android: $_am_img missing"
		return 1
	fi
	mkdir -p "$_am_rootfs" "$_am_nr/android"
	_am_loop=$(losetup -f) || _am_loop=""
	if [ -z "$_am_loop" ] || ! losetup -r "$_am_loop" "$_am_img"; then
		log "android: no loop device for android-rootfs.img"
		return 1
	fi
	if ! mount -t ext4 -o ro,noload "$_am_loop" "$_am_rootfs"; then
		log "android: mounting android-rootfs.img failed"
		losetup -d "$_am_loop"
		return 1
	fi
	mount --bind "$_am_rootfs" "$_am_nr/android" || log "android: bind to /android failed"
	if [ -d "$_am_rootfs/system" ] && [ -d "$_am_nr/android/system" ]; then
		mount --bind "$_am_rootfs/system" "$_am_nr/android/system" ||
			log "android: bind of system failed"
	fi
	ANDROID_STATE=mounted
	if [ -n "$2" ]; then
		if VENDOR_FSTYPE=$(mount_android_part "$2" "$_am_nr/android/vendor"); then
			VENDOR_DEV="/dev/$2"
		else
			VENDOR_FSTYPE=none
			ANDROID_STATE=missing
		fi
	else
		log "android: no vendor partition"
		ANDROID_STATE=missing
	fi
	if [ -n "$3" ]; then
		if mount_android_part "$3" "$_am_nr/android/odm" >/dev/null; then
			ODM_DEV="/dev/$3"
		fi
	fi
	if [ -n "$4" ] && [ -n "$VENDOR_DEV" ] && [ -d "$_am_nr/android/vendor/preavs" ]; then
		mount_android_part "$4" "$_am_nr/android/vendor/preavs" >/dev/null ||
			log "android: preavs not mounted"
	fi
	for _am_x in data cache; do
		mkdir -p "$_am_nr/var/lib/altura/android-$_am_x"
		if [ -d "$_am_nr/android/$_am_x" ]; then
			mount --bind "$_am_nr/var/lib/altura/android-$_am_x" "$_am_nr/android/$_am_x" ||
				log "android: bind of $_am_x failed"
		else
			log "android: /android/$_am_x missing in the image"
		fi
	done
	[ "$ANDROID_STATE" = mounted ]
}
