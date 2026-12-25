# shellcheck shell=sh disable=SC2034
# Altura OS Mobile (Y9) initramfs: rescue mode (5.2.1). USB network + unauthenticated telnet
# (USB only, rescue only), then after the timeout: sync, unmount the store and restart into the
# bootloader (fastboot mode). Never restarts into recovery. Needs common.sh.

RESCUE_TIMEOUT_DEFAULT=900

# rescue_timeout CONFIGDIR: seconds, from config/rescue-timeout or altura.rescue_timeout,
# 60..86400 (with altura.boottest=1 the minimum is 10, for the QEMU tests).
rescue_timeout() {
	_rt=""
	if [ -n "$1" ] && [ -f "$1/rescue-timeout" ]; then
		_rt=$(head -n 1 "$1/rescue-timeout" | tr -cd '0123456789' | cut -c 1-6)
	fi
	if [ -z "$_rt" ]; then
		_rt=$(cmdarg altura.rescue_timeout | tr -cd '0123456789' | cut -c 1-6)
	fi
	_rt=${_rt#"${_rt%%[!0]*}"}
	_rt=${_rt:-$RESCUE_TIMEOUT_DEFAULT}
	_rt_min=60
	if boottest; then
		_rt_min=10
	fi
	if [ "$_rt" -lt "$_rt_min" ]; then
		_rt=$_rt_min
	elif [ "$_rt" -gt 86400 ]; then
		_rt=86400
	fi
	echo "$_rt"
}

# usb_function CONFIGDIR: ncm | rndis | off (config/usb > altura.usb > ncm).
usb_function() {
	_uf=""
	if [ -n "$1" ] && [ -f "$1/usb" ]; then
		_uf=$(head -n 1 "$1/usb" | tr -cd 'abcdefghijklmnopqrstuvwxyz')
	fi
	case $_uf in
	ncm | rndis | off) ;;
	*) _uf=$(cmdarg altura.usb) ;;
	esac
	case $_uf in
	ncm | rndis | off) echo "$_uf" ;;
	*) echo ncm ;;
	esac
}

# has_children PID: true if any process has PID as its parent (an active telnet session).
has_children() {
	_hc_parent=$1
	for _hc in "$ALTURA_PREFIX"/proc/[0-9]*/stat; do
		_hc_s=$(cat "$_hc" 2>/dev/null) || continue
		# fields after "(comm) ": state ppid ...
		_hc_s=${_hc_s##*) }
		set -f
		# shellcheck disable=SC2086
		set -- $_hc_s
		set +f
		if [ "${2:-}" = "$_hc_parent" ]; then
			return 0
		fi
	done
	return 1
}

# write_motd FILE REASON
write_motd() {
	{
		echo "Altura OS Mobile $ALTURA_VERSION - rescue mode"
		echo "reason: $2"
		echo "store: ${STORE_KIND:-none} ${STORE_DEV:-} (mounted at ${STORE_MNT:-nowhere})"
		echo "logs: ${LOGDIR:-RAM only: /altura/run/init.log and the kernel log}"
		if [ "$MISC_BCB" = wipe-pending ]; then
			echo "WARNING: the misc partition holds a pending recovery command with a data wipe."
			echo "Do NOT boot into recovery. Read docs/y9-os/INSTALL.md: in Altura (normal boot) run"
			echo "  sudo /usr/libexec/altura-y9/clear-bcb --yes"
		fi
		if [ "$STORE_KIND" = userdata ]; then
			echo "userdata is mounted read-write because the Altura store is on it."
		else
			echo "userdata is read-only (the block device is marked read-only)."
		fi
		echo "This shell has no password and is reachable only over the USB network."
		echo "The phone restarts into the bootloader screen when the rescue timeout ends."
	} >"$1"
}

# rescue_mode REASON: never returns.
rescue_mode() {
	mark rescue "$1"
	_rm_cfg=""
	if [ -n "$STORE_MNT" ] && [ -d "$STORE_MNT/altura/config" ]; then
		_rm_cfg="$STORE_MNT/altura/config"
	fi
	_rm_timeout=$(rescue_timeout "$_rm_cfg")
	_rm_usb=$(usb_function "$_rm_cfg")
	write_motd "$ALTURA_RUN/motd" "$1"
	_rm_res=$(/altura/bin/sh /altura/lib/usbnet.sh up "$_rm_usb" 2>>"$ALTURA_LOG" | tail -n 1)
	case $_rm_res in
	usb=none* | usb=off* | "")
		mark rescue "${_rm_res:-usb=none}"
		HC_PID=""
		;;
	*)
		mark rescue "$_rm_res"
		{
			echo "start 172.16.42.2"
			echo "end 172.16.42.2"
			echo "interface usb0"
			echo "max_leases 1"
			echo "lease_file $ALTURA_RUN/udhcpd.leases"
			echo "option subnet 255.255.255.0"
		} >"$ALTURA_RUN/udhcpd.conf"
		: >"$ALTURA_RUN/udhcpd.leases"
		udhcpd -f "$ALTURA_RUN/udhcpd.conf" </dev/null >/dev/null 2>&1 &
		telnetd -F -b 172.16.42.1:23 -l /altura/bin/sh -f "$ALTURA_RUN/motd" </dev/null >/dev/null 2>&1 &
		HC_PID=$!
		;;
	esac
	log "rescue: timeout ${_rm_timeout}s"
	if [ -n "$LOGDIR" ]; then
		cp "$ALTURA_RUN/motd" "$LOGDIR/rescue-motd.txt" 2>/dev/null
		cp "$ALTURA_LOG" "$LOGDIR/initramfs.log" 2>/dev/null
		sync
	fi
	_rm_t=0
	while [ "$_rm_t" -lt "$_rm_timeout" ]; do
		sleep 5
		if [ -n "$HC_PID" ] && has_children "$HC_PID"; then
			_rm_t=0
			continue
		fi
		_rm_t=$((_rm_t + 5))
	done
	mark rescue_timeout bootloader
	if [ -n "$LOGDIR" ]; then
		cp "$ALTURA_LOG" "$LOGDIR/initramfs.log" 2>/dev/null
	fi
	sync
	if [ -n "$STORE_MNT" ]; then
		umount "$STORE_MNT" || log "rescue: unmounting the store failed"
	fi
	sync
	altura-reboot restart bootloader
	mark panic "altura-reboot failed"
	while :; do
		sleep 60
	done
}
