# altura-shell: the Altura OS desktop

The Altura OS desktop is labwc (a wlroots Wayland compositor from Debian) plus our own shell,
`altura-shell`, written in Python 3 with GTK 4 and gtk4-layer-shell, in the Experience UI design language
(frosted glass panels, rounded shapes, soft gradients, dark by default).

## What is in it

| Part | What it does |
|------|--------------|
| Taskbar | Start button (Altura OS mark), search pill, pinned apps, open windows with running indicator (click: activate or minimise; several windows: pick one; middle click: new instance; right click: pin/unpin, close), tray with network, volume and battery (battery only if the PC has one), clock with calendar, notifications count. Its background is a blurred copy of the wallpaper strip behind it (labwc cannot blur, but the taskbar reserves its area, so only wallpaper is ever behind it). |
| Start menu | Pinned grid, all apps (from `.desktop` files in the XDG dirs, honouring `NoDisplay`, `Hidden`, `OnlyShowIn`, `NotShowIn`, `TryExec`), search with ranking (exact > prefix > word/camelCase prefix > program name > generic name/keywords > substring > comment > fuzzy; frequently launched apps get a small boost), user and power menu (Lock, Sleep, Restart, Shut down, Sign out; no root needed). |
| Quick settings | Wi-Fi on/off (nmcli), dark mode, tablet mode, do not disturb, volume (wpctl), brightness (brightnessctl, only with a backlight). |
| Notifications | Our own `org.freedesktop.Notifications` server: toasts, notification centre, count badge. |
| Desktop | Icons for Home, Settings and `.desktop` files in `~/Desktop`; right click: wallpaper, display, terminal. The wallpaper itself is drawn by swaybg. |
| Tablet layout | Bigger touch targets, full-screen Start menu, on-screen keyboard button (wvkbd). `auto` turns it on when a touchscreen is present and no keyboard is connected (from `/proc/bus/input/devices`). |
| Altura OS Settings | Personalise (wallpaper, dark/light, accent), Display (scale per screen via wlr-randr, restored at sign-in), Tablet & touch, Apps (Wine, Waydroid, Flathub status and setup), About (os-release, version, kernel, CPU, memory, and the PC maker/model from `/run/altura/brand.json` when the boot splash wrote it). |
| `altura-run-windows-app` | Opens `.exe`, `.msi`, `.bat`, `.com` with Wine in a per-user prefix (`~/.local/share/altura/wine/default`); the first run creates it behind a progress dialog. Wine runs many but not all Windows programs; anti-cheat games do not run. |
| `altura-install-android-app` | Installs an `.apk` into Waydroid. If Waydroid is not initialised it first explains that the Android container images (LineageOS-based, about 1 GB) will be downloaded and asks; only then runs `pkexec waydroid init`. Nothing is downloaded without that confirmation. Altura OS itself is not Android. |

Keyboard: Super alone opens/closes Start (labwc `onRelease`), Super+E files, Super+D show desktop,
Super+A quick settings, Super+N notifications, Super+I settings, Super+L lock, Super+Left/Right snap,
Super+Up maximise, Super+Down restore/minimise, Alt+Tab / Alt+Shift+Tab switch windows, Print / Shift+Print
screenshots to `~/Pictures`, media and brightness keys.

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
  (`toggle-start`, `show-desktop`, `ping`, ...) and the session (`wallpaper [PATH]`, `apply-appearance`,
  `apply-display`, `power ACTION`).

Installed layout:

    /usr/bin/altura-shell, altura-shellctl, altura-settings, altura-run-windows-app,
             altura-install-android-app, altura-open-files, altura-session, altura-session-start
    /usr/lib/altura-shell/altura_shell/**            Python package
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
* Waydroid is not a Debian package; it has to come from the Waydroid repository.

## Licence

Our code and artwork in this directory: GPL-2.0-or-later (`SPDX-License-Identifier: GPL-2.0-or-later`),
the same as `altura/brandboot`. The full licence text is to be added at the repository root.
`protocols/wlr-foreign-toplevel-management-unstable-v1.xml` is a copy of the wlroots protocol file and keeps
its own copyright and permission notice.
