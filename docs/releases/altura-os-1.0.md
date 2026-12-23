# Altura OS 1.0 Desktop (pre-release)

Altura OS is a desktop operating system for ordinary 64-bit PCs, in the Experience UI design
language: frosted glass panels, rounded shapes, soft gradients and a dark look by default. It is a
Linux system, not Android:

- **The Linux kernel** (6.18.70, longterm) is compiled by our GitHub Actions workflow from the
  unmodified source published on kernel.org. The workflow checks the source's SHA-256 and kernel.org's
  signatures before it builds.
- **The programs underneath** (hardware firmware, system services, the web browser, Wine and the rest)
  are Debian 13 "trixie" packages, installed unchanged.
- **The parts that make it Altura OS are ours:** the desktop (taskbar, Start menu, quick settings,
  notifications, desktop icons, Altura OS Settings), the glass boot animation that shows your PC
  maker's own logo, the artwork, the installer settings and the build pipeline.

> **Read this first**
> - **This is a pre-release. It has not been tested on any real PC.** Nobody has started it on real
>   hardware yet. The only tests are automatic ones in QEMU virtual machines on GitHub Actions.
> - **Secure Boot must be turned off.** Our kernel is built by us and is not signed for Secure Boot,
>   so a PC with Secure Boot on refuses to start it.
> - **Installing erases the disk you choose.** Try it live from a USB stick or in a virtual machine first.
>
> **CI boot test result for this build:**
>
> BOOT_TEST_RESULT
>
> - The boot test starts the ISO in a QEMU/KVM virtual machine, pretending to be a PC from a made-up
>   maker, and reads lines that a test service in the image writes to the serial port (kernel version
>   and command line, systemd state with no failed services, the boot splash's maker, model and logo
>   source, the Plymouth theme and whether the splash was running, the desktop's ready file and its
>   process, Wine, binderfs, Flatpak and Waydroid). It also checks its screenshots: at least one
>   shows the glass boot splash, and the desktop is not blank. It does not test real graphics cards,
>   Wi-Fi, sound, sleep or real firmware logos. The logo in its UEFI screenshots is the virtual
>   machine firmware's own logo (OVMF), not part of Altura OS.

## What is inside

### The Altura OS desktop

Our own desktop, `altura-shell`, running on the labwc Wayland compositor:

- a **taskbar** with the Start button, a search box, pinned apps, your open windows, and a tray with
  network, volume, battery (on laptops), the clock with a calendar, and notifications;
- a **Start menu** with pinned apps, all apps, search, and Lock, Sleep, Restart, Shut down and Sign out;
- **quick settings**: Wi-Fi, dark mode, tablet mode, do not disturb, volume and brightness;
- **notifications** as toasts and in a notification centre;
- **Altura OS Settings**: wallpaper, dark or light look, accent colour, display scale, tablet and touch,
  app support (Wine, Waydroid, Flathub) and About (version, kernel, processor, memory, and your PC's
  maker and model as the boot splash read them);
- a **tablet layout** with bigger buttons, a full-screen Start menu and an on-screen keyboard;
- keyboard shortcuts: Super opens Start, Super+E files, Super+D desktop, Super+L lock, Alt+Tab,
  Super+Left/Right to snap windows, Print for screenshots.

The taskbar's glass is a blurred copy of the wallpaper behind it. The Start menu and the other panels
are translucent but not blurred (labwc cannot blur windows).

### The glass boot animation with your PC maker's logo

When you switch on a PC, its firmware usually draws the maker's logo. On UEFI PCs the firmware also
hands that same picture to the operating system (in an ACPI table called BGRT). Altura OS reads it at
every boot and shows it inside an animated frosted-glass card, at the same place on the screen, with
the maker and model name read from the PC's own DMI data underneath. So a laptop that shows its
maker's logo at power-on gets a glass version of that logo while Altura OS starts.

- **Altura OS ships no logo of any company.** The logo comes from your own PC's firmware, at boot, and
  is only kept in memory (`/run/altura/`).
