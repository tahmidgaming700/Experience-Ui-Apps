#!/bin/sh
# The live user "altura" (uid 1000). Password "altura" (needed only to unlock the screen in the
# live session). Admin rights in the live session come from files that the installer removes
# (/etc/sudoers.d/altura-live, /etc/polkit-1/rules.d/49-altura-live.rules); the installer also
# deletes this user and creates the real one.
set -eu
if ! id altura >/dev/null 2>&1; then
	useradd --create-home --uid 1000 --user-group --shell /bin/bash \
		--comment "Altura OS Live User" altura
fi
for g in sudo audio video render input netdev plugdev bluetooth lpadmin users; do
	if getent group "$g" >/dev/null; then usermod -aG "$g" altura; fi
done
echo 'altura:altura' | chpasswd
chmod 0440 /etc/sudoers.d/altura-live
visudo -cf /etc/sudoers.d/altura-live
# root stays locked (no password); admin access is through sudo/polkit
passwd -l root >/dev/null
xdg-user-dirs-update >/dev/null 2>&1 || true
su - altura -c 'xdg-user-dirs-update' >/dev/null 2>&1 || true
# "Install Altura OS" on the live desktop (the installer removes it with the live user)
desk=$(su - altura -c 'xdg-user-dir DESKTOP' 2>/dev/null || echo /home/altura/Desktop)
mkdir -p "$desk"
if [ -f /usr/share/applications/altura-installer.desktop ]; then
	cp /usr/share/applications/altura-installer.desktop "$desk/"
fi
chown -R altura:altura /home/altura
