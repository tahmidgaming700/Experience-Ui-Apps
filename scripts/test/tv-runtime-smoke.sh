#!/usr/bin/env bash
#
# Runtime smoke test of the Experience UI Android TV apps on a running Android TV device or
# emulator (written for the stock Google Android TV emulator, API 30 x86).
#
#   tv-runtime-smoke.sh <dir with the 9 signed TV APKs> <output dir>
#
# 1. installs the APKs (runtime permissions granted) and makes Experience TV Home the
#    HOME role holder (cmd role add-role-holder, read back from dumpsys role; if another
#    launcher still answers HOME, the competing launchers are disabled for the run, standing
#    in for the TV GSI, which removes them), presses HOME and checks TV Home is the resumed
#    activity and the HOME role holder;
# 2. checks the home rendered (Experience row, app cards, a focused element);
# 3. drives it with the D-pad (focus must move after every key, the top bar must be
#    reachable), opens the card menu by long-press and by MENU, opens a card, and checks
#    that HOME on Home returns focus to the first card;
# 4. launches every TV app through its LEANBACK_LAUNCHER intent, checks it is still running
#    after 7 s with no crash or ANR, that a D-pad key (DOWN, else RIGHT, UP, LEFT) moves
#    focus to another element of that app, and that no access gate or crash dialog shows;
# 5. opens "System updates" through TV Home's SystemUpdatesActivity (Experience Settings),
#    D-pads into the System updates pane and through it as a TV user would (RIGHT into the
#    pane, UP to its top, DOWN to its end), and grades what was on screen on that walk
#    against the live TV OTA manifest: the page must offer the live build (this emulator is
#    not Experience UI, so every published build is newer) with a download control; a 404
#    is reported as a distinct warning ("manifest not published yet"), never as a pass.
#
# Writes results.md, screenshots (screens/), uiautomator dumps (ui/) and logcat to the
# output dir. Exit status: 1 on any failure (any crash or ANR of an Experience app fails);
# warnings fail only with EXPERIENCE_TV_STRICT=1.
#
# Environment:
#   EXPERIENCE_TV_OTA_URL   live manifest (default: the "ota" release's experience-ui-11-tv.json)
#   EXPERIENCE_TV_STRICT=1  treat warnings as failures
#   ANDROID_HOME            for aapt2 (package names of the APKs)
set -uo pipefail
APKS=${1:?usage: tv-runtime-smoke.sh <apk dir> <out dir>}
OUT=${2:?usage: tv-runtime-smoke.sh <apk dir> <out dir>}
HERE="$(cd "$(dirname "$0")" && pwd)"
OTA_URL="${EXPERIENCE_TV_OTA_URL:-https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/experience-ui-11-tv.json}"
EXPECTED_MANIFEST="experience-ui-11-tv.json"
HOME_PKG=com.experience.tvlauncher
HOME_COMP=com.experience.tvlauncher/com.experience.tvlauncher.HomeActivity
SETTINGS_PKG=com.experience.settings
# The 8 apps that must show up in the TV launcher (LEANBACK_LAUNCHER), plus TV Home.
TV_APPS=(com.experience.settings com.experience.files com.experience.gallery com.experience.notes
         com.experience.clock com.experience.calculator com.experience.converter com.experience.calendar)