- When the firmware gives no logo (legacy BIOS boot, many self-built desktops, virtual machines with
  SeaBIOS), or the picture cannot be read safely, the card shows the **Altura OS mark** instead.
- Details: [docs/altura/boot-splash.md](../altura/boot-splash.md).

### Apps

| Kind | How | Honest note |
|---|---|---|
| Linux apps | Preinstalled Debian apps, more from the Debian archive (`apt`), and Flatpak apps from Flathub | Native; the best supported kind. |
| Windows programs | Wine (Debian's package). Double-click an `.exe` or `.msi`. | **Many work, not all.** Games with anti-cheat do not run. Some programs need extra setup. |
| Android apps | Waydroid, a container that runs Android apps in windows. Open an `.apk`. | **Waydroid downloads about 1 GB of Android container images (LineageOS-based) the first time** and asks before it does. Works best with Intel or AMD graphics; NVIDIA support is limited. Altura OS itself is not Android. |
| Apple Mac apps | — | **Not supported.** No working way to run them on Altura OS exists. |

More: [docs/altura/apps.md](../altura/apps.md).

## Requirements

- A 64-bit (x86_64) Intel or AMD PC.
- 4 GB of RAM at least; 8 GB recommended (Android apps and Windows programs need more).
- 32 GB of disk space to install. A USB stick of 4 GB or more to try it live.
- UEFI or legacy BIOS firmware. The maker-logo boot animation needs UEFI.
- **Secure Boot turned off** in the firmware settings.
- Graphics, Wi-Fi and sound use the drivers of our kernel and Debian 13's firmware packages. We have
  not checked any real PC, so some hardware will not work.

## Try it live

1. Download `AlturaOS-1.0-x86_64.iso` (or all of its parts, see below) and `SHA256SUMS`, and check the
   ISO: `sha256sum -c SHA256SUMS --ignore-missing` on Linux, or
   `certutil -hashfile AlturaOS-1.0-x86_64.iso SHA256` on Windows and compare.
2. Write it to a USB stick (this erases the stick), with one of:
   - **Ventoy**: install Ventoy on the stick, then copy the ISO onto it;
   - **Rufus** (Windows): select the ISO, press Start, and choose **"Write in DD Image mode"**;
   - **balenaEtcher**: select the ISO and the stick, then Flash;
   - **Linux**: `sudo dd if=AlturaOS-1.0-x86_64.iso of=/dev/sdX bs=4M status=progress conv=fsync`
     (find the right `/dev/sdX` with `lsblk` first; the wrong one destroys that disk).
3. Turn off Secure Boot, start the PC from the stick (the boot menu key is often F12, F11, F9 or Esc)
   and choose **"Altura OS 1.0 (Live)"**. The live session logs in by itself as the user `altura`.
   Changes are not kept.

Or start the ISO in a virtual machine (QEMU/KVM, GNOME Boxes, virt-manager, VirtualBox or VMware) with
4 GB of RAM or more. Use UEFI firmware in the VM if you want to see the boot animation with the VM's
firmware logo.

## Install

Start the live system and run the installer from the desktop. It erases the disk you choose and
installs Altura OS on it with the GRUB boot loader. Back up first. Step by step, with the things to
check before you start: [docs/altura/install.md](../altura/install.md).

## Phones

**Phones are not part of 1.0.** This ISO is for x86_64 PCs only and does not start on any phone.

Phones need a separate build for each phone (or phone family): no single image can start every phone.
For the Huawei Y9 2019 (JKM-LX2) the realistic route is a Halium port, which keeps Huawei's Android 9
drivers and runs a Debian-based Altura OS on top. No working port exists for any phone with this chip
(Kirin 710) yet, and calls, mobile data, the camera and the fingerprint sensor may never work. Windows
programs are not planned on phones. The research and the plan, step by step and with the risks:
[docs/altura/mobile-plan.md](../altura/mobile-plan.md).

## Files in this release

| File | What it is |
|---|---|
| `AlturaOS-1.0-x86_64.iso` | The live and install image, BIOS and UEFI (hybrid: works from a USB stick or a DVD). Volume name `ALTURA_OS_1_0`. |
| `AlturaOS-1.0-x86_64.iso.part00`, `.part01`, … and `JOIN-ISO.txt` | Only if the ISO is larger than GitHub's 2 GiB per-file limit: the ISO in parts, and how to join them with the SHA-256 of the whole ISO. Download every part and join them (below). |
| `SHA256SUMS` | SHA-256 checksums of the release's files. |
| `AlturaOS-1.0-x86_64.iso.json` | Facts about the ISO: size, volume name, squashfs compression, kernel version. |
| `AlturaOS-1.0-x86_64.packages.txt` | Every Debian package in the image, with its version and its source package. |
| `AlturaOS-1.0-x86_64.sources.txt` | Where the source of each part comes from, and the package sources the image was built from. |
| `AlturaOS-1.0-x86_64.debian-sources.part00.tar`, … and `AlturaOS-1.0-x86_64.debian-sources.txt` | The unchanged Debian source packages of every package in the image (GPL and other licences), and the list of their files with SHA-256. Several GB; only needed if you want the source. |
| `waydroid-1.6.3-source.tar.gz` and the same for `libgbinder`, `libglibutil`, `python3-gbinder` | The upstream source of the Waydroid versions in the image. |
| `config-6.18.70-altura` | The kernel configuration we built with. |
| `kernel-build.json` | How the kernel was built: source URL and SHA-256, Debian starting config, compiler, time stamps. |
| `linux-6.18.70.tar.xz` and `kernel-source.txt` | The unmodified kernel.org source of our kernel (GPL-2.0) and how it was built from it. |
| `linux-headers-6.18.70-altura_…_amd64.deb` | Kernel headers, for installed systems that need to build extra kernel modules (DKMS). |
| `AlturaOS-1.0-sources.tar.xz` | The source of everything that is ours: desktop, boot splash, build scripts, configuration. |
| Boot test files (`boot-test*`) | What the CI boot test saw: its result, screenshots and the serial logs. |
| `NOTICE.txt` | Licences, and where the source of every part of the image is. |

**Joining a split ISO:**

- Windows (Command Prompt, in the download folder):
  `copy /b AlturaOS-1.0-x86_64.iso.part00 + AlturaOS-1.0-x86_64.iso.part01 AlturaOS-1.0-x86_64.iso`
  (list every part, in order, with `+` between them).
- Linux: `cat AlturaOS-1.0-x86_64.iso.part* > AlturaOS-1.0-x86_64.iso`

Check the parts against `SHA256SUMS` before joining. `SHA256SUMS` lists the parts, not the whole ISO:
the SHA-256 of the joined ISO is in `JOIN-ISO.txt`; compare it with `sha256sum` (Linux) or
`certutil -hashfile AlturaOS-1.0-x86_64.iso SHA256` (Windows).

## Known limitations

- Not tested on any real PC, laptop or tablet. Expect hardware problems.
- Secure Boot must be off (our kernel is not signed for it).
- No automatic updates of Altura OS's own parts in 1.0: a new version is a new ISO. Debian's updates
  for the packages underneath can be installed with `apt`. Our kernel changes only with a new Altura
  OS release.
- The kernel has no debug information or BTF, so a few tracing tools that need BTF do not work.
- One taskbar, on the main screen only. No blur behind the Start menu and panels.
- On convertible laptops with a built-in keyboard, tablet layout has to be switched on by hand.
- Wine: not all Windows programs run; anti-cheat games do not. Waydroid: needs the first-use download;
  NVIDIA graphics are limited. Apple Mac apps: not supported.

## Licences and source

The Linux kernel is GPL-2.0; its unmodified source is attached to this release. The Debian packages keep
their own licences; their unchanged source packages are attached too (`…debian-sources.part*.tar`),
and `NOTICE.txt` says where everything else comes from. Altura OS's own code and artwork are in this
repository under the `altura/` folder and in `AlturaOS-1.0-sources.tar.xz`. Altura OS is not made, endorsed or supported by Debian, kernel.org, the Wine project, Waydroid,
LineageOS, or any PC maker whose logo your firmware may show.
