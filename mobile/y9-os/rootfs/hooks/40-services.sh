#!/bin/sh
# Altura OS Mobile (Y9) units (design D8, D10, 5.3): enable ours, mask what must never run.
set -eu
mask() {
	ln -sfn /dev/null "/etc/systemd/system/$1"
}
mkdir -p /etc/systemd/system /etc/systemd/system-generators
# L4: lxc-android's host partition mounter
mask android-mount.service
# Droidian's session unit: our altura-mobile-session.service runs phosh when needed
mask phosh.service
# phosh-config-hwcomposer's drop-in would bind the hwcomposer service to phosh.service
mkdir -p /etc/systemd/system/android-service@hwcomposer.service.d
ln -sfn /dev/null /etc/systemd/system/android-service@hwcomposer.service.d/20-phosh.conf
# L8: never auto-mount partitions found in the GPT
ln -sfn /dev/null /etc/systemd/system-generators/systemd-gpt-auto-generator
# Droidian's USB and boot-completed helpers are not used (we ship our own USB unit)
for u in usb-tethering.service usb-moded.service hybris-usb.service; do
	if [ -e "/usr/lib/systemd/system/$u" ] || [ -e "/lib/systemd/system/$u" ]; then
		mask "$u"
	fi
done

# L8: disable the util-linux/fdisk one-liners that can destroy a partition table or data
# (the files stay registered with dpkg as local diversions, renamed and not executable).
for t in /usr/sbin/blkdiscard /usr/sbin/wipefs /usr/sbin/sfdisk /usr/sbin/fdisk /usr/sbin/cfdisk; do
	if [ -e "$t" ] && ! dpkg-divert --list "$t" | grep -q 'local diversion'; then
		dpkg-divert --local --rename --divert "$t.altura-disabled" --add "$t"
		chmod 0644 "$t.altura-disabled"
	fi
done

systemctl enable altura-y9-store-config.service altura-y9-password.service \
	altura-y9-lxc-rules.service altura-y9-android-mount.service altura-y9-usbnet.service \
	altura-y9-logs.timer altura-y9-logs-final.service altura-y9-boot-ok.service \
	altura-mobile-session.service altura-boottest.service
systemctl enable ssh.service
systemctl set-default graphical.target
