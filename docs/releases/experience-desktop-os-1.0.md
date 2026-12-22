# Experience Desktop OS 1.0 (pre-release)

Experience Desktop OS is a desktop operating system for ordinary x86_64 PCs. It is Android 13 with
Experience's own desktop shell, apps and look. It is built by remastering the open-source
**BlissOS 16.9.7 FOSS** ISO (Android 13, no Google apps): the base's desktop add-ons, updater and
microG are taken out, adb over the network now asks for your approval, and Experience Desktop and the
Experience apps are put in.

> **Read this first**
> - **This is a pre-release. It has not been tested on any real PC.** Nobody has booted it on real
>   hardware yet. Hardware support is exactly the base's; we changed none of it.
> - The only test is an automatic boot test in GitHub Actions: the ISO's kernel and initrd are started
>   directly in a QEMU/KVM virtual machine, with the ISO as its CD-ROM, and the test checks that the
>   Experience Desktop screen comes up. The boot menus are not part of that test (they are only
>   screenshotted), and neither is the default entry's GPU acceleration.
>
> **CI boot test result for this build:**
>
> BOOT_TEST_RESULT
>
> - **Installing erases data.** Try it live from a USB stick or in a virtual machine first.
> - **No Google apps and no Play Store.** Apps come from F-Droid (Droid-ify), or as APK files.
> - **The base is a development-style build:** SELinux is permissive, the build is userdebug with test
>   keys, and KernelSU root is built in. See [Security of the base](#security-of-the-base).
> - Experience Desktop OS is not made, endorsed or supported by BlissLabs or the Android-x86 project.

## What is inside

### Experience Desktop (new)

The desktop shell (`com.experience.desktopos`). It is the home screen of the system. It is built to
give you:

- a desktop with the Experience wallpaper;
- a **Start menu** with every app, search, and power options (restart, shut down);
- a **taskbar** with your open apps; click one to bring its window to the front;
- a **system tray** with network status, notifications, quick settings and the clock;
- apps in **resizable windows** (Android's freeform window mode, set up on first start).

It has no internet permission. It is a privileged system app, and it gets only the privileged
permissions it needs (listed in `/system/etc/permissions/privapp-permissions-com.experience.desktopos.xml`).

### Experience apps (new)

Experience Files, Notes, Calculator, Calendar, Clock, Gallery and Converter, as system apps.
They are the same Material 3 Expressive apps as on Experience UI phones. The base's own apps for
the same jobs stay too, so you can use either.

### Kept from the base

Everything else in BlissOS 16.9.7 FOSS stays as it is, for example: Settings, the keyboard, the
Jellyfish browser, Droid-ify and the F-Droid privileged extension, Etar calendar, Clock, Gallery,
Music, Phonograph, Messaging, Aperture camera, yetCalc, the theme picker, and the Android WebView.
Launcher3 stays installed only because Android uses it for the Recents screen; it is not the home
screen. On the first start the base also installs, from `/system/etc/user_app`, the KernelSU
manager, Termux, Amaze File Manager, Open Camera and XtMapper.

### Removed from the base, and why

| Removed | Why |
|---|---|
| BlissOS Updater | Its updates would replace Experience Desktop OS with BlissOS. |
| About BlissOS app | BlissOS branding. |
| microG (Services, Services Framework, the store stub) | It uses Google package names and signature spoofing. Experience Desktop OS ships neither. |
| Aurora Store | A client for Google's app catalogue. |
| UnifiedNlp cell location backend | Only microG used it. |
| Taskbar, Smart Dock | Replaced by Experience Desktop. |
| BlissOS wallpapers | BlissOS branding. Experience Desktop sets its own Experience wallpaper instead. |
| FFUpdater | Its screens are a list of other companies' browsers with their logos. Browsers are still available in Droid-ify. |
| Fonts and theme overlays named after other companies (46 font files, mostly other phone makers' and software companies' brand fonts, and 43 theme overlays: those fonts, plus signal-icon, navigation-bar and icon-pack styles named after other companies' products) | Other companies' fonts and trademarks. The base's other fonts and styles stay in the theme picker. |
| rEFInd boot manager option in the installer | Its icons and themes are other systems' logos. The installer installs GRUB on UEFI PCs. |

### New look

- New GRUB (UEFI) and isolinux (BIOS) boot menus, with the Experience mark.
- A new boot animation: the four Experience shapes spring in, turn and morph while Android starts.
- A new console banner during early boot.
- An Experience wallpaper, set by Experience Desktop on first start.

Experience changes exactly one base property, for security: `ro.adb.secure=1`. The base gave a
shell to any computer on the network that connected to adb on TCP port 5555, without asking. Now a
computer gets nothing until you approve its key on screen. (adb itself still starts and listens on
port 5555 at every boot: the base is a debuggable build, and Android's init turns adb on for those
whatever the settings say.) No `ro.build.*` property, fingerprint or security patch level is changed.
Experience adds only its own `ro.experience.*` properties.

## Security of the base

These come from BlissOS 16.9.7 FOSS and are not changed in 1.0. Know them before you install:

- **SELinux is permissive**: it logs policy violations but does not block them.
- **userdebug build with test keys**, like the base (`ro.debuggable=1` in its `build.prop`; the CI
  boot test's `getprop` reads 0 once Android is up, so something in the base changes it during boot).
- **Root is built in**: the kernel has KernelSU, and the base installs the KernelSU manager app on
  the first start. KernelSU decides per app, in its manager, which apps get root. We did not test it.
- **Signature spoofing permission**: the Android framework still has microG's
  `android.permission.FAKE_PACKAGE_SIGNATURE` permission. No app in Experience Desktop OS requests
  it, but an app you install could.
- **adb listens on TCP port 5555** on every network the PC joins, because the base is a debuggable
  build. Experience Desktop OS makes it ask for your approval first (see above): only approve
  computers you own. The CI boot test connects to it like an adb client and checks that it asks for
  authorization instead of letting the client in.

## System requirements

- A 64-bit (x86_64) PC: Intel or AMD.
- 4 GB of RAM recommended. With less, it may be slow or may not start.
- UEFI or legacy BIOS. Both boot menus are on the ISO.
- **Secure Boot: turn it off.** The ISO carries the base's shim, but we have not checked whether it
  boots with Secure Boot on.
- For installing: we suggest at least 16 GB of free disk space.
- For trying it live: a USB stick of 4 GB or more.
- Graphics, Wi-Fi and sound drivers are the base's (Mesa and the Linux kernel). We did not change
  or test them.

## Downloads

| File | What it is |
|---|---|
| `ExperienceDesktopOS-1.0-x86_64.iso` | The bootable ISO (UEFI and BIOS, USB and DVD). |
| `ExperienceDesktopOS-1.0-x86_64.manifest.json` | What went into this build: base ISO, apps, removed paths, checksums. |
| `ExperienceDesktopOS-1.0-sources.tar.xz` | Source code we provide: our changed boot and installer scripts (with the base versions), the remaster tooling, the build configuration and the source of Experience Desktop and the Experience apps. |
| `ExperienceDesktopOS-1.0-NOTICE.txt` | Licences, what we changed, the security notes, and where the source of every GPL program in the ISO is. |
| `ExperienceDesktopOS-1.0-kernel-source-*.tar.xz` | Source of the Linux kernel in the ISO, with KernelSU (GPL-2.0). |
| `ExperienceDesktopOS-1.0-kernel-source-*.config`, `...txt` | The kernel's build configuration, and which commits the tarball holds. |
| `boot-test.json`, `boot-test.md`, `boot-test-*.png` | The CI boot test result, with screenshots (also of the two boot menus). |
| `boot-test-logs.tar.xz` | The boot test's logs: serial console, logcat, dmesg, getprop. |
| `SHA256SUMS` | Checksums of every file above. |

If the ISO is listed as `ExperienceDesktopOS-1.0-x86_64.iso.part00`, `.part01`, ... instead of one
file (GitHub limits each file to 2 GiB), download all parts and join them:

```sh
cat ExperienceDesktopOS-1.0-x86_64.iso.part* > ExperienceDesktopOS-1.0-x86_64.iso
```

### Check the download

Put `SHA256SUMS` next to the files you downloaded, then:

- Linux: `sha256sum --check --ignore-missing SHA256SUMS`
- PowerShell: `Get-FileHash ExperienceDesktopOS-1.0-x86_64.iso -Algorithm SHA256`, and compare the
  result with the line for the ISO in `SHA256SUMS`.

Do not use the ISO if the checksum does not match. Download it again.

## Try it live (nothing is installed)

### From a USB stick

Pick one way. Each one erases the USB stick.

- **Ventoy**: install Ventoy on the stick, then copy the ISO onto it. Pick the ISO in Ventoy's menu.
- **Rufus**: select the ISO, press Start, and choose **"Write in DD Image mode"** when asked. DD mode
  writes the ISO exactly as it is, which is what this ISO expects.
- **dd** (Linux): find the stick with `lsblk` first, and be sure of the name. Writing to the wrong
  disk destroys it.

  ```sh
  sudo dd if=ExperienceDesktopOS-1.0-x86_64.iso of=/dev/sdX bs=4M status=progress conv=fsync
  ```

Then start the PC from the USB stick (usually F12, F11, F9 or Esc opens the boot menu), and choose
**Experience Desktop OS 1.0 (Live)**. The first start takes a few minutes.

Your changes in live mode are not kept after a restart.

### In a virtual machine

- **QEMU/KVM** (Linux): give it 4 GB of RAM, 4 CPUs and the ISO as a CD-ROM. In the menu, open
  **Virtual machine options** and choose **(Live) - QEMU/KVM, virgl** (UEFI/GRUB menu) or
  **Live - QEMU/KVM with virgl** (BIOS/isolinux menu). For example:

  ```sh
  qemu-system-x86_64 -enable-kvm -m 4096 -smp 4 -cpu host \
    -device virtio-vga-gl -display gtk,gl=on \
    -cdrom ExperienceDesktopOS-1.0-x86_64.iso
  ```

  Without `virtio-vga-gl` (for example over SSH), use `-vga std` and the
  **VirtualBox/VMware, no GPU acceleration** entry instead.
- **VirtualBox / VMware**: create a "Linux 64-bit" (or "Other Linux 64-bit") machine with 4 GB of RAM
  and a 16 GB disk, and attach the ISO. VirtualBox starts it with the BIOS menu unless you turn on
  EFI: choose **Virtual machine options... → Live - VirtualBox/VMware, no GPU accel.** there, or
  **Virtual machine options → (Live) - VirtualBox/VMware, no GPU acceleration** in the UEFI menu.
  Graphics are slow in this mode.

## Install to a disk

> **Warning: installing can erase a whole disk, including Windows or Linux and all your files.**
> Back up everything first. If you are not sure, use a spare PC, a spare disk or a virtual machine.

1. Start the ISO (USB stick or VM) and choose **Experience Desktop OS 1.0 - Install to hard disk**.
2. The installer (the base's installer, with our name) asks which partition to use. You can create
   or format a partition there. Formatting erases that partition.
3. Let it install the boot loader (GRUB) when it asks. On UEFI PCs it is placed in
   `/EFI/ExperienceDesktop` on the EFI partition. (The base also offered rEFInd there; Experience
   Desktop OS offers GRUB only.)
4. Restart and remove the USB stick.

The menu entry **Advanced options → Auto install** erases a whole disk without asking about
partitions. Use it only on a disk you want to wipe.

## Known limitations

- No Google apps, no Play Store and no Google Play services. Apps that need them do not work. Install
  apps with Droid-ify (F-Droid) or from APK files.
- Android 13, not a newer version. Security updates come from the base: this release has the
  base's security patch level and no newer one.
- No over-the-air updates. A newer version will be a new ISO.
- Hardware support (Wi-Fi, sound, graphics, sleep, touchpads) is the base's. Some PCs will have
  problems that we cannot fix in this release.
- The Experience apps were built for Experience UI phones; on a PC they run in windows and use a
  mouse, but some screens may still look like a phone app.
- Secure Boot is unverified (see above).
- App windows are drawn above the desktop, and the taskbar is part of the desktop: a maximized or
  full-screen window, or one moved over the taskbar, covers it. Use the Home key or gesture to get
  back to the desktop (not checked on a real PC).
- The security points in [Security of the base](#security-of-the-base) apply.

## What was tested

- **Not tested on any real PC.**
- The CI build checks the ISO's boot records, the files on it and the changed system image.
- The CI boot test starts the ISO's kernel and initrd directly in QEMU/KVM (emulated VGA, no GPU
  acceleration, the ISO as CD-ROM), and checks that Android finishes booting, that the screen in front
  is Experience Desktop with the input focus, and that adb over the network asks for authorization.
  It does not go through
  the boot menus; it only takes a screenshot of each (BIOS and UEFI) before. Result: see the line at
  the top of these notes and `boot-test.json`.
- Nothing else is claimed. Please report what works and what does not on your PC.

## Credits and licences

- **Base**: BlissOS 16.9.7 FOSS by BlissLabs and contributors, an Android-x86 derivative. Exact base:
  `Bliss-v16.9.7-x86_64-OFFICIAL-foss-20241011.iso`, SHA-256
  `735cb962ec6bd92b62eb82a812831a38d79a0dfdf12b7973d2d0f7ab001ba68e`.
- **Android Open Source Project**: Apache License 2.0 and other licences. The base's notice file
  (`/system/etc/NOTICE.html.gz`) is kept unchanged.
- **Linux kernel**: GPL-2.0, shipped unchanged from the base. Its source is the attached
  `ExperienceDesktopOS-1.0-kernel-source-*.tar.xz`: android-generic/kernel_common and its KernelSU
  submodule (tiann/KernelSU), at the commits named in `desktop-os/base.lock`.
- **initrd and installer scripts**: GPL (Android-x86, changed by BlissLabs; we changed only the
  banner, names, labels and the rEFInd option). The exact scripts we ship are in
  `ExperienceDesktopOS-1.0-sources.tar.xz`; the base's versions and its prebuilt installer programs are
  BlissOS/bootable_newinstaller at the commit named in `desktop-os/base.lock`.
- **GRUB, shim, syslinux, busybox, ntfs-3g and the installer's tools**, and the apps the base installs
  on the first start (KernelSU manager, Termux, Amaze, Open Camera, XtMapper): the base's binaries,
  unchanged. `ExperienceDesktopOS-1.0-NOTICE.txt` lists each one with its version, licence and source
  (also in `desktop-os/third-party-sources.txt`).
- **Experience Desktop, the Experience apps, the remaster tooling and the artwork**: Experience,
  Apache License 2.0. The boot menus and the boot animation are original artwork made by
  `scripts/desktopos/make_branding.py`; the text in them is set in Inter (SIL Open Font License 1.1).
  Experience Desktop's wallpaper is its own original artwork, bundled with the app.

Android is a trademark of Google LLC. Experience Desktop OS is not a Google product.