mkdir -p "$OUT/screens" "$OUT/ui"
BT="$(find "${ANDROID_HOME:?set ANDROID_HOME}/build-tools" -mindepth 1 -maxdepth 1 -type d | sort -V | tail -1)"
fail=0 warn=0
row() { echo "| $1 | $2 | ${3//|/\\|} |" >> "$OUT/table.md"; }
pass_row() { row "$1" "✅ $2" "${3:-}"; }
fail_row() { row "$1" "❌ $2" "${3:-}"; fail=1; }
warn_row() { row "$1" "⚠️ $2" "${3:-}"; warn=1; }
info_row() { row "$1" "ℹ️ $2" "${3:-}"; }
ui() { python3 -I "$HERE/tv-uitool.py" "$@"; }
# jget <json file> <python expr on d>; jv <json string> <python expr on d> (empty -> {}).
jget() { python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print(eval(sys.argv[2], {}, {"d": d}))' "$@" 2>/dev/null; }
jv() { local s=${1:-}; [[ -z "$s" ]] && s='{}'
       python3 -I -c 'import json,sys; d=json.loads(sys.argv[1]); print(eval(sys.argv[2], {}, {"d": d}))' "$s" "$2" 2>/dev/null; }
shot() { adb exec-out screencap -p > "$OUT/screens/$1.png" 2>/dev/null || true; }
key() { adb shell input keyevent "$@" >/dev/null 2>&1; sleep 1.5; }

# uiautomator dump to $OUT/ui/<name>.xml; retries (it fails while the UI is not idle).
dump() {
    local f="$OUT/ui/$1.xml"
    for _ in 1 2 3 4; do
        adb shell rm -f /sdcard/ui.xml >/dev/null 2>&1
        timeout 40 adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1
        adb exec-out cat /sdcard/ui.xml > "$f" 2>/dev/null
        grep -q '</hierarchy>' "$f" && return 0
        sleep 2
    done
    return 1
}
resumed() {
    adb shell dumpsys activity activities > "$OUT/.dumpsys.txt" 2>/dev/null
    ui resumed "$OUT/.dumpsys.txt" || { adb shell dumpsys window > "$OUT/.dumpsys.txt" 2>/dev/null; ui resumed "$OUT/.dumpsys.txt"; }
}
# Was $1 alive, crash-free and ANR-free since the last logcat clear? Prints a reason if not.
health() {
    local pkg=$1 why="" crash
    [[ -z "$(adb shell pidof "$pkg" | tr -d '\r')" ]] && why="process not running"
    crash="$(adb logcat -d -b crash 2>/dev/null | grep -A12 "Process: $pkg" | head -40)"
    [[ -z "$crash" ]] && crash="$(adb logcat -d 2>/dev/null | grep -A12 "FATAL EXCEPTION" | grep -B2 -A10 "$pkg" | head -40)"
    [[ -n "$crash" ]] && { why="crashed"; echo "$crash" > "$OUT/$pkg.crash.txt"; }
    adb logcat -d 2>/dev/null | grep -q "ANR in $pkg" && why="ANR"
    echo "$why"
}
clearlog() { adb logcat -c >/dev/null 2>&1; adb logcat -b crash -c >/dev/null 2>&1 || true; }
go_home() {
    key KEYCODE_HOME; sleep 2
    [[ "$(resumed)" == "$HOME_COMP" ]] || { adb shell am start -W -n "$HOME_COMP" >/dev/null 2>&1; sleep 3; }
}

# --- device ------------------------------------------------------------------------------
adb wait-for-device
for _ in $(seq 1 180); do [[ "$(adb shell getprop sys.boot_completed | tr -d '\r')" == 1 ]] && break; sleep 2; done
adb root >/dev/null 2>&1 && adb wait-for-device || true   # not required
for _ in $(seq 1 30); do [[ "$(adb shell getprop sys.boot_completed | tr -d '\r')" == 1 ]] && break; sleep 2; done
# Keep the screen on, no screensaver (Backdrop/Daydream), setup counted as done.
adb shell svc power stayon true >/dev/null 2>&1 || true
adb shell settings put system screen_off_timeout 1800000 >/dev/null 2>&1 || true
adb shell settings put secure screensaver_enabled 0 >/dev/null 2>&1 || true
adb shell settings put secure screensaver_activate_on_sleep 0 >/dev/null 2>&1 || true
adb shell settings put secure user_setup_complete 1 >/dev/null 2>&1 || true
adb shell settings put secure tv_user_setup_complete 1 >/dev/null 2>&1 || true
adb shell settings put global device_provisioned 1 >/dev/null 2>&1 || true
adb shell input keyevent KEYCODE_WAKEUP >/dev/null 2>&1 || true
adb logcat -v threadtime -b main -b system -b crash > "$OUT/logcat-full.txt" 2>&1 &
LOGCAT_PID=$!
trap 'kill $LOGCAT_PID 2>/dev/null' EXIT   # replaced by cleanup() in step 2
FP="$(adb shell getprop ro.build.fingerprint | tr -d '\r')"
REL="$(adb shell getprop ro.build.version.release | tr -d '\r')"
SDK="$(adb shell getprop ro.build.version.sdk | tr -d '\r')"
CHAR="$(adb shell getprop ro.build.characteristics | tr -d '\r')"
ABI="$(adb shell getprop ro.product.cpu.abilist | tr -d '\r')"
SIZE="$(adb shell wm size | tr -d '\r' | sed -n 's/.*: //p' | tail -1)"
DENS="$(adb shell wm density | tr -d '\r' | sed -n 's/.*: //p' | tail -1)"
LEANBACK="$(adb shell pm list features | tr -d '\r' | grep -c 'android.software.leanback$')"
echo "device: $FP (Android $REL, SDK $SDK, $CHAR, $ABI) screen $SIZE @ $DENS dpi"
: > "$OUT/table.md"
[[ "$LEANBACK" -ge 1 ]] || fail_row "Device" "not an Android TV device" "android.software.leanback missing ($CHAR)"

# --- 1. install ----------------------------------------------------------------------------
declare -A INSTALLED=()
for apk in "$APKS"/*.apk; do
    [[ -f "$apk" ]] || continue
    pkg="$("$BT/aapt2" dump badging "$apk" 2>/dev/null | sed -n "s/^package: name='\([^']*\)'.*/\1/p")"
    [[ -n "$pkg" ]] || { fail_row "Install $(basename "$apk")" "not an APK aapt2 can read" ""; continue; }
    if out="$(adb install -r -g -t "$apk" 2>&1)"; then
        INSTALLED[$pkg]=1
    else
        fail_row "Install $(basename "$apk")" "install failed" "$(echo "$out" | tail -1)"
    fi
done
for pkg in "$HOME_PKG" "${TV_APPS[@]}"; do
    [[ -n "${INSTALLED[$pkg]:-}" ]] || fail_row "Install $pkg" "not installed" "no APK for it in $APKS, or the install failed"
done
echo "installed ${#INSTALLED[@]} apps"
# On the Experience TV GSI, Files is a preinstalled app and holds MANAGE_EXTERNAL_STORAGE
# (signature|appop|preinstalled). Installed as a user app here it does not, and Android TV
# Settings has no screen to grant it, so grant the app-op the way the app's own message says.
if [[ -n "${INSTALLED[com.experience.files]:-}" ]]; then
    if adb shell appops set com.experience.files MANAGE_EXTERNAL_STORAGE allow >/dev/null 2>&1; then
        info_row "Files: All files access" "granted with appops (stands in for the GSI's preinstalled grant)" ""
    else
        warn_row "Files: All files access" "appops set failed" "Files will show its access screen, which fails its check"
    fi
fi

# --- 2. TV Home as the default home ------------------------------------------------------------
# Installed as a user app here, TV Home's HOME priority (2) is clamped to 0, while Google's
# TV launcher is a privileged system app and keeps HOME priority 2. When the HOME matches
# differ in priority, the package manager returns the highest-priority one before it looks
# at preferred activities, so the HOME role holder is never consulted: on the stock image
# the role alone is expected to leave HOME on Google's launcher (the earlier emulator run
# logged "Package is already a role holder" for TV Home and HOME still opened Google's
# launcher). The role-only attempt is kept so a stock image without a higher-priority
# launcher passes without disabling anything. Android 11's `cmd role` has
# add-role-holder / remove-role-holder / clear-role-holders only (no get-role-holders), so
# the holder is read back from `dumpsys role`.
# If HOME still opens another launcher, the competing launchers are disabled for this test
# with `pm disable-user` and the role is assigned again. That stands in for the Experience
# TV GSI, which removes the stock launchers from the image (scripts/gsi/tvlib.py REMOVED:
# TVLauncherNoGMS = com.google.android.tvlauncher, TvSampleLeanbackLauncher); setup-flow
# HOME activities and the platform FallbackHome are left alone (tvlib.py
# SETUP_HOME_PACKAGES / FALLBACK_HOME). They are put back to their default enabled state
# (pm default-state) when the script exits.
# Either way the check passes only if the HOME key opens TV Home and dumpsys role names
# TV Home as the HOME role holder.
HOME_ROLE=android.app.role.HOME
KEEP_HOME_PKGS=" $HOME_PKG org.lineageos.setupwizard com.google.android.tungsten.setupwraith com.android.tv.provision com.android.tv.settings com.android.settings "
DISABLED_LAUNCHERS=()
# shellcheck disable=SC2329  # invoked by the EXIT trap
cleanup() {
    kill "$LOGCAT_PID" 2>/dev/null
    for p in "${DISABLED_LAUNCHERS[@]}"; do
        adb shell pm default-state --user 0 "$p" >/dev/null 2>&1 || adb shell pm enable --user 0 "$p" >/dev/null 2>&1
    done
}
trap cleanup EXIT
assign_home() { # <step label>; sets $holders, logs to role.txt
    {
        echo "## $1"
        echo "\$ cmd role add-role-holder $HOME_ROLE $HOME_PKG 0"
        adb shell cmd role add-role-holder "$HOME_ROLE" "$HOME_PKG" 0 2>&1; echo "(exit status $?)"
    } >> "$OUT/role.txt"
    sleep 3
    adb shell dumpsys role > "$OUT/role-dumpsys.txt" 2>&1
    if holders="$(ui roleholders "$OUT/role-dumpsys.txt" "$HOME_ROLE" | tr '\n' ' ')"; then
        holders="${holders% }"; holders_known=1
    else
        holders=""; holders_known=0
    fi
    {
        echo "HOME role holders (dumpsys role): ${holders:-none}$([[ $holders_known -eq 0 ]] && echo " ($HOME_ROLE not found in dumpsys role)")"
        echo "HOME resolves to: $(adb shell cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.HOME 2>&1 | tr -d '\r' | tail -1)"
    } >> "$OUT/role.txt"
}
press_home() { key KEYCODE_HOME; sleep 4; top="$(resumed)"; }
holder_ok() { [[ " $holders " == *" $HOME_PKG "* ]]; }
clearlog
: > "$OUT/role.txt"
assign_home "HOME role only"
press_home
how="cmd role add-role-holder"
if [[ "$top" != "$HOME_COMP" ]] || ! holder_ok; then
    info_row "HOME role alone" "did not make TV Home the default home (expected on the stock image: a higher-priority system launcher wins before the role holder)" \
        "HOME opened ${top:-nothing}; HOME role holders (dumpsys role): ${holders:-none}"
    adb shell cmd package query-activities --brief -a android.intent.action.MAIN -c android.intent.category.HOME \
        > "$OUT/home-activities.txt" 2>&1
    # Google's TV launcher (the GSI's TVLauncherNoGMS) by name too, in case the query
    # output cannot be parsed.
    adb shell pm list packages -e com.google.android.tvlauncher 2>/dev/null | tr -d '\r' \
        | sed -n 's/^package:\(com\.google\.android\.tvlauncher\)$/\1\/MainActivity/p' >> "$OUT/home-activities.txt"
    while read -r p; do
        [[ -z "$p" || "$KEEP_HOME_PKGS" == *" $p "* ]] && continue
        if adb shell pm disable-user --user 0 "$p" < /dev/null >> "$OUT/role.txt" 2>&1; then DISABLED_LAUNCHERS+=("$p"); fi
    done < <(grep -oE '[A-Za-z0-9_.]+/[A-Za-z0-9_.$]+' "$OUT/home-activities.txt" | cut -d/ -f1 | sort -u)
    echo "disabled for the test: ${DISABLED_LAUNCHERS[*]:-nothing}" >> "$OUT/role.txt"
    assign_home "after disabling the competing launchers: ${DISABLED_LAUNCHERS[*]:-none found}"
    press_home
    how="cmd role add-role-holder, with ${DISABLED_LAUNCHERS[*]:-no other launcher} disabled (pm disable-user; stands in for the TV GSI, which removes the stock launchers)"
fi
shot 01_home
if [[ "$top" == "$HOME_COMP" ]] && holder_ok; then
    pass_row "TV Home is the default home" "HOME opens Experience TV Home; TV Home holds the HOME role" "via $how; HOME role holders (dumpsys role): $holders"
else
    why="HOME opened ${top:-nothing}"
    [[ "$top" == "$HOME_COMP" ]] && why="HOME opens TV Home, but TV Home does not hold the HOME role"
    fail_row "TV Home is the default home" "$why" "via $how; HOME role holders (dumpsys role): ${holders:-none}; see role.txt, role-dumpsys.txt"
    adb shell am start -W -n "$HOME_COMP" >/dev/null 2>&1; sleep 4   # continue the home checks
fi

# --- 3. home rendered ----------------------------------------------------------------------
sleep 2
if dump home && res="$(ui home "$OUT/ui/home.xml")"; then
    pass_row "Home renders" "rows and cards present, focus on a card" \
        "rows: $(jv "$res" '",".join(d["rows"])'); cards on screen: $(jv "$res" 'len(d["apps"])'); focus: $(jv "$res" 'd["focused"]["tag"]')"
else
    fail_row "Home renders" "not rendered as expected" "$(jv "${res:-}" '"; ".join(d.get("problems",[])) or d.get("error","") or "uiautomator dump failed"')"
fi
why="$(health "$HOME_PKG")"; [[ -n "$why" ]] && fail_row "TV Home process" "$why" "see $HOME_PKG.crash.txt"

# --- 4. D-pad -------------------------------------------------------------------------------
# Focus must change after every key and stay on a card or top-bar control. The sequence
# adapts to the layout: DOWN may stay put only on the last row (then no UP back).
moves=() n=0 dpad_ok=1
ui focus "$OUT/ui/home.xml" > "$OUT/ui/focus0.json" || true
step() { # <keycode> <expect prefix or ""> ; sets $last_json
    local k=$1 expect=$2 prev="$OUT/ui/focus$n.json"
    n=$((n + 1))
    key "$k"
    if ! dump "dpad$n"; then moves+=("$k: dump failed"); dpad_ok=0; return 1; fi
    ui focus "$OUT/ui/dpad$n.xml" > "$OUT/ui/focus$n.json"
    local r; r="$(ui moved "$prev" "$OUT/ui/focus$n.json" "$k" "$OUT/ui/dpad$n.xml")"; local rc=$?
    local tag; tag="$(jget "$OUT/ui/focus$n.json" 'd.get("tag")')"
    moves+=("${k#KEYCODE_DPAD_}→${tag#tv_}")
    if [[ $rc -ne 0 ]]; then moves[-1]+=" ($(jv "$r" 'd["why"]'))"; dpad_ok=0; return 1; fi
    if [[ -n "$expect" && "$tag" != "$expect"* ]]; then moves[-1]+=" (expected $expect*)"; dpad_ok=0; return 1; fi
    grep -q '"last_row": true' <<<"$r" && return 2
    return 0
}
start_tag="$(jget "$OUT/ui/focus0.json" 'd.get("tag")')"
if [[ "$start_tag" != tv_app_* ]]; then
    fail_row "D-pad focus" "no card focused on Home" "focused: ${start_tag:-nothing}"
else
    step KEYCODE_DPAD_RIGHT tv_app_
    step KEYCODE_DPAD_RIGHT tv_app_
    step KEYCODE_DPAD_DOWN tv_app_; rc=$?
    [[ $rc -eq 0 ]] && step KEYCODE_DPAD_UP tv_app_
    step KEYCODE_DPAD_UP tv_topbar_   # top bar reachable
    step KEYCODE_DPAD_DOWN tv_app_    # and back to the cards
    shot 02_dpad
    if [[ $dpad_ok -eq 1 ]]; then pass_row "D-pad focus" "focus moved after every key" "${start_tag#tv_} · ${moves[*]}"
    else fail_row "D-pad focus" "focus did not move as expected" "${start_tag#tv_} · ${moves[*]}"; fi
fi

# Card menu: long-press centre, then the MENU key; BACK closes it.
menu_check() { # <name> <keyevent args...>
    local name=$1; shift
    adb shell input keyevent "$@" >/dev/null 2>&1; sleep 2
    local r=""
    if dump "menu_$name" && r="$(ui menu "$OUT/ui/menu_$name.xml")"; then
        shot "03_menu_$name"
        key KEYCODE_BACK
        local closed=""
        dump "menu_${name}_closed" && closed="$(jv "$(ui menu "$OUT/ui/menu_${name}_closed.xml")" 'd.get("open")')"
        if [[ "$closed" == False ]]; then
            pass_row "Card menu ($name)" "menu with Move and Hide; BACK closes it" "items: $(jv "$r" '",".join(d["items"])')"
        else
            fail_row "Card menu ($name)" "BACK did not close the menu" "menu open after BACK: ${closed:-dump failed}"
        fi
    else
        shot "03_menu_$name"
        fail_row "Card menu ($name)" "menu with Move and Hide not shown" "$(echo "$r" | head -c 200)"
    fi
}
if [[ "$(jget "$OUT/ui/focus$n.json" 'd.get("tag")')" == tv_app_* ]]; then
    menu_check longpress --longpress KEYCODE_DPAD_CENTER
    menu_check menukey KEYCODE_MENU
else
    fail_row "Card menu" "not tested" "no card focused"
fi

# Selecting a card opens that app.
dump select >/dev/null; ui focus "$OUT/ui/select.xml" > "$OUT/ui/select.json"
sel="$(jget "$OUT/ui/select.json" 'd.get("tag")')"
if [[ "$sel" == tv_app_* ]]; then
    want="${sel#tv_app_}"
    clearlog
    key KEYCODE_DPAD_CENTER; sleep 5
    got="$(resumed)"; shot 04_card_opened
    if [[ "${got%%/*}" == "$want" ]]; then pass_row "Open a card (centre)" "opened $want" "$got"
    else fail_row "Open a card (centre)" "expected $want, resumed ${got:-nothing}" ""; fi
    why="$(health "$HOME_PKG" | grep -v 'process not running')"; [[ -n "$why" ]] && fail_row "TV Home while opening a card" "$why" ""
    adb shell am force-stop "$want" >/dev/null 2>&1
else
    fail_row "Open a card (centre)" "no card focused" "focused: ${sel:-nothing}"
fi

# HOME on Home scrolls back and focuses the first card. Only meaningful if focus left the
# first card before HOME: checked, otherwise the check is reported as not tested.
go_home
key KEYCODE_DPAD_RIGHT; key KEYCODE_DPAD_RIGHT
if ! dump home_moved; then
    warn_row "HOME on Home" "not tested" "uiautomator dump before HOME failed"
elif ui firstcard "$OUT/ui/home_moved.xml" >/dev/null; then
    warn_row "HOME on Home" "not tested" "RIGHT x2 did not move focus off the first card, so HOME would pass without doing anything"
else
    r=""
    key KEYCODE_HOME; sleep 2
    after_home="$(resumed)"
    if [[ "$after_home" != "$HOME_COMP" ]]; then
        # Not a focus problem: HOME left TV Home (reported by "TV Home is the default home").
        fail_row "HOME on Home" "HOME did not keep TV Home in front" "HOME opened ${after_home:-nothing}, so focus on the first card could not be checked"
    elif dump home_again && r="$(ui firstcard "$OUT/ui/home_again.xml")"; then
        pass_row "HOME on Home" "focus back on the first card" "before HOME: $(jget <(ui focus "$OUT/ui/home_moved.xml") 'd.get("tag")'); after: $(jv "$r" 'd["focused"]')"
    else
        fail_row "HOME on Home" "focus not on the first card" "$(jv "${r:-}" 'd.get("why","") or "uiautomator dump failed"')"
    fi
fi
shot 05_home_again

# --- 5. every TV app via LEANBACK_LAUNCHER ----------------------------------------------
for pkg in "${TV_APPS[@]}"; do
    [[ -n "${INSTALLED[$pkg]:-}" ]] || continue
    name="${pkg##*.}"
    clearlog
    m="$(adb shell monkey -p "$pkg" -c android.intent.category.LEANBACK_LAUNCHER 1 2>&1 | tr -d '\r')"
    if grep -q 'No activities found' <<<"$m" || ! grep -q 'Events injected: 1' <<<"$m"; then
        fail_row "$name (LEANBACK_LAUNCHER)" "no TV launcher entry" "$(tail -1 <<<"$m")"
        continue
    fi
    sleep 7
    why="$(health "$pkg")"
    got="$(resumed)"
    if [[ -n "$why" ]]; then
        shot "10_$name"
        fail_row "$name (LEANBACK_LAUNCHER)" "$why" "see $pkg.crash.txt / logcat-full.txt"
    elif [[ "${got%%/*}" != "$pkg" ]]; then
        shot "10_$name"
        fail_row "$name (LEANBACK_LAUNCHER)" "not in front after 7 s" "resumed: ${got:-nothing}"
    elif ! dump "app_${name}_0"; then
        fail_row "$name (LEANBACK_LAUNCHER)" "uiautomator dump failed" ""
    else
        # Focus must move to another element of the app: DOWN first, other directions if
        # DOWN has nowhere to go on this screen. Every attempt is compared with the start.
        f="" moved_by="" tried=()
        for k in KEYCODE_DPAD_DOWN KEYCODE_DPAD_RIGHT KEYCODE_DPAD_UP KEYCODE_DPAD_LEFT; do
            key "$k"
            d="${k#KEYCODE_DPAD_}"; tried+=("$d")
            dump "app_${name}_$d" || { f='{"why": "uiautomator dump failed", "retry": false}'; break; }
            if f="$(ui appfocus "$OUT/ui/app_${name}_0.xml" "$OUT/ui/app_${name}_$d.xml" "$pkg")"; then moved_by=$d; break; fi
            [[ "$(jv "$f" 'd.get("retry")')" == True ]] || break
        done
        shot "10_$name"
        if [[ -n "$moved_by" ]]; then
            pass_row "$name (LEANBACK_LAUNCHER)" "running after 7 s; D-pad moves focus within the app" \
                "$moved_by: $(jv "$f" 'd.get("why")'); no access gate or crash dialog"
        else
            fail_row "$name (LEANBACK_LAUNCHER)" "D-pad check failed" "tried ${tried[*]}: $(jv "$f" 'd.get("why")'); screen 10_$name.png"
        fi
    fi
    why="$(health "$pkg")"; [[ -n "$why" && "$why" != "process not running" ]] && fail_row "$name after the D-pad keys" "$why" ""
    key KEYCODE_BACK
    adb shell am force-stop "$pkg" >/dev/null 2>&1
done
go_home

# --- 6. System updates (TV Home's trampoline -> Experience Settings) ------------------------
clearlog
adb shell am start -W -n "$HOME_PKG/.SystemUpdatesActivity" > "$OUT/updates-start.txt" 2>&1
landed=""
# Wait for the check to finish (a result anywhere on the first screen, or the updater's
# result line in the log), at most 40 s.
for _ in $(seq 1 20); do
    sleep 2
    landed="$(resumed)"
    dump updates >/dev/null || continue
    if ui text "$OUT/ui/updates.xml" | grep -qE "Update available|up to date|Couldn.t check"; then break; fi
    adb logcat -d 2>/dev/null | grep -qE 'ExperienceUpdater *: *result ' && break
done
shot 20_system_updates
# The user's walk: the TV two-pane layout has the Settings list on the left and the System
# updates pane on the right. RIGHT moves focus into the pane (the first key may only give
# focus to the window), UP goes back to the top of the pane, DOWN scrolls through it to its
# end. Every screen is dumped and the grade reads them all; CENTER is never pressed (it
# would start the download). updates-walk.txt records where focus went.
walk=("$OUT/ui/updates.xml") w=0 prev_focus="" focus_key="" in_pane=0
: > "$OUT/updates-walk.txt"
# walk_key <keycode>: press it, dump the screen into the walk, set $focus_key; exit status 0
# if focus is inside the System updates pane, 1 if not, 2 if the dump failed. (Called
# directly, not in $(...), so that walk+=() reaches this shell.)
walk_key() {
    local f r rc
    w=$((w + 1)); f="updates_w$w"
    key "$1"
    dump "$f" || { echo "${1#KEYCODE_DPAD_}: uiautomator dump failed" >> "$OUT/updates-walk.txt"; focus_key=""; return 2; }
    walk+=("$OUT/ui/$f.xml")
    r="$(ui updfocus "$OUT/ui/$f.xml")"; rc=$?
    focus_key="$(jv "$r" 'd.get("key")')"
    echo "${1#KEYCODE_DPAD_} -> $(jv "$r" 'd.get("label") or d.get("key") or "nothing focused"') (in pane: $(jv "$r" 'd.get("in_pane")'))" >> "$OUT/updates-walk.txt"
    return $rc
}
if [[ "${landed%%/*}" == "$SETTINGS_PKG" ]]; then
    for _ in 1 2 3; do
        if walk_key KEYCODE_DPAD_RIGHT; then in_pane=1; break; fi
    done
    if [[ $in_pane -eq 1 ]]; then
        # Up to the top of the pane; stop when focus stops moving or leaves the pane.
        prev_focus="$focus_key"
        for _ in 1 2 3 4 5 6; do
            walk_key KEYCODE_DPAD_UP || { walk_key KEYCODE_DPAD_RIGHT; break; }
            [[ "$focus_key" == "$prev_focus" ]] && break; prev_focus="$focus_key"
        done
        shot 21_system_updates_top
        prev_focus="$focus_key"
        # Down through the pane to its end.
        for _ in $(seq 1 14); do
            walk_key KEYCODE_DPAD_DOWN || break
            [[ "$focus_key" == "$prev_focus" ]] && break; prev_focus="$focus_key"
        done
        shot 22_system_updates_end
    else
        echo "focus did not reach the System updates pane after RIGHT x3" >> "$OUT/updates-walk.txt"
    fi
fi
adb logcat -d > "$OUT/updates-logcat.txt" 2>/dev/null
code="$(curl -sS -L --retry 3 -o "$OUT/live-manifest.json" -w '%{http_code}' "$OTA_URL" 2>/dev/null || echo 000)"
why="$(health "$SETTINGS_PKG")"
if [[ -n "$why" ]]; then
    fail_row "System updates" "$why" "see $SETTINGS_PKG.crash.txt"
elif [[ "${landed%%/*}" != "$SETTINGS_PKG" ]]; then
    fail_row "System updates" "did not open Experience Settings" "resumed: ${landed:-nothing}"
else
    r="$(ui updates "$OUT/updates-logcat.txt" "$code" "$OUT/live-manifest.json" "$EXPECTED_MANIFEST" "${walk[@]}")"
    res="$(jv "$r" 'd.get("result")')"; detail="$(jv "$r" 'd.get("why")')"
    echo "$r" > "$OUT/updates-grade.json"
    case "$res" in
        pass) pass_row "System updates (live TV OTA manifest)" "manifest fetched and parsed" "source $EXPECTED_MANIFEST; $detail";;
        warn) warn_row "System updates (live TV OTA manifest)" "tv manifest not published yet" "source $EXPECTED_MANIFEST; $detail";;
        *)    fail_row "System updates (live TV OTA manifest)" "failed" "${detail:-$(echo "$r" | head -c 200)}";;
    esac
