#!/bin/sh
# App support and package sources of the finished image.
set -eu

# Flathub, system-wide (no apps preinstalled). The .flatpakrepo file carries Flathub's key.
flatpak remote-add --system --if-not-exists flathub /usr/share/altura/flatpak/flathub.flatpakrepo
flatpak remotes --system --columns=name | grep -qx flathub

# Apt sources for the installed/live system: the normal Debian mirrors (security updates),
# not the build snapshot, plus the Waydroid repository (key pinned in the Altura OS repo).
rm -f /etc/apt/sources.list /etc/apt/sources.list.d/*.list
cat > /etc/apt/sources.list.d/debian.sources <<'SRC'
Types: deb
URIs: https://deb.debian.org/debian
Suites: trixie trixie-updates
Components: main contrib non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg

Types: deb
URIs: https://security.debian.org/debian-security
Suites: trixie-security
Components: main contrib non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
SRC
cat > /etc/apt/sources.list.d/waydroid.sources <<'SRC'
Types: deb
URIs: https://repo.waydro.id/
Suites: trixie
Components: main
Architectures: amd64
Signed-By: /usr/share/keyrings/altura-waydroid.gpg
SRC
if [ ! -f /usr/share/keyrings/debian-archive-keyring.gpg ]; then
	echo "30-apps: debian-archive-keyring is not installed" >&2
	exit 1
fi

# GLib schemas, icon caches, desktop database, fonts
glib-compile-schemas /usr/share/glib-2.0/schemas
for t in /usr/share/icons/hicolor /usr/share/icons/Papirus /usr/share/icons/Papirus-Dark /usr/share/icons/Adwaita; do
	if [ -d "$t" ] && command -v gtk-update-icon-cache >/dev/null; then gtk-update-icon-cache -q -f "$t" || true; fi
done
update-desktop-database -q /usr/share/applications || true
fc-cache -s >/dev/null 2>&1 || true

# Hide launchers that duplicate others in the Start menu: Calamares' own "Install System" (it
# cannot get admin rights by itself; "Install Altura OS" starts it), foot's server/client
# helpers, blueman's adapter dialog. A Hidden=true entry in /usr/local/share/applications
# overrides the package's file and survives package upgrades.
mkdir -p /usr/local/share/applications
for d in calamares foot-server footclient blueman-adapters; do
	if [ -f "/usr/share/applications/$d.desktop" ]; then
		printf '[Desktop Entry]\nType=Application\nName=%s\nHidden=true\n' "$d" > "/usr/local/share/applications/$d.desktop"
	fi
done
