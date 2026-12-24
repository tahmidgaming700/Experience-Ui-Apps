#!/bin/sh
# Final cleanup: caches, logs, machine identity (generated on first boot).
set -eu
# Debian kernel metapackages must never be pulled in (the Altura OS kernel is the only kernel)
cat > /etc/apt/preferences.d/altura-kernel <<'PIN'
# Altura OS ships its own kernel (linux-image-*-altura). Debian's kernel metapackages are blocked
# so that no dependency pulls them in by accident. Remove this file to allow them.
Package: linux-image-amd64 linux-image-cloud-amd64 linux-image-rt-amd64 linux-headers-amd64
Pin: release *
Pin-Priority: -1
PIN
apt-get clean
rm -rf /var/lib/apt/lists/* /var/cache/apt/*.bin
# mmdebstrap's build-time settings. The apt file holds Acquire::Check-Valid-Until "false" (needed
# only to read snapshot.debian.org during the build); left in place it would make the finished
# system accept outdated Release files, i.e. withheld security updates. Without it apt uses
# Debian's defaults again (Recommends are installed with new packages).
rm -f /etc/dpkg/dpkg.cfg.d/99mmdebstrap /etc/apt/apt.conf.d/99mmdebstrap
if grep -rqs 'Check-Valid-Until' /etc/apt/apt.conf /etc/apt/apt.conf.d; then
	echo "90-cleanup: an apt setting still disables Check-Valid-Until" >&2
	exit 1
fi
rm -rf /var/log/journal/* /var/tmp/* /root/.cache
find /var/log -type f -exec truncate -s 0 {} +
# no saved radio (rfkill) state: Wi-Fi and Bluetooth start unblocked on the first boot
rm -rf /var/lib/systemd/rfkill
rm -f /var/lib/dbus/machine-id
: > /etc/machine-id
rm -f /etc/ssh/ssh_host_*
rm -f /var/cache/ldconfig/aux-cache
