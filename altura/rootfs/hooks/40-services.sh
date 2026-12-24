#!/bin/sh
# Services: graphical boot, login screen (greetd), boot test hook, brand boot splash.
set -eu
systemctl set-default graphical.target
systemctl enable greetd.service
# greetd owns tty7 via its own config; no getty is needed on tty1 for the desktop
systemctl enable NetworkManager.service bluetooth.service cups.service cups-browsed.service avahi-daemon.service
systemctl enable altura-boottest.service altura-live-installer.service altura-rfkill-check.service
# Wi-Fi on in NetworkManager's saved state (live session and the first boot of installed
# systems); the user's later choice is kept in the same file. No rfkill state is saved in the
# image (hooks/90-cleanup.sh), so systemd-rfkill restores no block on the first boot.
mkdir -p /var/lib/NetworkManager
cat > /var/lib/NetworkManager/NetworkManager.state <<'NMSTATE'
[main]
NetworkingEnabled=true
WirelessEnabled=true
WWANEnabled=true
NMSTATE
# The Broadcom wl fallback (altura-broadcom-wl.service) is started by its udev rule only.
if [ -f /usr/share/altura/drivers/broadcom-wl.ids ]; then
	test -f /lib/udev/rules.d/70-altura-broadcom-wl.rules || test -f /usr/lib/udev/rules.d/70-altura-broadcom-wl.rules
fi
# The brand boot splash: theme, units (the initramfs is rebuilt once at the end of the build)
sh /usr/share/altura/brandboot/install-hook.sh --no-initramfs
test "$(plymouth-set-default-theme)" = altura-glass
# No network wait at boot
systemctl disable NetworkManager-wait-online.service 2>/dev/null || true
systemctl mask systemd-networkd-wait-online.service 2>/dev/null || true
# Waydroid's container service only does something after "waydroid init"; keep it enabled.
# The login screen (cage + gtkgreet) runs as _greetd; give it the usual graphics/input groups
for g in video render input; do
	if getent group "$g" >/dev/null; then usermod -aG "$g" _greetd; fi
done
