#!/bin/sh
#
# Build the static arm64 network tools that Internet Recovery (JKM-LX2 erecovery_ramdisk)
# adds to the TWRP ramdisk. Runs INSIDE an Alpine Linux 3.20 arm64 container (CI: the
# ubuntu-24.04-arm runner; locally: docker --platform linux/arm64 with qemu-user):
#
#   docker run --rm --platform linux/arm64 -v "$PWD:/repo:ro" -v "$OUT:/out" alpine:3.20 \
#       sh /repo/scripts/inetrec/build-tools.sh /out
#
# Output (<out>/):
#   busybox         Alpine's busybox-static package (sh, udhcpc, ip, sha256sum, unzip, date, ...)
#   curl            curl, static: OpenSSL (TLS), c-ares (DNS with --dns-servers), HTTP/HTTPS only
#   jq              jq, static, without oniguruma (the manifest program uses no regex)
#   wpa_supplicant  wpa_supplicant 2.11, static: nl80211 + libnl, WPA2-PSK, WPA3-SAE, no EAP/WPS/P2P/AP
#   wpa_cli, wpa_passphrase
#   cacert.pem      Mozilla CA bundle from Alpine's ca-certificates-bundle package
#   tools.json      versions, sha256 of every output, Alpine package versions
#   licenses/       licence texts of every tool (shipped in the ramdisk next to them)
#
# Sources: Alpine packages (signed apk repository) and three upstream tarballs pinned by
# sha256 below (curl: GPG signature by Daniel Stenberg checked when the pin was taken; jq:
# matches the sha256sum.txt of the jq-1.7.1 GitHub release; wpa_supplicant: w1.fi release).
set -eu
OUT=${1:?usage: build-tools.sh <out-dir>}
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT

CURL_V=8.11.1
CURL_URL=https://curl.se/download/curl-$CURL_V.tar.xz
CURL_SHA=c7ca7db48b0909743eaef34250da02c19bc61d4f1dcedd6603f109409536ab56
JQ_V=1.7.1
JQ_URL=https://github.com/jqlang/jq/releases/download/jq-$JQ_V/jq-$JQ_V.tar.gz
JQ_SHA=478c9ca129fd2e3443fe27314b455e211e0d8c60bc8ff7df703873deeee580c2
WPA_V=2.11
WPA_URL=https://w1.fi/releases/wpa_supplicant-$WPA_V.tar.gz
WPA_SHA=912ea06f74e30a8e36fbb68064d6cdff218d8d591db0fc5d75dee6c81ac7fc0a

log() { echo "[inetrec-tools] $*" >&2; }

[ "$(uname -m)" = aarch64 ] || { log "must run on aarch64 (got $(uname -m))"; exit 1; }
[ -f /etc/alpine-release ] || { log "must run in an Alpine container"; exit 1; }

log "packages"
apk add --no-cache -q build-base linux-headers perl pkgconf xz curl file \
  openssl-dev openssl-libs-static c-ares-dev c-ares-static libnl3-dev libnl3-static \
  busybox-static ca-certificates-bundle

fetch() { # url sha256 dest
  n=1
  until curl -fsSL --retry 3 -o "$3" "$1"; do
    [ $n -ge 4 ] && { log "download failed: $1"; exit 1; }
    n=$((n + 1)); sleep 10
  done
  got=$(sha256sum "$3" | cut -d' ' -f1)
  [ "$got" = "$2" ] || { log "sha256 mismatch for $1: $got (want $2)"; exit 1; }
}

cd "$W"
fetch "$CURL_URL" "$CURL_SHA" curl.tar.xz
fetch "$JQ_URL" "$JQ_SHA" jq.tar.gz
fetch "$WPA_URL" "$WPA_SHA" wpa.tar.gz
mkdir curl jq wpa
tar -xJf curl.tar.xz -C curl --strip-components=1
tar -xzf jq.tar.gz -C jq --strip-components=1
tar -xzf wpa.tar.gz -C wpa --strip-components=1
J=$(nproc)

log "curl $CURL_V"
( cd curl
  ./configure -q --host=aarch64-alpine-linux-musl --disable-shared --enable-static \
    --with-openssl --enable-ares --without-zlib --without-brotli --without-zstd \
    --without-libpsl --without-libidn2 --without-nghttp2 --without-libssh2 \
    --disable-ldap --disable-ldaps --disable-rtsp --disable-dict --disable-telnet \
    --disable-tftp --disable-pop3 --disable-imap --disable-smb --disable-smtp \
    --disable-gopher --disable-mqtt --disable-ftp --disable-file --disable-manual \
    --disable-docs --disable-ntlm --disable-unix-sockets --disable-alt-svc \
    --without-ca-path --with-ca-bundle=/inetrec/etc/cacert.pem \
    LDFLAGS="-static" CFLAGS="-Os"
  make -s -j"$J" curl_LDFLAGS=-all-static
  strip src/curl
  install -m 0755 src/curl "$OUT/curl" )

log "jq $JQ_V"
( cd jq
  ./configure -q --disable-docs --disable-valgrind --disable-maintainer-mode \
    --with-oniguruma=no --enable-all-static --disable-shared --enable-static CFLAGS="-Os"
  make -s -j"$J"
  strip jq
  install -m 0755 jq "$OUT/jq" )

