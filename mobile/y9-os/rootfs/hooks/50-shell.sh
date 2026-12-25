#!/bin/sh
# Altura OS Mobile (Y9) shell integration. build-rootfs.sh has already run
# "make -C altura/shell install DESTDIR=<root>" on the host; this hook (inside the chroot)
# compiles the GSettings schemas so 90_altura and 91_altura-y9 overrides take effect, and sets
# up the user's XDG dirs.
set -eu
[ -f /usr/share/glib-2.0/schemas/90_altura.gschema.override ] || { echo "50-shell: altura-shell not installed" >&2; exit 1; }
glib-compile-schemas /usr/share/glib-2.0/schemas
su -s /bin/sh altura -c 'xdg-user-dirs-update' >/dev/null 2>&1 || true
chown -R 32011:32011 /home/altura
