#!/bin/sh
# Altura OS Mobile (Y9) accounts (design D6, 5.3).
# User "altura", uid/gid 32011 (the Halium/Droidian convention, so Android AID-based device
# permissions match), with the groups Droidian's setup gives its user: rootfs-templates
# @ d2212f43 scripts/setup-user.sh (sudo video render audio bluetooth plugdev input dialout
# netdev) plus EXTRA_GROUPS of android-base-files' adduser.conf.hybris (dialout cdrom floppy
# audio video plugdev users system radio android_graphics android_input android_audio
# android_net_bt_admin android_net_bt android_inet android_inet_raw android_inet_admin).
# The password is LOCKED in the image; altura-y9-password.service applies the
# installer-generated one at the first boot. root stays locked.
set -eu
if ! getent group altura >/dev/null; then
	groupadd --gid 32011 altura
fi
if ! id altura >/dev/null 2>&1; then
	useradd --uid 32011 --gid 32011 --create-home --home-dir /home/altura --shell /bin/bash \
		--comment "Altura OS Mobile user" altura
fi
[ "$(id -u altura)" = 32011 ] || { echo "20-user: altura must have uid 32011" >&2; exit 1; }
for g in sudo video render audio bluetooth plugdev input dialout netdev \
	cdrom floppy users system radio android_graphics android_input android_audio \
	android_net_bt_admin android_net_bt android_inet android_inet_raw android_inet_admin; do
	if getent group "$g" >/dev/null; then
		usermod -aG "$g" altura
	else
		echo "20-user: group $g does not exist (skipped)"
	fi
done
passwd -l altura >/dev/null
passwd -l root >/dev/null
chown -R 32011:32011 /home/altura
chmod 0750 /home/altura

# Store mount point (root only) and the Android container's own /data and /cache (inside
# rootfs.img, never on the phone's data partition).
install -d -m 0700 /altura/store
install -d -m 0771 /var/lib/altura/android-data
install -d -m 0771 /var/lib/altura/android-cache
