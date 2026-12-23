#!/bin/sh
# Run the Altura OS shell inside a headless labwc (wlroots headless backend, pixman renderer) and take
# grim screenshots of the desktop, Start menu, search, quick settings, calendar, a notification and the
# Settings app. Development aid only: no GPU, no real input devices, no audio or network services.
#
#   altura/shell/tools/headless-screenshots.sh [OUTDIR]
#
# Environment knobs (for hosts that are not Debian trixie):
#   ALTURA_PYTHON           python with gi + pywayland (default python3)
#   ALTURA_LAYER_SHELL_LIB  path to libgtk4-layer-shell.so.0 if not in /usr/lib/<triplet>
#   GI_TYPELIB_PATH         extra typelib dir if Gtk4LayerShell-1.0.typelib is not installed
#   ALTURA_SHOT_SIZE        output size, default 1920x1080
set -eu
TOP=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-$PWD/altura-shots}
WORK=$(mktemp -d "${TMPDIR:-/tmp}/altura-shots.XXXXXX")
SIZE=${ALTURA_SHOT_SIZE:-1920x1080}
mkdir -p "$OUT"
make -s -C "$TOP" install DESTDIR="$WORK/root" >/dev/null
RUN=$(mktemp -d /tmp/altura-rt.XXXXXX)   # short: AF_UNIX socket paths are limited to 108 bytes
mkdir -p "$WORK/home/.config/altura" "$WORK/home/Desktop" "$WORK/labwc" "$WORK/home/.local/share/themes"
chmod 700 "$RUN"
# labwc only looks for themes in fixed places (not XDG_DATA_DIRS), so copy it under $HOME; labwc
# before 0.8 reads <theme>/openbox-3/themerc instead of <theme>/labwc/themerc.
mkdir -p "$WORK/home/.local/share/themes/Altura/openbox-3"
cp -R "$WORK/root/usr/share/themes/Altura/labwc" "$WORK/home/.local/share/themes/Altura/"
cp "$WORK/root/usr/share/themes/Altura/labwc/themerc" "$WORK/home/.local/share/themes/Altura/openbox-3/"
cp "$WORK/root/etc/xdg/labwc/rc.xml" "$WORK/root/etc/xdg/labwc/menu.xml" "$WORK/labwc/"
# Fake os-release / brand.json so About shows what it would on Altura OS (vendor strings are made up).
cat > "$WORK/os-release" <<'OSR'
NAME="Altura OS"
ID=altura
ID_LIKE=debian
VERSION_ID="1.0"
PRETTY_NAME="Altura OS 1.0"
OSR
printf '{"vendor": "Example Computers", "product": "Glassbook 14", "logo_source": "fallback", "frames": 0}\n' \
  > "$WORK/brand.json"
# Point the default wallpaper at the staged copy.
printf '{"wallpaper": "%s"}\n' "$WORK/root/usr/share/altura/wallpapers/altura-glass-dark-3840x2160.jpg" \
  > "$WORK/home/.config/altura/shell.json"

