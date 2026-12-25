#!/bin/sh
# Altura OS Mobile (Y9) image cleanup: no host keys, empty machine-id, no apt lists, only the
# snapshot source (the build's own sources.list and any local placeholder repo are removed).
set -eu
rm -f /etc/ssh/ssh_host_*
# regenerate host keys at first boot (ssh.service needs them)
mkdir -p /etc/systemd/system/ssh.service.d
cat > /etc/systemd/system/ssh.service.d/10-altura-y9-hostkeys.conf <<'UNIT'
[Service]
ExecStartPre=
ExecStartPre=/bin/sh -c 'test -e /etc/ssh/ssh_host_ed25519_key || ssh-keygen -A'
ExecStartPre=/usr/sbin/sshd -t
UNIT
: > /etc/machine-id
rm -f /var/lib/dbus/machine-id
rm -f /etc/apt/sources.list
rm -f /etc/apt/sources.list.d/altura-y9-local.list
rm -rf /var/lib/apt/lists/* /var/cache/apt/*.bin
rm -rf /tmp/* /var/tmp/*
find /var/log -type f -exec truncate -s 0 {} +
rm -f /var/cache/debconf/*-old /var/lib/dpkg/*-old
