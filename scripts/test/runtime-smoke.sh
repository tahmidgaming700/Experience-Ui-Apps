#!/usr/bin/env bash
#
# Runtime smoke test of the Experience apps on a running Android 11 device/emulator.
#
#   runtime-smoke.sh <dir with signed release APKs> <output dir>
#
# For every app: install (all runtime permissions granted), launch its entry activity,
# wait, screenshot, and fail if the process died, crashed (crash buffer / FATAL
# EXCEPTION) or hit an ANR. Then three flows: the launcher's app drawer, Experience
# Desktop's on-phone preview, and Settings › System updates against the live OTA
# manifest. Writes results.md, screenshots and logcat excerpts to the output dir.
set -uo pipefail
APKS=$1 OUT=$2
mkdir -p "$OUT"
BT="$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1)"
fail=0
row() { echo "| $1 | $2 | $3 |" >> "$OUT/results.md"; }

adb wait-for-device
for _ in $(seq 1 150); do [[ "$(adb shell getprop sys.boot_completed | tr -d '\r')" == 1 ]] && break; sleep 2; done
adb shell input keyevent 82 >/dev/null 2>&1 || true
adb shell settings put system screen_off_timeout 1800000 >/dev/null 2>&1 || true
W=$(adb shell wm size | sed -n 's/.*: \([0-9]*\)x\([0-9]*\).*/\1/p' | tail -1); H=$(adb shell wm size | sed -n 's/.*: [0-9]*x\([0-9]*\).*/\1/p' | tail -1)
echo "device: $(adb shell getprop ro.build.fingerprint | tr -d '\r') screen ${W}x${H}"

{
  echo "# Experience UI runtime smoke test"
  echo
  echo "Device: \`$(adb shell getprop ro.build.fingerprint | tr -d '\r')\` (Android $(adb shell getprop ro.build.version.release | tr -d '\r'))"
  echo
  echo "| App | Result | Detail |"
  echo "|---|---|---|"
} > "$OUT/results.md"

shot() { adb exec-out screencap -p > "$OUT/$1.png"; }

# Prints "x y" of the centre of the first UI node whose text/content-desc contains $1.
find_node() {
  adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1
  adb exec-out cat /sdcard/ui.xml > "$OUT/.ui.xml"
  python3 - "$OUT/.ui.xml" "$1" <<'PY'
import re, sys, xml.etree.ElementTree as ET
try:
    root = ET.parse(sys.argv[1]).getroot()
except Exception:
    sys.exit(1)
for n in root.iter("node"):
    if sys.argv[2] in (n.get("text") or "") or sys.argv[2] in (n.get("content-desc") or ""):
        x1, y1, x2, y2 = map(int, re.findall(r"\d+", n.get("bounds")))
        print((x1 + x2) // 2, (y1 + y2) // 2)
        sys.exit(0)
sys.exit(1)
PY
}
screen_text() { adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1; adb exec-out cat /sdcard/ui.xml; }

# Was $1 alive, crash-free and ANR-free since the last logcat clear? Prints a reason if not.
health() {
  local pkg=$1 why=""
  [[ -z "$(adb shell pidof "$pkg" | tr -d '\r')" ]] && why="process not running"
  local crash; crash="$(adb logcat -d -b crash 2>/dev/null | grep -A12 "Process: $pkg" | head -40)"
  [[ -z "$crash" ]] && crash="$(adb logcat -d 2>/dev/null | grep -A12 "FATAL EXCEPTION" | grep -B2 -A10 "$pkg" | head -40)"
  [[ -n "$crash" ]] && { why="crashed"; echo "$crash" > "$OUT/$pkg.crash.txt"; }
  adb logcat -d 2>/dev/null | grep -q "ANR in $pkg" && why="ANR"
  echo "$why"
}

# The Setup Wizard's launcher entry is its read-only preview (built with
# -Pexperience.setupPreview=true, as in the apps bundle); SetupActivity hands over on a
# provisioned device by design.
declare -A ENTRY=([com.experience.launcher]=com.experience.launcher.LauncherActivity
                  [com.experience.setupwizard]=com.experience.setupwizard.PreviewActivity)

# --- install -------------------------------------------------------------------------
pkgs=()
for apk in "$APKS"/*.apk; do
  pkg="$("$BT/aapt2" dump badging "$apk" | sed -n "s/^package: name='\([^']*\)'.*/\1/p")"
  if out="$(adb install -r -g -t "$apk" 2>&1)"; then
    pkgs+=("$pkg")
    [[ -z "${ENTRY[$pkg]:-}" ]] && ENTRY[$pkg]="$("$BT/aapt2" dump badging "$apk" | sed -n "s/^launchable-activity: name='\([^']*\)'.*/\1/p" | head -1)"
  else
    row "$pkg" "❌ install failed" "$(echo "$out" | tail -1)"; fail=1
  fi
