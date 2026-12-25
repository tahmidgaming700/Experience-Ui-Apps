# shellcheck shell=sh disable=SC2034
# Altura OS Mobile (Y9) initramfs: charger-mode idle loop (5.2 step 4). No block device is
# touched and nothing is mounted. Power off when no USB/Mains supply is online on two checks in
# a row; restart (normal boot) when the power key is pressed. Needs common.sh.

# supply_online: true if any USB or Mains power supply reports online = 1.
supply_online() {
	for _so in "$ALTURA_PREFIX"/sys/class/power_supply/*; do
		[ -e "$_so/online" ] || continue
		_so_type=$(cat "$_so/type" 2>/dev/null)
		case $_so_type in
		USB* | Mains) ;;
		*) continue ;;
		esac
		if [ "$(cat "$_so/online" 2>/dev/null)" = 1 ]; then
			return 0
		fi
	done
	return 1
}

# is_power_press HEX: true if a 24-byte struct input_event (64-bit) in HEX is
# EV_KEY (1) KEY_POWER (116) value 1.
is_power_press() {
	# bytes 16-17 type, 18-19 code, 20-23 value, little endian
	_ip=$(printf '%s' "$1" | cut -c 33-48)
	[ "$_ip" = 0100740001000000 ]
}

# watch_power_key DEV: background reader; restarts on a power key press.
watch_power_key() {
	while :; do
		_wk=$(dd if="$1" bs=24 count=1 2>/dev/null | od -An -tx1 -v | tr -d ' \n')
		if [ -z "$_wk" ]; then
			sleep 1
			continue
		fi
		if is_power_press "$_wk"; then
			mark charger restart
			sync
			altura-reboot restart
			sleep 5
		fi
	done
}

# charger_mode: never returns.
charger_mode() {
	mark charger idle
	for _cm in "$ALTURA_PREFIX"/dev/input/event*; do
		[ -e "$_cm" ] || continue
		watch_power_key "$_cm" &
	done
	_cm_off=0
	while :; do
		sleep 5
		if supply_online; then
			_cm_off=0
			continue
		fi
		_cm_off=$((_cm_off + 1))
		if [ "$_cm_off" -ge 2 ]; then
			log "charger: mounts at poweroff: $(cut -d ' ' -f 1-3 "$ALTURA_PREFIX/proc/mounts" | tr '\n' ';')"
			mark charger poweroff
			sync
			altura-reboot poweroff
			sleep 5
		fi
	done
}
