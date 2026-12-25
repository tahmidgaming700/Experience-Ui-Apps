# shellcheck shell=sh disable=SC2034
# Altura OS Mobile (Y9) initramfs: logging, kernel command line, redaction, /proc/mounts helpers.
#
# Sourced by /init. Every path below /sys, /proc and /dev is prefixed with ALTURA_PREFIX (empty
# on the phone) so the unit tests can run these functions against fake trees.

ALTURA_VERSION=1.0
: "${ALTURA_PREFIX:=}"
: "${ALTURA_RUN:=/altura/run}"
: "${ALTURA_KMSG:=$ALTURA_PREFIX/dev/kmsg}"
: "${ALTURA_PMSG:=$ALTURA_PREFIX/dev/pmsg0}"
ALTURA_LOG="$ALTURA_RUN/init.log"

# log TEXT...: one line to the kernel log (level 5) and to the RAM log file.
log() {
	_log_line="altura-init: $*"
	printf '<5>%s\n' "$_log_line" 2>/dev/null >>"$ALTURA_KMSG" || :
	printf '%s\n' "$_log_line" 2>/dev/null >>"$ALTURA_LOG" || :
}

# mark KEY VALUE: machine-readable marker (contract 4.6).
mark() {
	log "ALTURA-INIT $1 $2"
}

# pmsg_mark KEY VALUE: the same marker in the pstore pmsg buffer (CONFIG_PSTORE_PMSG), which keeps
# it for the next boot whatever the console loglevel is (it shows up as pmsg-ramoops-*).
pmsg_mark() {
	[ -c "$ALTURA_PMSG" ] || return 0
	printf 'ALTURA-INIT %s %s\n' "$1" "$2" 2>/dev/null >>"$ALTURA_PMSG" || :
}

# ---- kernel command line (contract 4.5) -----------------------------------------------------

CMDLINE=""
CMDLINE_LEN=0

load_cmdline() {
	CMDLINE=$(cat "$ALTURA_PREFIX/proc/cmdline" 2>/dev/null) || CMDLINE=""
	CMDLINE_LEN=$(printf '%s' "$CMDLINE" | wc -c)
	CMDLINE_LEN=$((CMDLINE_LEN + 0))
}

# cmdarg KEY: print the value of the last KEY=VALUE word; status 1 if KEY= is absent.
cmdarg() {
	_ca_val=""
	_ca_found=1
	set -f
	for _ca_w in $CMDLINE; do
		case $_ca_w in
		"$1"=*)
			_ca_val=${_ca_w#*=}
			_ca_found=0
			;;
		esac
	done
	set +f
	printf '%s' "$_ca_val"
	return "$_ca_found"
}

# cmdflag WORD: true if WORD appears as a bare word or as WORD=1.
cmdflag() {
	_cf_found=1
	set -f
	for _cf_w in $CMDLINE; do
		case $_cf_w in
		"$1" | "$1"=1) _cf_found=0 ;;
		esac
	done
	set +f
	return "$_cf_found"
}

# boottest: true only when altura.boottest=1 (QEMU tests). Test-only inputs need it.
boottest() {
	[ "$(cmdarg altura.boottest)" = 1 ]
}

# testarg KEY: like cmdarg, but only honoured together with altura.boottest=1.
testarg() {
	if boottest; then
		cmdarg "$1"
	else
		return 1
	fi
}

# redact_key KEY: true if the value of KEY must be masked in logs.
redact_key() {
	_rk=$(printf '%s' "$1" | tr 'ABCDEFGHIJKLMNOPQRSTUVWXYZ' 'abcdefghijklmnopqrstuvwxyz')
	case $_rk in
	*serial* | *imei* | *meid* | *bt_addr* | *btaddr* | *wifi_mac* | *macaddr* | *mac_addr* | *boardid* | *psid* | *nvme*)
		return 0
		;;
	esac
	for _rk_t in $(printf '%s' "$_rk" | tr '._-' '   '); do
		case $_rk_t in
		sn | uid | mac) return 0 ;;
		esac
	done
	return 1
}