fi
adb shell am force-stop "$SETTINGS_PKG" >/dev/null 2>&1
# Information only: user-app filter priorities are clamped on this emulator, so this does
# not show the order on the Experience TV GSI (checked statically by verify-tv-system-image.py).
adb shell cmd package query-activities --brief -a android.settings.SYSTEM_UPDATE_SETTINGS > "$OUT/system-update-handlers.txt" 2>&1
info_row "SYSTEM_UPDATE_SETTINGS handlers" "information only" "$(grep -oE '[A-Za-z0-9_.]+/[A-Za-z0-9_.$]+' "$OUT/system-update-handlers.txt" | tr '\n' ' ')"

# --- 7. whole run: any crash or ANR of an Experience app fails --------------------------------
go_home
sleep 2
kill "$LOGCAT_PID" 2>/dev/null; wait "$LOGCAT_PID" 2>/dev/null
crashes="$(grep -E 'FATAL EXCEPTION|Process: com\.experience\.' "$OUT/logcat-full.txt" | grep -oE 'Process: com\.experience\.[A-Za-z0-9_.]+' | sort | uniq -c | tr '\n' ' ')"
anrs="$(grep -oE 'ANR in com\.experience\.[A-Za-z0-9_.]+' "$OUT/logcat-full.txt" | sort | uniq -c | tr '\n' ' ')"
if [[ -n "$crashes$anrs" ]]; then
    fail_row "Whole run: crashes / ANRs" "found" "${crashes}${anrs}(logcat-full.txt)"
