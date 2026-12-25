# altura-shell: the Altura OS desktop

The Altura OS desktop is labwc (a wlroots Wayland compositor from Debian) plus our own shell,
`altura-shell`, written in Python 3 with GTK 4 and gtk4-layer-shell, in the Experience UI design language
(frosted glass panels, rounded shapes, soft gradients, dark by default).

## What is in it

| Part | What it does |
|------|--------------|
| Taskbar | Start button (Altura OS mark), search pill, pinned apps, open windows with running indicator (click: activate or minimise; several windows: pick one; middle click: new instance; right click: pin/unpin, close), tray with network, volume and battery (battery only if the PC has one), clock with calendar, notifications count. Its background is a blurred copy of the wallpaper strip behind it (labwc cannot blur, but the taskbar reserves its area, so only wallpaper is ever behind it). |
| Start menu | Pinned grid, all apps (from `.desktop` files in the XDG dirs, honouring `NoDisplay`, `Hidden`, `OnlyShowIn`, `NotShowIn`, `TryExec`), search with ranking (exact > prefix > word/camelCase prefix > program name > generic name/keywords > substring > comment > fuzzy; frequently launched apps get a small boost), user and power menu (Lock, Sleep, Restart, Shut down, Sign out; no root needed). |
| Quick settings | Split Wi-Fi and Bluetooth tiles: the tile switches the radio, its arrow opens the list of networks or devices inside the flyout (connect, password asked inline and again after a wrong password, hidden network, disconnect; Bluetooth pair/connect/disconnect). Dark mode, tablet mode, do not disturb, volume (wpctl), brightness (brightnessctl, only with a backlight). Wi-Fi goes through NetworkManager's `nmcli` (`netctl.py`), Bluetooth through one-shot `bluetoothctl` commands (`btctl.py`); both run in threads. Wi-Fi passwords are given to `nmcli connection up ... passwd-file` through a 0600 file in `$XDG_RUNTIME_DIR` that is deleted right after, never on a command line. |
| Notifications | Our own `org.freedesktop.Notifications` server: toasts, notification centre, count badge. |
| Desktop | Icons for Home, Settings and `.desktop` files in `~/Desktop`; right click: wallpaper, display, terminal. The wallpaper itself is drawn by swaybg. |
| Tablet layout | Bigger touch targets, full-screen Start menu, on-screen keyboard button (wvkbd). `auto` turns it on when a touchscreen is present and no keyboard is connected (from `/proc/bus/input/devices`). |
| Altura OS Settings | The system settings app: Display, Sound, Notifications, Power & battery, Storage, Network & internet, Bluetooth, Devices, Personalization (with the boot animation logo), Apps, Accounts, Time & language, Accessibility, Update & security, About. See "Altura OS Settings" below. |
| `altura-run-windows-app` | Opens `.exe`, `.msi`, `.bat`, `.com` with Wine in a per-user prefix (`~/.local/share/altura/wine/default`); the first run creates it behind a progress dialog. Wine runs many but not all Windows programs; anti-cheat games do not run. |
| `altura-install-android-app` | Installs an `.apk` into Waydroid. If Waydroid is not initialised it first explains that the Android container images (LineageOS-based, about 1 GB) will be downloaded and asks; only then runs `pkexec waydroid init`. Nothing is downloaded without that confirmation. Altura OS itself is not Android. |

Keyboard: Super alone opens/closes Start (labwc `onRelease`), Super+E files, Super+D show desktop,
Super+A quick settings, Super+N notifications, Super+I settings, Super+L lock, Super+Left/Right snap,
Super+Up maximise, Super+Down restore/minimise, Alt+Tab / Alt+Shift+Tab switch windows, Print / Shift+Print
screenshots to `~/Pictures`, media and brightness keys.

## Phone layout

`altura-shell --layout=phone` (or `ALTURA_SHELL_LAYOUT=phone`, or `"layout": "phone"` in shell.json; the
command line wins over the environment, the environment over the setting, and `"auto"`, the default, means
desktop) turns the shell into a touch layout for small portrait screens. The desktop layout is unchanged.
The code is generic (`layout.py`, `ui/phone.py`, `boottargets.py`); nothing in it is specific to one device.

