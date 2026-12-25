#!/bin/sh
# Altura OS Mobile (Y9) container wiring, layers L4-L7 (design D7, D10, 5.3).
#  - /usr/sbin/mount-android.sh (lxc-android's partition mounter) is diverted and replaced by a
#    two-line stub that execs /usr/libexec/altura-y9/mount-android (mounts no fstab entry);
#  - /var/lib/lxc/android/config includes /etc/altura-y9/lxc-android-blockdev.conf (device
#    rules: no block writes, no whole-disk access).
set -eu
STUB=/usr/share/altura-y9/mount-android.sh.stub
[ -f "$STUB" ] || { echo "30-container: $STUB missing (overlay not installed?)" >&2; exit 1; }
[ -f /usr/sbin/mount-android.sh ] || { echo "30-container: lxc-android's mount-android.sh missing" >&2; exit 1; }

if ! dpkg-divert --list /usr/sbin/mount-android.sh | grep -q 'local diversion'; then
	dpkg-divert --local --rename --divert /usr/sbin/mount-android.sh.distrib --add /usr/sbin/mount-android.sh
fi
install -m 0755 "$STUB" /usr/sbin/mount-android.sh
chmod 0644 /usr/sbin/mount-android.sh.distrib

CONF=/var/lib/lxc/android/config
LINE="lxc.include = /etc/altura-y9/lxc-android-blockdev.conf"
[ -f "$CONF" ] || { echo "30-container: $CONF missing" >&2; exit 1; }
if ! grep -qxF "$LINE" "$CONF"; then
	printf '\n# Altura OS Mobile (Y9): block device rules (no writes, no whole-disk access)\n%s\n' "$LINE" >> "$CONF"
fi
grep -qxF "$LINE" "$CONF"
[ -s /etc/altura-y9/lxc-android-blockdev.conf ]