else
    pass_row "Whole run: crashes / ANRs" "none" "no FATAL EXCEPTION or ANR in com.experience.* in the full logcat"
fi
grep -E 'com\.experience\.|AndroidRuntime|ActivityManager: ANR|ExperienceUpdater' "$OUT/logcat-full.txt" > "$OUT/logcat-experience.txt" 2>/dev/null || true

# --- results --------------------------------------------------------------------------
if [[ $fail -ne 0 ]]; then verdict="❌ FAILED"
elif [[ $warn -ne 0 ]]; then verdict="⚠️ PASSED WITH WARNINGS"
else verdict="✅ PASSED"; fi
{
    echo "# Experience UI for Android TV: runtime smoke test"
    echo
    echo "**$verdict**"
    echo
    echo "> **What this covers.** The stock Google Android TV emulator (x86, API $SDK) with the"
    echo "> Experience TV apps installed as *user apps*. This is **not** the Experience UI TV GSI:"
    echo "> the GSI is arm32 (binder64) and cannot boot on an x86 emulator, so its HOME and"
    echo "> System-update priorities, priv-app permissions and overlays are only checked statically"
    echo "> (scripts/rom/verify-tv-system-image.py). Nothing was booted on TV hardware. Screens are"
    echo "> checked through the accessibility tree (uiautomator); no screen pixels were checked,"
    echo "> the screenshots are for people to look at."
    echo
    echo "Device: \`$FP\` (Android $REL, SDK $SDK, characteristics \`$CHAR\`, ABIs \`$ABI\`, $SIZE @ $DENS dpi)"
    echo
    echo "| Check | Result | Detail |"
    echo "|---|---|---|"
    cat "$OUT/table.md"
} > "$OUT/results.md"
rm -f "$OUT/table.md" "$OUT/.dumpsys.txt"
echo; cat "$OUT/results.md"
[[ -n "${GITHUB_STEP_SUMMARY:-}" ]] && cat "$OUT/results.md" >> "$GITHUB_STEP_SUMMARY"
[[ $fail -ne 0 ]] && exit 1
[[ $warn -ne 0 && "${EXPERIENCE_TV_STRICT:-0}" == 1 ]] && exit 1
exit 0
