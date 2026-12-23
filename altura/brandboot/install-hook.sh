#!/bin/sh
# Altura OS brandboot: finish the installation inside the target system (run in the chroot,
# after "make install" put the files there and the deps.txt packages are installed).
#
#   sh install-hook.sh [--no-initramfs]
#
# - makes altura-glass the default Plymouth theme (/etc/plymouth/plymouthd.conf)
# - enables altura-brandglass.service and altura-splash-label.service
# - rebuilds the initramfs of every installed kernel (skip with --no-initramfs when the
#   pipeline runs update-initramfs itself later, e.g. after installing live-boot)
#
# The kernel command line must contain "quiet splash" for the splash to show; that is the
# boot loader configuration's job (the ISO's GRUB entries set it).
set -eu

REBUILD=1
for a in "$@"; do
	case "$a" in
		--no-initramfs) REBUILD=0 ;;
		-h|--help) sed -n '2,13p' "$0"; exit 0 ;;
		*) echo "install-hook.sh: unknown option $a" >&2; exit 2 ;;
	esac
done

THEME_DIR=/usr/share/plymouth/themes/altura-glass
if [ ! -f "${THEME_DIR}/altura-glass.plymouth" ]; then
	echo "install-hook.sh: ${THEME_DIR} is missing; run 'make install' first" >&2
	exit 1
fi
if ! command -v plymouth-set-default-theme >/dev/null 2>&1; then
	echo "install-hook.sh: plymouth is not installed (see deps.txt)" >&2
	exit 1
fi

plymouth-set-default-theme altura-glass
echo "install-hook.sh: default Plymouth theme: $(plymouth-set-default-theme)"

if command -v systemctl >/dev/null 2>&1; then
	systemctl enable altura-brandglass.service altura-splash-label.service
fi

if [ "${REBUILD}" = 1 ]; then
	if ls /boot/vmlinuz-* >/dev/null 2>&1; then
		update-initramfs -u -k all
	else
		echo "install-hook.sh: no kernel in /boot yet; run update-initramfs after installing one"
	fi
fi