cat > "$WORK/inside.sh" <<EOF
#!/bin/sh
set -x
shot() { sleep \${2:-1.5}; grim "$OUT/\$1.png"; }
wlr-randr --output HEADLESS-1 --custom-mode $SIZE || true
swaybg -m fill -i "$WORK/root/usr/share/altura/wallpapers/altura-glass-dark-3840x2160.jpg" &
altura-shell > "$WORK/shell.log" 2>&1 &
i=0; while [ ! -f "\$XDG_RUNTIME_DIR/altura-shell.ready" ] && [ \$i -lt 60 ]; do sleep 0.5; i=\$((i+1)); done
echo "ready file: \$(cat "\$XDG_RUNTIME_DIR/altura-shell.ready" 2>/dev/null || echo MISSING)" > "$OUT/ready.txt"
shot 01-desktop 2
foot -a foot --title "Terminal" sh -c 'echo Altura OS; sleep 60' &
shot 02-window 2
wlr-randr > "$OUT/wlr-randr.txt" 2>&1 || true
altura-shellctl toggle-start; shot 03-start
wtype -P Shift_L -p Shift_L; sleep 0.3; wtype -d 40 ter; shot 04-search
altura-shellctl hide-start
altura-shellctl toggle-quick-settings; shot 05-quick-settings
altura-shellctl toggle-calendar; shot 06-calendar
altura-shellctl toggle-calendar
notify-send -a "Altura OS" -i altura "Welcome to Altura OS" "This is a test notification from the headless screenshot run."
shot 07-notification 1
altura-shellctl toggle-notifications; shot 08-notification-centre
altura-shellctl toggle-notifications
altura-settings > "$WORK/settings.log" 2>&1 &
shot 09-settings 4
for p in display tablet apps about; do
  pkill -f altura_shell.settings_app; sleep 0.5
  altura-settings --page=\$p >> "$WORK/settings.log" 2>&1 &
  shot 10-settings-\$p 3
done
pkill -f altura_shell.settings_app || true
# Tablet layout, then light mode with another accent (the shell watches its config file).
printf '{"wallpaper": "%s", "tablet_mode": "on"}\n' "$WORK/root/usr/share/altura/wallpapers/altura-glass-dusk-3840x2160.jpg" \
  > "$WORK/home/.config/altura/shell.json"
altura-shellctl wallpaper "$WORK/root/usr/share/altura/wallpapers/altura-glass-dusk-3840x2160.jpg"
shot 11-tablet-desktop 2
altura-shellctl toggle-start; shot 12-tablet-start
altura-shellctl hide-start
printf '{"wallpaper": "%s", "tablet_mode": "off", "color_scheme": "light", "accent": "violet"}\n' \
  "$WORK/root/usr/share/altura/wallpapers/altura-glass-light-3840x2160.jpg" > "$WORK/home/.config/altura/shell.json"
altura-shellctl wallpaper "$WORK/root/usr/share/altura/wallpapers/altura-glass-light-3840x2160.jpg"
sleep 1
altura-shellctl toggle-start; shot 13-light-start
altura-shellctl hide-start
altura-shellctl toggle-quick-settings; shot 14-light-quick-settings
altura-shellctl toggle-quick-settings
altura-shellctl ping > "$OUT/ping.txt" 2>&1 || true
cp "$WORK/shell.log" "$WORK/settings.log" "$OUT/" 2>/dev/null || true
labwc --exit
EOF
chmod +x "$WORK/inside.sh"

env -i HOME="$WORK/home" PATH="$WORK/root/usr/bin:/usr/local/bin:/usr/bin:/bin" \
  XDG_RUNTIME_DIR="$RUN" XDG_CONFIG_HOME="$WORK/home/.config" XDG_CACHE_HOME="$WORK/home/.cache" \
  XDG_DATA_DIRS="$WORK/root/usr/share:/usr/local/share:/usr/share" \
  XDG_CONFIG_DIRS="$WORK/root/etc/xdg:/etc/xdg" XDG_CURRENT_DESKTOP=Altura:labwc:wlroots \
  ALTURA_SHELL_LIB="$WORK/root/usr/lib/altura-shell" ALTURA_PYTHON="${ALTURA_PYTHON:-python3}" \
  ALTURA_LAYER_SHELL_LIB="${ALTURA_LAYER_SHELL_LIB:-}" GI_TYPELIB_PATH="${GI_TYPELIB_PATH:-}" \
  WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 WLR_HEADLESS_OUTPUTS=1 \
  ALTURA_OS_RELEASE="$WORK/os-release" ALTURA_BRAND_JSON="$WORK/brand.json" LANG=C.UTF-8 \
  timeout 240 dbus-run-session -- labwc -C "$WORK/labwc" -s "$WORK/inside.sh" > "$OUT/labwc.log" 2>&1 || true
ls -la "$OUT"
echo "work dirs (safe to delete): $WORK $RUN"
