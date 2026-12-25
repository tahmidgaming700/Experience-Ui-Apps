#!/bin/sh
# Altura OS Mobile (Y9) identity: os-release, issue, hostname, hosts, locale.
# Runs inside the image chroot (sh -eu), called by scripts/y9-os/build-rootfs.sh.
set -eu

# /usr/lib/os-release belongs to base-files; divert it so package upgrades keep ours.
if ! dpkg-divert --list /usr/lib/os-release | grep -q altura; then
	dpkg-divert --package altura-y9-identity --divert /usr/lib/os-release.debian --rename /usr/lib/os-release
fi
cat > /usr/lib/os-release <<'OSR'
PRETTY_NAME="Altura OS Mobile 1.0 (Y9, experimental)"
NAME="Altura OS Mobile"
VERSION="1.0 (Y9, experimental)"
VERSION_ID=1.0
ID=altura-mobile
ID_LIKE=debian
VARIANT="Huawei Y9 2019 (JKM)"
VARIANT_ID=y9
HOME_URL="https://github.com/tahmidgaming700/Experience-Ui-Apps"
BUG_REPORT_URL="https://github.com/tahmidgaming700/Experience-Ui-Apps/issues"
OSR
ln -sf ../usr/lib/os-release /etc/os-release

for f in /etc/issue /etc/issue.net; do
	if ! dpkg-divert --list "$f" | grep -q altura; then
		dpkg-divert --package altura-y9-identity --divert "$f.debian" --rename "$f"
	fi
done
printf 'Altura OS Mobile 1.0 (Y9, experimental) \\n \\l\n\n' > /etc/issue
printf 'Altura OS Mobile 1.0 (Y9, experimental)\n' > /etc/issue.net

echo altura-y9 > /etc/hostname
cat > /etc/hosts <<'HOSTS'
127.0.0.1	localhost
127.0.1.1	altura-y9
::1		localhost ip6-localhost ip6-loopback
ff02::1		ip6-allnodes
ff02::2		ip6-allrouters
HOSTS

if [ -f /etc/locale.gen ]; then
	sed -i 's/^# *\(en_US.UTF-8 UTF-8\)/\1/' /etc/locale.gen
	locale-gen
fi
printf 'LANG=en_US.UTF-8\n' > /etc/default/locale
mkdir -p /usr/share/altura
printf '1.0\n' > /usr/share/altura/y9-os-version
