#!/bin/sh
# Altura OS Mobile (Y9): USB network gadget (configfs NCM, or RNDIS), address 172.16.42.1/24.
#
#   usbnet.sh up [ncm|rndis|off]     set up the gadget and usb0; prints "usb=<function|none|off>"
#   usbnet.sh down                   unbind and remove the gadget
#
# Used by the initramfs rescue mode (/altura/lib/usbnet.sh) and installed in the root
# filesystem as /usr/libexec/altura-y9/usbnet.sh. No initramfs-only path is required: busybox
# is taken from ALTURA_BUSYBOX (default: /altura/bin/busybox if present, else busybox in PATH)
# and only used for ifconfig when the ip tool is missing.
# Exit status: 0 up, 2 usage, 3 no USB device controller, 4 gadget setup failed.

ADDR=172.16.42.1
NETMASK=255.255.255.0
CFG=/sys/kernel/config
G="$CFG/usb_gadget/g1"
PREFERRED_UDC=ff100000.dwc3

if [ -z "${ALTURA_BUSYBOX:-}" ]; then
	if [ -x /altura/bin/busybox ]; then
		ALTURA_BUSYBOX=/altura/bin/busybox
	else
		ALTURA_BUSYBOX=busybox
	fi
fi

say() {
	printf 'usbnet: %s\n' "$*" >&2
}

find_udc() {
	_i=0
	while [ "$_i" -lt 20 ]; do
		if [ -e "/sys/class/udc/$PREFERRED_UDC" ]; then
			echo "$PREFERRED_UDC"
			return 0
		fi
		sleep 0.5
		_i=$((_i + 1))
	done
	for _u in /sys/class/udc/*; do
		if [ -e "$_u" ]; then
			echo "${_u##*/}"
			return 0
		fi
	done
	return 1
}

net_up() {
	if command -v ip >/dev/null 2>&1; then
		ip addr flush dev "$1" 2>/dev/null
		ip addr add "$ADDR/24" dev "$1" && ip link set "$1" up
	else
		"$ALTURA_BUSYBOX" ifconfig "$1" "$ADDR" netmask "$NETMASK" up
	fi
}

gadget_down() {
	[ -d "$G" ] || return 0
	echo "" >"$G/UDC" 2>/dev/null
	for _l in "$G"/configs/c.1/*.usb0; do
		[ -L "$_l" ] && rm -f "$_l"
	done
	rmdir "$G"/configs/c.1/strings/0x409 2>/dev/null
	rmdir "$G"/configs/c.1 2>/dev/null
	rmdir "$G"/functions/*.usb0 2>/dev/null
	rmdir "$G"/strings/0x409 2>/dev/null
	rmdir "$G" 2>/dev/null
	return 0
}

gadget_up() {
	_want=$1
	if [ -e /sys/class/dual_role_usb/otg_default/mode ]; then
		echo device >/sys/class/dual_role_usb/otg_default/mode 2>/dev/null ||
			say "could not switch otg_default to device mode"
	fi
	if ! _udc=$(find_udc); then
		echo "usb=none"
		return 3
	fi
	if [ ! -d "$CFG/usb_gadget" ]; then
		mount -t configfs configfs "$CFG" 2>/dev/null
	fi
	if [ ! -d "$CFG/usb_gadget" ]; then
		say "configfs usb_gadget not available"
		echo "usb=none"
		return 4
	fi
	gadget_down
	mkdir -p "$G/strings/0x409" "$G/configs/c.1/strings/0x409" || return 4
	echo 0x1d6b >"$G/idVendor"
	echo 0x0104 >"$G/idProduct"
	echo altura >"$G/strings/0x409/serialnumber"
	echo "Altura OS Mobile" >"$G/strings/0x409/manufacturer"
	echo "Altura OS Mobile" >"$G/strings/0x409/product"
	echo "usb network" >"$G/configs/c.1/strings/0x409/configuration"
	_fn=""
	for _try in $_want rndis; do
		if mkdir "$G/functions/$_try.usb0" 2>/dev/null; then
			_fn=$_try
			break
		fi
		say "function $_try not available"
	done
	if [ -z "$_fn" ]; then
		gadget_down
		echo "usb=none"
		return 4
	fi
	ln -s "$G/functions/$_fn.usb0" "$G/configs/c.1/$_fn.usb0" || return 4
	if ! echo "$_udc" >"$G/UDC"; then
		say "binding $_udc failed"
		gadget_down
		echo "usb=none"
		return 4
	fi
	_if=$(cat "$G/functions/$_fn.usb0/ifname" 2>/dev/null)
	[ -n "$_if" ] || _if=usb0
	_i=0
	while [ ! -e "/sys/class/net/$_if" ] && [ "$_i" -lt 10 ]; do
		sleep 0.5
		_i=$((_i + 1))
	done
	if ! net_up "$_if"; then
		say "could not configure $_if"
	fi
	echo "usb=$_fn udc=$_udc if=$_if"
	return 0
}

case ${1:-} in
up)
	case ${2:-ncm} in
	ncm) gadget_up ncm ;;
	rndis) gadget_up rndis ;;
	off)
		echo "usb=off"
		exit 0
		;;
	*)
		say "unknown function ${2:-}"
		exit 2
		;;
	esac
	;;
down) gadget_down ;;
*)
	say "usage: usbnet.sh up [ncm|rndis|off] | usbnet.sh down"
	exit 2
	;;
esac