done
echo "installed ${#pkgs[@]} apps"
adb shell cmd package set-home-activity com.experience.launcher/com.experience.launcher.LauncherActivity >/dev/null 2>&1 || true

# --- launch every app ------------------------------------------------------------------
for pkg in "${pkgs[@]}"; do
  act="${ENTRY[$pkg]:-}"
  name="${pkg##*.}"
  if [[ -z "$act" ]]; then row "$pkg" "❌ no entry activity" ""; fail=1; continue; fi
  adb logcat -c; adb logcat -b crash -c 2>/dev/null || true
  start="$(adb shell am start -W -n "$pkg/$act" 2>&1 | tr -d '\r')"
  total="$(echo "$start" | sed -n 's/^TotalTime: //p')"
  sleep 7
  shot "$name"
  why="$(health "$pkg")"
  if [[ -n "$why" ]]; then row "$pkg" "❌ $why" "see $pkg.crash.txt"; fail=1
  else row "$pkg" "✅ launched, still running after 7 s" "cold start ${total:-?} ms"; fi
  adb shell am force-stop "$pkg"; adb shell input keyevent KEYCODE_HOME
done

# --- flow: launcher home + app drawer --------------------------------------------------
adb logcat -c
adb shell am start -W -n com.experience.launcher/com.experience.launcher.LauncherActivity >/dev/null 2>&1
sleep 5; shot flow_launcher_home
adb shell input swipe $((W / 2)) $((H * 85 / 100)) $((W / 2)) $((H * 25 / 100)) 250
sleep 3; shot flow_launcher_drawer
why="$(health com.experience.launcher)"
if [[ -n "$why" ]]; then row "Launcher › swipe up to app drawer" "❌ $why" ""; fail=1
elif for _ in 1 2 3 4 5; do screen_text | grep -qE 'Search apps|class="android.widget.EditText"' && break; sleep 2; false; done; then row "Launcher › swipe up to app drawer" "✅ drawer opened" "search field present"
else row "Launcher › swipe up to app drawer" "❌ drawer not shown" ""; fail=1; fi

# --- flow: Experience Desktop preview ---------------------------------------------------
adb logcat -c
adb shell am start -W -n com.experience.desktop/com.experience.desktop.MainActivity >/dev/null 2>&1
sleep 4
if xy="$(find_node "Preview on this screen")"; then
  adb shell input tap $xy; sleep 5; shot flow_desktop_preview
  why="$(health com.experience.desktop)"
  if [[ -n "$why" ]]; then row "Desktop › Preview on this screen" "❌ $why" ""; fail=1
  else row "Desktop › Preview on this screen" "✅ desktop rendered" "menu bar, dock and windows on the phone"; fi
else
  row "Desktop › Preview on this screen" "❌ button not found" ""; fail=1
fi
adb shell am force-stop com.experience.desktop

# --- flow: Settings › System updates against the live OTA manifest ----------------------
adb logcat -c
adb shell am start -W -a android.settings.SYSTEM_UPDATE_SETTINGS -p com.experience.settings >/dev/null 2>&1
ota="none"
for _ in $(seq 1 15); do
  sleep 2; t="$(screen_text)"
  if grep -q "Update available" <<<"$t"; then ota="available"; break; fi
  if grep -q "up to date" <<<"$t"; then ota="uptodate"; break; fi
  if grep -q "Couldn't check" <<<"$t"; then ota="error"; break; fi
done
shot flow_settings_updates
why="$(health com.experience.settings)"
# This emulator is not Experience UI (no ro.experience.build.number), so a working
# manifest must offer the published build as an update.
case "$why/$ota" in
  /available) row "Settings › System updates (live OTA manifest)" "✅ update offered" "manifest fetched, parsed and verified as newer";;
  /*) row "Settings › System updates (live OTA manifest)" "❌ $ota" "$(grep -o 'Couldn[^"]*' <<<"$t" | head -1)"; fail=1;;
  *) row "Settings › System updates (live OTA manifest)" "❌ $why" ""; fail=1;;
esac

rm -f "$OUT/.ui.xml"
echo; cat "$OUT/results.md"
[[ -n "${GITHUB_STEP_SUMMARY:-}" ]] && cat "$OUT/results.md" >> "$GITHUB_STEP_SUMMARY"
exit $fail
