#!/bin/sh
# Make the GRUB theme fonts (family name "Altura") with the grub-mkfont of the image root.
#   make_grub_fonts.sh <rootdir> <outdir>      (outdir may be inside or outside rootdir)
# Writes <outdir>/altura-16.pf2, altura-20.pf2, altura-28.pf2 from Inter (fonts-inter), or
# DejaVu Sans if Inter is missing, and <outdir>/FONT-LICENSE.txt: the font package's copyright
# file (Inter: SIL Open Font License 1.1), which has to travel with the converted fonts.
set -eu
ROOT=$1
OUT=$2
for f in /usr/share/fonts/opentype/inter/Inter-Regular.otf:fonts-inter \
	/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf:fonts-dejavu-core; do
	if [ -f "$ROOT${f%%:*}" ]; then FONT=${f%%:*} PKG=${f#*:}; break; fi
done
[ -n "${FONT:-}" ] || { echo "make_grub_fonts: no font found in $ROOT" >&2; exit 1; }
COPYRIGHT="$ROOT/usr/share/doc/$PKG/copyright"
[ -f "$COPYRIGHT" ] || { echo "make_grub_fonts: $COPYRIGHT is missing" >&2; exit 1; }
mkdir -p "$OUT"
tmp=$(mktemp -d "$ROOT/tmp/grubfont.XXXXXX")
for s in 16 20 28; do
	chroot "$ROOT" grub-mkfont -n Altura -s "$s" -o "${tmp#"$ROOT"}/altura-$s.pf2" "$FONT"
	cp "$tmp/altura-$s.pf2" "$OUT/altura-$s.pf2"
done
rm -rf "$tmp"
{
	echo "The altura-*.pf2 files in this folder are $FONT (Debian package $PKG),"
	echo "converted to GRUB's font format with grub-mkfont. Licence of the font, from"
	echo "/usr/share/doc/$PKG/copyright:"
	echo
	cat "$COPYRIGHT"
} > "$OUT/FONT-LICENSE.txt"
