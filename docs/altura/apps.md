# Apps on Altura OS 1.1

Altura OS is a Linux system built from Debian 13 packages. Linux apps run natively. Windows programs
run through Wine, and Android apps through the Waydroid container; both are separate projects with
their own limits. Apple Mac apps are not supported.

**None of this has been tried on a real PC.** The desktop's handlers for `.exe` and `.apk` files were
checked by unit tests with stand-in programs; real Wine and Waydroid were not run by us.

| Kind | Works? | How |
|---|---|---|
| Linux apps | Yes (native) | Preinstalled apps, Debian's archive (`apt`), Flatpak apps from Flathub |
| Windows programs | Many, not all | Wine; double-click the `.exe` or `.msi` |
| Android apps | Many, not all | Waydroid; open the `.apk`. First use downloads about 1 GB |
| Apple Mac apps | **No** | No working way exists |

## Linux apps

- The apps in the image come from Debian 13 "trixie". The exact list is in the release file
  `AlturaOS-1.1-x86_64.packages.txt`.
- More from Debian's archive: `sudo apt install <package>` in the terminal (Super key, type "terminal").
- **Flatpak** is installed. Flathub is a large catalogue of Linux desktop apps. If Settings → Apps says
  Flathub is not added yet, press *Add Flathub* there, or add it once in the terminal:

  ```sh
  flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo
  ```

  Then, for example, `flatpak install --user flathub org.gnome.Calculator`.
- Apps appear in the Start menu by themselves. Right-click an app on the taskbar or in Start to pin it.

## Windows programs (Wine)

Wine is a compatibility layer that runs Windows programs on Linux without Windows. Altura OS uses
Debian 13's `wine` package.

- Double-click an `.exe`, `.msi`, `.bat` or `.com` file, or right-click it and open it with
  *Windows Program (Wine)*. The first time, Altura OS creates a Wine folder for your user
  (`~/.local/share/altura/wine/default`; this takes a minute and shows a progress window).
- Installed programs get Start menu entries from Wine.

What to expect:

- **Many programs work; not all.** Older and simpler programs usually work best. Check the program on
  the Wine application database (appdb.winehq.org) before relying on it.
- **Games with anti-cheat do not run** (most online multiplayer games with kernel anti-cheat).
- Programs that install drivers, system services or shell extensions do not work.
- Some programs need extra Windows components; `winetricks` (Debian package `winetricks`) can install many.
- Windows programs run with your user's rights and can read your files. Only run programs you trust.

## Android apps (Waydroid)

Waydroid runs a full Android system in a container on the Linux kernel and shows Android apps in
windows on the desktop. **Altura OS itself is not Android;** Waydroid is an add-on that runs Android
apps beside your Linux apps. Our kernel has the binder driver Waydroid needs built in.

First use:

1. Open an `.apk` file, or press *Set up...* under *Android apps* in Settings → Apps.
2. Altura OS explains that Waydroid needs to download its **Android container images, LineageOS-based,
   about 1 GB**, from the Waydroid project's servers, and asks you to confirm. **Nothing is downloaded
   until you confirm.** If you decline, nothing changes.
3. It asks for your password (setting up Waydroid needs administrator rights) and runs
   `waydroid init`, which downloads and sets up the images. This uses the variant without Google apps.
4. After that, `.apk` files install into Waydroid and the apps appear in the Start menu.

What to expect:

- **Graphics:** works best with Intel or AMD graphics. **NVIDIA graphics are limited**: with NVIDIA,
  Waydroid usually needs software rendering, which is slow.
- **No Google Play** and no Google Play services. Apps that need them may not work. Get apps as
  APK files or from an F-Droid client inside Waydroid.
- Apps that check for a "certified" device (many banking and streaming apps) may refuse to run.
  Altura OS does not spoof device identity to get around this.
- Many Android apps are built only for ARM processors. Waydroid runs x86_64 apps directly; ARM-only
  apps may not install or run.
- Waydroid uses extra RAM; 8 GB is recommended.

## Apple Mac apps

**Not supported.** There is no working way to run Apple Mac apps on Altura OS (or on other Linux
systems), and Altura OS does not claim to. Many of these apps have Linux, Windows or web versions
that do work.

## Where the code is

- `altura/shell/bin/altura-run-windows-app` and `src/altura_shell/handlers/windows_app.py`: opening
  Windows programs with Wine.
- `altura/shell/bin/altura-install-android-app` and `src/altura_shell/handlers/android_app.py`: the
  Waydroid first-use question and `.apk` installs.
- `tests/altura/test_shell_handlers.py`: their tests, including "declining downloads nothing".