log "wpa_supplicant $WPA_V"
( cd wpa/wpa_supplicant
  cat > .config <<'EOF'
CONFIG_DRIVER_NL80211=y
CONFIG_LIBNL32=y
CONFIG_CTRL_IFACE=y
CONFIG_BACKEND=file
CONFIG_NO_CONFIG_WRITE=y
CONFIG_TLS=openssl
CONFIG_SAE=y
CONFIG_IEEE80211N=y
CONFIG_IEEE80211AC=y
CONFIG_NO_RANDOM_POOL=y
CONFIG_DEBUG_FILE=y
EOF
  make -s -j"$J" LDFLAGS="-static" EXTRALIBS="-lnl-genl-3 -lnl-3 -lssl -lcrypto -lpthread -lm" \
    wpa_supplicant wpa_cli wpa_passphrase
  for b in wpa_supplicant wpa_cli wpa_passphrase; do strip "$b"; install -m 0755 "$b" "$OUT/$b"; done )

log "busybox, CA bundle"
install -m 0755 /bin/busybox.static "$OUT/busybox"
install -m 0644 /etc/ssl/certs/ca-certificates.crt "$OUT/cacert.pem"

# "name-version-release" of an installed Alpine package
pkgver() { apk list -I "$1" 2>/dev/null | awk -v p="$1" 'index($1, p "-") == 1 && substr($1, length(p) + 2, 1) ~ /[0-9]/ { print $1; exit }'; }
for p in busybox-static openssl-libs-static c-ares-static libnl3-static ca-certificates-bundle musl; do
  [ -n "$(pkgver "$p")" ] || { log "cannot read the version of $p"; exit 1; }
done

log "licences"
L="$OUT/licenses"; mkdir -p "$L"
cp curl/COPYING "$L/curl-COPYING.txt"
cp jq/COPYING "$L/jq-COPYING.txt"
cp wpa/COPYING "$L/wpa_supplicant-COPYING.txt"
cat > "$L/README.txt" <<EOF
Third-party tools in /inetrec/bin (Internet Recovery for JKM-LX2), built statically for arm64
by scripts/inetrec/build-tools.sh in Alpine Linux $(cat /etc/alpine-release):
  curl $CURL_V (curl licence, licenses/curl-COPYING.txt) - $CURL_URL
  jq $JQ_V (MIT, licenses/jq-COPYING.txt) - $JQ_URL
  wpa_supplicant/wpa_cli/wpa_passphrase $WPA_V (BSD-3-Clause, licenses/wpa_supplicant-COPYING.txt) - $WPA_URL
  busybox (GPL-2.0, /licenses/GPL-2.0.txt; Alpine package $(pkgver busybox-static);
    source: https://busybox.net and Alpine aports main/busybox)
Statically linked libraries: OpenSSL (Apache-2.0, $(pkgver openssl-libs-static)),
c-ares (MIT, $(pkgver c-ares-static)), libnl3 (LGPL-2.1, /licenses/LGPL-2.1.txt,
$(pkgver libnl3-static)), musl libc (MIT). CA certificates: Mozilla
(MPL-2.0, /inetrec/licenses/MPL-2.0.txt, $(pkgver ca-certificates-bundle)).
Corresponding source for the GPL/LGPL parts: the Alpine aports packages named above.
EOF

log "check: every binary is a static aarch64 ELF"
for b in busybox curl jq wpa_supplicant wpa_cli wpa_passphrase; do
  f=$(file -b "$OUT/$b")
  echo "$b: $f" >&2
  case "$f" in *ARM\ aarch64*) ;; *) log "$b is not aarch64"; exit 1 ;; esac
  case "$f" in *statically\ linked*|*static-pie\ linked*) ;; *) log "$b is not static"; exit 1 ;; esac
done
"$OUT/curl" --version | head -2 >&2
"$OUT/curl" --version | grep -q 'AsynchDNS' || { log "curl without c-ares"; exit 1; }
"$OUT/curl" --version | grep -qi 'openssl' || { log "curl without OpenSSL"; exit 1; }
"$OUT/jq" -n '1+1' | grep -qx 2
"$OUT/wpa_passphrase" test 12345678 | grep -q 'psk='
for a in sh udhcpc ip sha256sum unzip date dd stat timeout nslookup od pidof dmesg find mount umount xzcat tar chown id; do
  "$OUT/busybox" --list | grep -qx "$a" || { log "busybox lacks applet $a"; exit 1; }
done
# the Recovery Apps check refuses hard links with find -links (an unknown option must not pass)
"$OUT/busybox" find "$OUT/busybox" -type f -links +0 | grep -q busybox || { log "busybox find lacks -links"; exit 1; }

{
  printf '{\n  "alpine": "%s",\n' "$(cat /etc/alpine-release)"
  printf '  "curl": "%s", "jq": "%s", "wpa_supplicant": "%s",\n' "$CURL_V" "$JQ_V" "$WPA_V"
  printf '  "packages": ['
  sep=""
  for p in busybox-static openssl-libs-static c-ares-static libnl3-static ca-certificates-bundle musl; do
    printf '%s"%s"' "$sep" "$(pkgver "$p")"; sep=", "
  done
  printf '],\n'
  printf '  "sha256": {\n'
  first=1
  for b in busybox curl jq wpa_supplicant wpa_cli wpa_passphrase cacert.pem; do
    [ $first = 1 ] || printf ',\n'; first=0
    printf '    "%s": "%s"' "$b" "$(sha256sum "$OUT/$b" | cut -d' ' -f1)"
  done
  printf '\n  }\n}\n'
} > "$OUT/tools.json"
cat "$OUT/tools.json" >&2
log "done: $(du -sh "$OUT" | cut -f1)"
