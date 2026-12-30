#!/usr/bin/env bash
# Sign an OS package / partition image so Harmony Recovery will install or flash
# it. Harmony Recovery installs ONLY packages signed by the Harmony key.
#
#   sign-package.sh <input> [output]
#
# Produces: output = input || RSA2048-sig(256) || "HARMSIG1" || len(input, 8 LE)
# The signature is RSA PKCS#1 v1.5 over SHA-256(input) — exactly what
# src/verify.c checks against the embedded public key. When the input is a ZIP,
# the trailer sits after the archive end, so the signed file is still a valid
# ZIP that unzip reads normally.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
KEY="${HARMONY_KEY:-$here/../keys/harmony_signing_key.pem}"
MAGIC="HARMSIG1"

if [ $# -lt 1 ]; then
    echo "usage: sign-package.sh <input> [output]" >&2
    exit 2
fi
IN="$1"
OUT="${2:-${IN%.zip}-signed.zip}"
if [ ! -f "$KEY" ]; then
    echo "signing key not found: $KEY" >&2
    exit 1
fi
if [ ! -f "$IN" ]; then
    echo "input not found: $IN" >&2
    exit 1
fi

size="$(stat -c%s "$IN")"
tmpsig="$(mktemp)"
trap 'rm -f "$tmpsig"' EXIT

# Raw RSA PKCS#1 v1.5 signature over SHA-256 of the input (256 bytes).
openssl dgst -sha256 -sign "$KEY" -out "$tmpsig" "$IN"

cp "$IN" "$OUT"
cat "$tmpsig" >> "$OUT"
printf '%s' "$MAGIC" >> "$OUT"
# 8-byte little-endian payload length.
for i in 0 1 2 3 4 5 6 7; do
    byte=$(( (size >> (8 * i)) & 0xff ))
    printf "\\$(printf '%03o' "$byte")" >> "$OUT"
done

echo "signed: $OUT (payload ${size} bytes, +$(( $(stat -c%s "$OUT") - size )) byte trailer)"