| Part | What it does |
|------|--------------|
| Status bar | Top layer surface, 32 logical pixels, exclusive zone: time, notification count, network, volume, battery. A tap or a swipe down opens the quick sheet. If `/run/altura/banner` exists (another component may write it; `ALTURA_BANNER_FILE` overrides the path), its first line is shown under the bar on an amber strip. |
| Quick sheet | The quick settings (Wi-Fi and Bluetooth lists, dark mode, do not disturb, volume, brightness, battery) full width, with the notification list under them. |
| Home | The Start menu in tablet mode with 4 columns on the background layer (below app windows), with the wallpaper drawn by the shell itself (no swaybg needed). |
| Navigation bar | Bottom layer surface, 48 logical pixels, exclusive zone: open apps (switcher), Home (minimises every app window through foreign-toplevel and shows the home grid), keyboard. |
| Switcher | Full-screen cards for the open windows (foreign-toplevel): tap to switch, close button to close, "Close all". |
| Keyboard | `"osk": "auto"` uses squeekboard when it is installed (it shows itself when a text field gets focus; the keyboard button calls its `sm.puri.OSK0` D-Bus `SetVisible`; the shell starts it only if nobody owns that name), otherwise wvkbd as in the desktop's tablet layout. `"squeekboard"` or `"wvkbd"` choose one (the other is used if the chosen one is missing). |
| Power sheet | The power button on the home screen: Power off, Restart, and one entry per `/usr/share/altura/boot-targets.d/*.json` file (`{"id", "label", "command": [...], "confirm"}`; `command[0]` must be an absolute path; the command runs without a shell; a non-zero exit shows the last line of its stderr). Every entry asks first. There is no "restart into recovery" entry, and boot targets whose id or label mention recovery are refused. |

Audio in both layouts: `controls.audio_backend()` picks `wpctl` when wpctl is installed and a PipeWire socket
exists, else `pactl` (PulseAudio or pipewire-pulse), else none; the tray, quick settings and Settings > Sound
work with either. Brightness: when there is no backlight-class device, the first LED-class device whose name
contains `backlight` is used (`brightnessctl --class=leds --device=NAME`). Settings > About names the compositor
from `ALTURA_COMPOSITOR`, else from `XDG_CURRENT_DESKTOP`.

When the status bar is mapped, the shell writes `$XDG_RUNTIME_DIR/altura-shell.ready` (as the desktop taskbar
does) and `$XDG_RUNTIME_DIR/altura-shell.layout` containing `phone` (`desktop` in the desktop layout).
`altura-shellctl toggle-start`, `show-start` and `show-desktop` go to the home screen in the phone layout,
`toggle-notifications` opens the quick sheet.

## Altura OS Settings

`altura-settings` (`settings_app.py`) is one window: a searchable sidebar (sections System, Connections,
Personal, Updates & info) and one page per entry. Each page is `ui/settings_<module>.py` exposing
`build_page(win) -> Gtk.Widget`; pages are imported lazily, so a page that fails to import or build shows
a "not available" placeholder instead of breaking the app. `ui/settings_network.py` and
`ui/settings_bluetooth.py` belong to the network component. The page registry, keywords and the old
1.0 page names (`personalise`, `tablet`, ...) live in `sysconf/pages.py`; `--page=NAME` (or `--page NAME`)
accepts both. Search matches page titles, keywords and, once the pages have been built in the background,
the titles of their rows. Everything slow runs in a thread; every external command goes through
`sysconf.Runner` so the logic (`altura_shell/sysconf/*`, no GTK) is unit-tested with fakes
(`tests/altura/test_shell_settings.py`).