# redact_cmdline TEXT: TEXT with the values of identifying keys replaced by <redacted>.
redact_cmdline() {
	_rc_out=""
	set -f
	for _rc_w in $1; do
		case $_rc_w in
		*=*)
			if redact_key "${_rc_w%%=*}"; then
				_rc_w="${_rc_w%%=*}=<redacted>"
			fi
			;;
		esac
		_rc_out="$_rc_out${_rc_out:+ }$_rc_w"
	done
	set +f
	printf '%s\n' "$_rc_out"
}

# cmdline_overlay TEXT: TEXT plus the two cgroup-v1 arguments systemd 257 needs (D3), each only
# if it is missing.
cmdline_overlay() {
	_co=$1
	case " $_co " in
	*" systemd.unified_cgroup_hierarchy=0 "*) ;;
	*) _co="$_co systemd.unified_cgroup_hierarchy=0" ;;
	esac
	case " $_co " in
	*" SYSTEMD_CGROUP_ENABLE_LEGACY_FORCE=1 "*) ;;
	*) _co="$_co SYSTEMD_CGROUP_ENABLE_LEGACY_FORCE=1" ;;
	esac
	printf '%s\n' "${_co# }"
}

# ---- /proc/mounts ---------------------------------------------------------------------------

# is_mounted DIR: true if DIR is a mount point (parsed from /proc/mounts; no mountpoint applet).
is_mounted() {
	while read -r _im_dev _im_dir _im_rest; do
		if [ "$_im_dir" = "$1" ]; then
			return 0
		fi
	done <"$ALTURA_PREFIX/proc/mounts"
	return 1
}

# mount_is_rw DIR: true if DIR is mounted read-write (a silent read-only fallback is caught).
mount_is_rw() {
	_mr_ok=1
	while read -r _mr_dev _mr_dir _mr_fs _mr_opts _mr_rest; do
		if [ "$_mr_dir" = "$1" ]; then
			case $_mr_opts in
			rw | rw,*) _mr_ok=0 ;;
			*) _mr_ok=1 ;;
			esac
		fi
	done <"$ALTURA_PREFIX/proc/mounts"
	return "$_mr_ok"
}

# mount_source DIR: print the device mounted at DIR.
mount_source() {
	while read -r _ms_dev _ms_dir _ms_rest; do
		if [ "$_ms_dir" = "$1" ]; then
			printf '%s\n' "$_ms_dev"
			return 0
		fi
	done <"$ALTURA_PREFIX/proc/mounts"
	return 1
}

# read_int FILE: the integer in FILE, or 0.
read_int() {
	_ri=$(head -n 1 "$1" 2>/dev/null | tr -cd '0123456789' | cut -c 1-9)
	# strip leading zeros (sh arithmetic would read 0008 as octal)
	_ri=${_ri#"${_ri%%[!0]*}"}
	printf '%s\n' "$((${_ri:-0} + 0))"
}

# pad4 N: zero-padded to at least 4 digits.
pad4() {
	printf '%04d\n' "$1"
}

# ---- misc bootloader message (read only) ----------------------------------------------------

# misc_classify FILE: class of the first 2048 bytes of misc (AOSP bootloader_message):
#   none (all zero) | wipe-pending (boot-recovery + "wipe") | boot-recovery | other | unreadable
misc_classify() {
	if [ ! -s "$1" ]; then
		echo unreadable
	elif [ "$(tr -d '\000' <"$1" | wc -c)" -eq 0 ]; then
		echo none
	elif [ "$(head -c 13 "$1")" = boot-recovery ]; then
		if tr -c 'A-Za-z0-9_-' '\n' <"$1" | grep -q wipe; then
			echo wipe-pending
		else
			echo boot-recovery
		fi
	else
		echo other
	fi
}

# misc_printable FILE: printable-only copy (runs of other bytes become one dot).
misc_printable() {
	tr -c 'A-Za-z0-9 _./=:,+-' '.' <"$1" | tr -s '.'
	echo
}
