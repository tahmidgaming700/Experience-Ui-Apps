#!/bin/sh
# Altura OS identity: os-release, issue, lsb-release, hostname, locale, time zone.
# Runs inside the image chroot (sh -eu). ALTURA_VERSION is set by customize_rootfs.sh.
set -eu
V="${ALTURA_VERSION:?}"

# /usr/lib/os-release belongs to base-files; divert Debian's copy so package upgrades keep ours.
if ! dpkg-divert --list /usr/lib/os-release | grep -q altura; then
	dpkg-divert --package altura-identity --divert /usr/lib/os-release.debian --rename /usr/lib/os-release
fi
cat > /usr/lib/os-release <<OSR
PRETTY_NAME="Altura OS ${V}"
NAME="Altura OS"
VERSION_ID="${V}"
VERSION="${V}"
VERSION_CODENAME=trixie
ID=altura
ID_LIKE=debian
LOGO=altura
DEBIAN_VERSION_ID="13"
OSR
ln -sf ../usr/lib/os-release /etc/os-release

for f in /etc/issue /etc/issue.net; do
	if ! dpkg-divert --list "$f" | grep -q altura; then
		dpkg-divert --package altura-identity --divert "$f.debian" --rename "$f"
	fi
done
printf 'Altura OS %s \\n \\l\n\n' "$V" > /etc/issue
printf 'Altura OS %s\n' "$V" > /etc/issue.net
cat > /etc/lsb-release <<LSB
DISTRIB_ID=Altura
DISTRIB_RELEASE=${V}
DISTRIB_CODENAME=trixie
DISTRIB_DESCRIPTION="Altura OS ${V}"
LSB

echo altura > /etc/hostname
cat > /etc/hosts <<'HOSTS'
127.0.0.1	localhost
127.0.1.1	altura
::1		localhost ip6-localhost ip6-loopback
ff02::1		ip6-allnodes
ff02::2		ip6-allrouters
HOSTS

# locale and keyboard (the installer changes these for installed systems)
sed -i 's/^# *\(en_US.UTF-8 UTF-8\)/\1/' /etc/locale.gen
locale-gen
printf 'LANG=en_US.UTF-8\n' > /etc/default/locale
ln -sf /usr/share/zoneinfo/Etc/UTC /etc/localtime
echo Etc/UTC > /etc/timezone
cat > /etc/default/keyboard <<'KBD'
XKBMODEL="pc105"
XKBLAYOUT="us"
XKBVARIANT=""
XKBOPTIONS=""
BACKSPACE="guess"
KBD

cat > /etc/motd <<'MOTD'

Altura OS - built from Debian 13 packages and a kernel.org Linux kernel.
Each program's licence is in /usr/share/doc/*/copyright. No warranty.

MOTD