| Page | What it does and with what |
|------|----------------------------|
| Display | Per screen: resolution, refresh rate, scale, orientation (wlr-randr); applied at once with a 15 s "Keep these display settings?" countdown that reverts. Kept scale goes to `display_scales` in shell.json, mode/orientation to `~/.config/altura/settings.json`. Brightness (brightnessctl, backlight only). Night light (wlsunset, fixed evening/morning schedule). |
| Sound | Output and input device, volume, mute (wpctl / WirePlumber); volume mixer (pavucontrol). |
| Notifications | Do not disturb. Our notification server has no per-app filter, so there is no per-app list (said on the page). |
| Power & battery | Batteries from `/sys/class/power_supply` (percent, state, time left). Lock / screen off (wlopm) / sleep timeouts: settings.json, applied by restarting swayidle. Power button and lid actions: logind drop-in through the helper (applies after the next restart). |
| Storage | `shutil.disk_usage` of `/` and home (if separate); opens Disks, the home folder, Trash. |
| Devices | Mouse & touchpad: tap to click, natural scrolling, pointer speed in the `<libinput>` section of `~/.config/labwc/rc.xml` (created from `/etc/xdg/labwc/rc.xml` so key bindings are kept), then `labwc --reconfigure`. Keyboard layout (searchable list from xkb's evdev.lst, written to `/etc/default/keyboard` by the helper; next sign-in). Printers (system-config-printer, else CUPS at localhost:631). Tablet & touch. |
| Personalization | Wallpaper, dark mode, accent, tablet layout, 24-hour clock, reset pinned apps, and **Boot animation**: which logo the splash used at the last start (`/run/altura/brand.json`: `logo_source` user/bgrt/name/mark, `reason`, `firmware` uefi/bios, `vendor`, `product`; missing keys are handled) explained in plain words, "Use a picture..." (`pkexec /usr/libexec/altura/altura-set-boot-logo FILE`) and "Use the PC's logo or name" (`... --reset`); the helper's stderr is shown on failure. |
| Apps | Default apps (xdg-mime: browser, mail, files, music, videos, pictures), startup apps (`~/.config/autostart`, `Hidden=true` copies), Windows apps (Wine status, winecfg, remove the prefix after a confirmation), Android apps (Waydroid, with the 1 GB download confirmation), Flathub, installed apps (Flatpak apps: Uninstall; others: open Software). |
| Accounts | Full name (accountsservice D-Bus `SetRealName`, else the helper's `chfn`), password (`passwd` driven through a pseudo-terminal; passwords never go on a command line or into the environment), automatic sign-in (greetd `[initial_session]` through the helper). |
| Time & language | Time zone (searchable `timedatectl list-timezones`, `timedatectl set-timezone` via polkit), automatic time (`timedatectl set-ntp`), 24-hour clock, language (`/usr/share/i18n/SUPPORTED` UTF-8 locales; helper runs locale-gen if needed and writes `/etc/default/locale`; next sign-in). |
| Accessibility | Text size, pointer size, high contrast, animations (gsettings), on-screen keyboard (wvkbd-mobintl). |
| Update & security | Check (pkcon refresh + get-updates) and install (pkcon update) with progress, else Software; last update from `/var/log/apt/history.log`; Secure Boot state from efivars. |
| About | Device name (rename through the helper), maker/model from `/sys/class/dmi/id`, CPU, RAM, GPU (lspci), internal disks (lsblk), firmware mode, boot logo source, Wi-Fi adapter and driver (`netctl.NetCtl().hardware()`), version, kernel; "Copy" puts all of it on the clipboard. |

Privileged changes go through **`/usr/libexec/altura/altura-settings-helper`** (source `bin/altura-settings-helper`,
a `/bin/sh` wrapper that runs `python3 -I` on `altura_shell/sysconf/helper.py` from `/usr/lib/altura-shell`
only), started with `pkexec` under the polkit action `os.altura.settings.helper`
(`data/polkit/os.altura.settings.policy`, admin authentication, kept for a few minutes). It accepts only:
`set-autologin on USER|off`, `set-hostname NAME`, `set-keyboard LAYOUT [VARIANT]`, `set-locale LOCALE`,
`set-logind lid|lid-ac|power suspend|hibernate|poweroff|lock|ignore`, `set-realname NAME` (only for the
user who ran pkexec). Every argument is checked against strict patterns and against the system's own lists
(users with uid 1000-59999, xkb layouts, SUPPORTED locales) before anything is written; files are replaced
atomically.

`altura-settings --session-helpers` (re)starts swayidle with the idle settings and wlsunset for night light
and applies saved display modes; Settings runs the same code when those settings change. It is meant to be
started from `altura-session-start` at sign-in in place of the fixed swayidle line.

## Contract with the rest of Altura OS

* `make install DESTDIR=<rootfs>` installs everything (paths below). `make check` runs the offline tests in
  `tests/altura/test_shell*.py`. `deps.txt` lists the Debian trixie packages needed at runtime.
* When the taskbar is mapped the shell writes `$XDG_RUNTIME_DIR/altura-shell.ready` containing the shell
  version (`1.0`).
* Session: `/usr/share/wayland-sessions/altura.desktop` runs `altura-session` (sets `XDG_CURRENT_DESKTOP`,
  execs `labwc`). labwc reads `/etc/xdg/labwc/{rc.xml,menu.xml,autostart,environment}`; `autostart` runs
  `altura-session-start`, which applies appearance and display scale, starts swaybg, the polkit agent
  (lxpolkit), swayidle, and keeps `altura-shell` running (restarted after a crash, at most 5 times a minute).
* After installing, the image build must run `glib-compile-schemas /usr/share/glib-2.0/schemas` (for
  `90_altura.gschema.override`: dark mode, accent, Papirus icons, Inter font). The shell also applies these
  with gsettings at every sign-in.
* `altura-shellctl` controls the running shell over `$XDG_RUNTIME_DIR/altura-shell-<WAYLAND_DISPLAY>.sock`
  (`toggle-start`, `show-desktop`, `show-wifi`, `show-bluetooth`, `ping`, ...) and the session (`wallpaper [PATH]`, `apply-appearance`,
  `apply-display`, `power ACTION`).

Installed layout:

    /usr/bin/altura-shell, altura-shellctl, altura-settings, altura-run-windows-app,
             altura-install-android-app, altura-open-files, altura-session, altura-session-start
    /usr/lib/altura-shell/altura_shell/**            Python package
    /usr/libexec/altura/altura-settings-helper        Settings' privileged helper (pkexec)
    /usr/share/polkit-1/actions/os.altura.settings.policy
    /usr/share/applications/altura-settings.desktop, altura-run-windows-app.desktop,
                            altura-install-android-app.desktop
    /usr/share/altura/shell/defaults.json             pinned apps and defaults (users: ~/.config/altura/shell.json,
                                                      admins: /etc/altura/shell.json)
    /usr/share/altura/wallpapers/*.jpg                original glass wallpapers (3 designs x 3 sizes)
    /usr/share/altura/swaylock.conf, protocols/, branding/, VERSION (copied from altura/VERSION if present)
    /usr/share/icons/hicolor/{64,128,256,512}/apps/altura.png, scalable/apps/altura.svg
    /usr/share/themes/Altura/labwc/themerc            window theme
    /usr/share/wayland-sessions/altura.desktop, /usr/share/xdg-desktop-portal/altura-portals.conf
    /usr/share/glib-2.0/schemas/90_altura.gschema.override
    /etc/xdg/labwc/*, /etc/xdg/gtk-3.0/settings.ini, /etc/xdg/gtk-4.0/settings.ini, /etc/xdg/altura-mimeapps.list

## How the pieces work

* GTK 4 layer-shell surfaces: taskbar (top layer, exclusive zone), desktop (bottom layer), Start menu and
  flyouts (overlay layer, full-area transparent click catcher so a click outside closes them), toasts.
  gtk4-layer-shell must be loaded before libwayland-client, so `/usr/bin/altura-shell` sets `LD_PRELOAD`
  for the shell process only: the shell removes that entry from its environment before it starts any
  program (GTK 3 programs such as Firefox ESR hang at start when libgtk-4 is preloaded into them).
* Keyboard layout: `altura-session` exports `XKB_DEFAULT_LAYOUT`/`VARIANT`/`OPTIONS`/`MODEL` from
  `/etc/default/keyboard` (written by the installer and by `keyboard-configuration`), so the layout chosen
  during installation is used in the desktop.
* Altura OS Settings is single-instance: opening it again (Super+I, Start menu, tray) raises the open
  window and switches to the requested page.
* Runtime files (control socket, ready file) live in `$XDG_RUNTIME_DIR`; without one the shell uses a
  private `/tmp/altura-<uid>` (mode 0700, owner checked) and refuses an unsafe one.
* Open windows come from `wlr-foreign-toplevel-management-unstable-v1` through python3-pywayland on a
  second Wayland connection. The Python bindings are generated at first start from the protocol XML we
  ship (MIT-style licence, from wlr-protocols) and cached in `~/.cache/altura-shell/`. If that fails, the
  shell falls back to polling `wlrctl toplevel list` (no window state; click focuses).
* Configuration is JSON (`config.py` validates every key; invalid values fall back to defaults). The shell
  watches the user file, so Settings changes apply immediately.
* Pinned app ids that are not installed are skipped, so the defaults can list several alternatives
  (for example `foot.desktop` and `org.codeberg.dnkl.foot.desktop`).

## Development

    make check                                     # unit tests, no display needed
    tools/headless-screenshots.sh /tmp/shots       # labwc headless + grim screenshots
    python3 tools/make_wallpapers.py               # regenerate wallpapers (numpy + Pillow)
    python3 ../branding/make_branding.py           # regenerate the logo mark PNGs/SVG

The screenshot script runs labwc with `WLR_BACKENDS=headless WLR_RENDERER=pixman`; on hosts without
trixie's packages it accepts `ALTURA_PYTHON`, `ALTURA_LAYER_SHELL_LIB` and `GI_TYPELIB_PATH`.

## Limits (honest list)

* Tested only under a headless labwc (0.7.1 from Ubuntu 24.04 with GTK 4.14, libadwaita 1.5 and
  gtk4-layer-shell 1.0.4 taken from Debian trixie). Not tested on Debian trixie's labwc 0.8.3 / GTK 4.18
  itself, not on real hardware, not with touch input, not with real NetworkManager/PipeWire services.
* The Super key alone opens Start when released (`onRelease="yes"`, documented in labwc 0.8.3's
  labwc-config(5)); this has not run yet, because the development host has labwc 0.7.1, which lacks it.
  From reading labwc 0.8.3's source: Super with another key, or Super plus a mouse binding such as the
  Super+drag window move, cancels the pending release action, so Start does not open then.
* In the QEMU boot test, Escape did not close the Start menu. Under headless labwc 0.7.1, Escape closes it
  on the first press (tested with a virtual keyboard present from the start); the QEMU case on labwc
  0.8.3 is not explained yet.
* No real background blur behind the Start menu and flyouts (labwc has no blur); they are translucent.
* One taskbar, on the compositor's default output; no per-monitor taskbars yet.
* Tablet "auto" sees keyboards that are always attached (for example a convertible laptop's built-in
  keyboard), so on such PCs tablet layout has to be switched on by hand.
* Altura OS Settings 1.1 was run only under headless labwc 0.7.1 with GTK 4.14 / libadwaita 1.5 and fake
  wlr-randr, wpctl, brightnessctl, timedatectl, pkcon, lspci, lsblk, xdg-mime and pkexec programs. The
  privileged helper's file rewrites are unit-tested against temporary roots; it has not run through a
  real pkexec/polkit, greetd, logind, locale-gen or accountsservice. Power button and lid changes take
  effect after a restart (logind is not reloaded). Keyboard layout and language apply at the next sign-in.
* Waydroid is not a Debian package; it has to come from the Waydroid repository.
* The phone layout ran only under a headless labwc 0.7.1 at 1080x2340, scale 3, with a virtual pointer:
  no touch screen, no phone compositor, no squeekboard, no pactl, no LED backlight, no real boot targets.
  Swipe gestures, minimising through the phone compositor and squeekboard's D-Bus interface are untested.
  There is no lock screen in the phone layout.

## Licence

Our code and artwork in this directory: GPL-2.0-or-later (`SPDX-License-Identifier: GPL-2.0-or-later`),
the same as `altura/brandboot`. The full licence text is to be added at the repository root.
`protocols/wlr-foreign-toplevel-management-unstable-v1.xml` is a copy of the wlroots protocol file and keeps
its own copyright and permission notice.
