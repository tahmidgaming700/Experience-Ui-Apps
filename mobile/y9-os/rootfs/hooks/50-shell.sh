#!/bin/sh
# Altura OS Mobile (Y9) shell/edition integration, run inside the chroot by build-rootfs.sh.
#
# Edition is chosen at build time with ALTURA_EDITION (phosh | plasma); default phosh, which keeps
# the historic behaviour. build-rootfs.sh installs packages-base.txt plus the edition's delta
# (packages-phosh.txt or packages-plasma.txt) before this hook runs. This hook then:
#   1. records the edition in /etc/altura-y9/edition,
#   2. copies the edition's staged overlay (usr/share/altura-y9/editions/<edition>/root/) into /,
#   3. does the per-shell setup (phosh: compile the altura-shell GSettings schemas; plasma: nothing
#      extra — KWin/plasmashell read /etc/altura-y9/plasma/kwinrc staged in step 2),
#   4. sets up the user's XDG dirs.
# The session launcher (/usr/libexec/altura-y9/session) reads /etc/altura-y9/edition to pick the
# default session (altura/phosh for phosh, plasma for plasma). Not booted on a phone.
#
# ALTURA_Y9_TEST_ROOT (tests only, tests/y9os/test_editions.py) prefixes every absolute path, so
# the hook can run against a fake tree. It is never set during a real build (prefix empty -> /).
set -eu

R="${ALTURA_Y9_TEST_ROOT:-}"
EDITION="${ALTURA_EDITION:-phosh}"
case "$EDITION" in
	phosh | plasma) ;;
	*) echo "50-shell: unknown ALTURA_EDITION '$EDITION' (want phosh|plasma)" >&2; exit 1 ;;
esac

STAGE="$R/usr/share/altura-y9/editions/$EDITION/root"
[ -d "$STAGE" ] || { echo "50-shell: edition overlay $STAGE missing" >&2; exit 1; }

# 1 + 2: record the edition and activate its staged overlay.
mkdir -p "$R/etc/altura-y9"
cp -a "$STAGE"/. "$R/"
[ "$(cat "$R/etc/altura-y9/edition")" = "$EDITION" ] || { echo "50-shell: edition marker mismatch" >&2; exit 1; }

# 3: per-shell setup.
if [ "$EDITION" = phosh ]; then
	[ -f "$R/usr/share/glib-2.0/schemas/90_altura.gschema.override" ] || { echo "50-shell: altura-shell not installed" >&2; exit 1; }
	glib-compile-schemas "$R/usr/share/glib-2.0/schemas"
else
	# plasma: startplasma-mobile needs no schema compile; the kwinrc was staged in step 2.
	[ -f "$R/etc/altura-y9/plasma/kwinrc" ] || { echo "50-shell: plasma kwinrc missing" >&2; exit 1; }
fi

# 4: user XDG dirs (both editions).
su -s /bin/sh altura -c 'xdg-user-dirs-update' >/dev/null 2>&1 || true
chown -R 32011:32011 "$R/home/altura" 2>/dev/null || true
