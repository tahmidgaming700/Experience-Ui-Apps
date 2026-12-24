# Altura OS 1.1 Desktop (pre-release)

Altura OS 1.1 fixes the problems people reported after trying Altura OS 1.0 on a real laptop (a 2013
15.6-inch laptop with an Intel processor and UEFI firmware). Each reported problem is listed below with
what changed. As before, Altura OS is a Linux desktop for ordinary 64-bit PCs, in the Experience UI design
language: our own desktop, boot animation and installer, on the Linux kernel 6.18.70 (built by our
workflow from the unmodified kernel.org source) and Debian 13 "trixie" packages.

> **Read this first**
> - **This is a pre-release. The changes in 1.1 have not been tested on any real PC**, including the
>   laptop the reports came from. They were tested with automatic tests and in QEMU virtual machines.
> - **Secure Boot must be turned off.** Our kernel is not signed for Secure Boot. Leave the firmware's
>   boot mode on **UEFI** (not Legacy/CSM): see "The boot logo" below.
> - **Installing can erase a disk.** Back up first, and try Altura OS live from a USB stick before you
>   install it.
>
> **CI boot test result for this build:**
>
> BOOT_TEST_RESULT
>
> **CI install test result for this build:**
>
> INSTALL_TEST_RESULT
>
> - The boot test starts the ISO in a QEMU/KVM virtual machine that pretends to be a PC from a made-up
>   maker ("Example Maker"), once with UEFI and once with BIOS firmware, and reads lines that a test
>   service in the image writes to the serial port: kernel, systemd state, the boot animation's maker,
>   model, logo source and firmware type, Plymouth, the desktop, Wine, binderfs, Flatpak and Waydroid.
>   It also checks its screenshots. Under UEFI the boot animation must show the firmware's logo; under
>   BIOS, which has no firmware logo, it must show the maker's name as text.
> - The install test lets Altura OS's own installer install the ISO onto a blank virtual disk (UEFI and
>   BIOS), then starts the installed disk on its own without pressing any key. Its screenshots must show
>   the Altura OS boot menu (recognised by the menu's own background picture, so the boot animation
>   cannot be mistaken for it) on screen for at least 2 seconds with a changing countdown, and the
>   installed system must start the desktop by itself. The UEFI disk is then started once more with
>   empty firmware settings, so the firmware has no boot entry for Altura OS and must find it on its own
>   (EFI/BOOT/BOOTX64.EFI).
> - Neither test checks real Wi-Fi or Bluetooth chips, real firmware logos or real graphics cards. The
>   logo in the UEFI screenshots is the virtual machine firmware's own logo (OVMF).

## What was reported, and what changed

### 1. "Wi-Fi didn't work"

There were two separate problems: the desktop had no way to choose a network (see 3), and some laptops
need extra drivers or have a radio-block quirk.

- **Drivers.** Altura OS 1.1 contains drivers and firmware for the Wi-Fi chips found in laptops of this
  age and newer:
  - Qualcomm Atheros (ath9k, ath10k, ath11k, ath12k; the common QCA9565/AR9565 needs no firmware file);
  - Intel (iwlwifi, for example the Wireless 7260);
  - Realtek (rtlwifi, rtw88, rtw89, for example the RTL8723BE and RTL8188EE);
  - MediaTek (mt76), Ralink (rt2800) and USB adapters (ath9k_htc, carl9170, zd1211, rtl8xxxu);
  - Broadcom: the free drivers (brcmfmac, brcmsmac, b43), and **for Broadcom chips that have no free
    driver (for example the BCM43142), Broadcom's proprietary "wl" driver**. It is built for our kernel
    when the image is built and is loaded automatically, but only when no free driver has taken the chip
    (kernel argument `altura.wl=off` turns this off, `altura.wl=force` forces it). Its licence is in
    `NOTICE.txt`.
  - b43 firmware is not included: Broadcom does not allow it to be redistributed.
- **The Wi-Fi radio is switched on.** The image no longer keeps any saved "radio off" state, and
  NetworkManager starts with Wi-Fi enabled.
- **A laptop quirk is detected.** On some laptops the firmware's own driver wrongly reports Wi-Fi as
  switched off by a hardware switch. Altura OS now detects this at boot and writes what it found, and
  the fix, to the file `/run/altura/rfkill-note` (see the
  [install guide](../altura/install.md#troubleshooting)). Quick settings and Settings then show that
  note instead of telling you to press a Wi-Fi key. Altura OS does not change anything by itself,
  because the usual fix (blacklisting that driver) can break the laptop's hotkeys. The kernel argument
  `altura.rfkill_quirk=unload` tries the fix for one boot.
- **Diagnostics.** Settings → Network & internet → *Wi-Fi hardware* shows the Wi-Fi card, its driver,
  and a plain explanation when no driver is loaded (with the card's PCI ID and the driver it needs) or
  the radio is blocked.

### 2. "The PC maker's logo did not appear in the boot animation"

The glass boot animation can only show the maker's logo if the firmware hands it to the operating system
(in an ACPI table called BGRT). Reasons it can be missing:

- **The PC was started in Legacy/CSM (BIOS) mode.** This is the most likely reason: turning off Secure
  Boot on many laptops is done by switching the whole boot mode to Legacy. In Legacy mode the firmware
  gives the system no logo at all. Fix: set the boot mode back to **UEFI** and keep only Secure Boot off.
- **The firmware gives no logo, or one Linux refuses to use** (for example an image in an unexpected
  memory area). Settings → Personalization → *Boot animation* now says which reason applies on your PC.

What 1.1 does about it:

- When there is no usable firmware logo, the animation now shows **your PC maker's name as text** (read
  from the PC's own DMI data, drawn in DejaVu Sans Bold) instead of only the Altura OS mark. The mark is
  used only when the PC reports no real maker name.
- **"Use a picture…"** in Settings → Personalization → *Boot animation* lets you choose your own PNG,
  JPEG or BMP picture for the boot animation. It needs your password and takes a little while, because it
  rebuilds the start-up files. "Use the PC's logo or name" goes back to the automatic choice.
- A logo the firmware marks as "not displayed" is now shown too, and some slightly malformed logo files
  that 1.0 rejected are accepted.
- Altura OS still ships no logo of any company.

### 3. "Wi-Fi exists only as a toggle in quick settings; no list of networks, no way to connect"

- **Quick settings** now have split Wi-Fi and Bluetooth tiles. The tile switches the radio; the arrow
  next to it opens the **list of available networks** inside the panel: signal strength, a lock for
  secured networks, "Connected" and "Saved" markers. Click a network to connect; the password is asked
  in the panel, and a wrong password asks again with the error. There is also "Hidden network…", a
  Disconnect button and a link to the full settings.
- **Bluetooth** gets the same list: your devices and nearby devices, click to pair, connect or disconnect.
- Wi-Fi passwords are handed to NetworkManager through a private temporary file, never on a command line.
- Supported Wi-Fi security: open, WPA/WPA2 Personal, WPA3 Personal, enhanced open (OWE), WEP and WPA2
  Enterprise (PEAP with a user name). Bluetooth devices that ask for a PIN still need `bluetoothctl`.

### 4. "Settings is only a personalization manager"

Altura OS Settings is now a real system settings app, with search and 15 pages:

| Page | What you can do |
|---|---|
| Network & internet | Wi-Fi on/off and networks, current connection (IP address, gateway, DNS, signal), saved networks (forget), wired network, airplane mode, Wi-Fi hardware diagnostics, advanced settings |
| Bluetooth | Turn on/off, add (pair), connect, disconnect and remove devices |
| Display | Resolution, refresh rate, scale and rotation per screen (with "Keep these display settings?" and automatic undo), brightness, night light |
| Sound | Output and input device, volume, mute |
| Notifications | Do not disturb |
| Power & battery | Battery state; when to lock, turn off the screen and sleep; what the power button and the lid do |
| Storage | Disk use of the system and your files; Disks, Trash |
| Devices | Mouse and touchpad (tap to click, natural scrolling, pointer speed), keyboard layouts, printers, tablet and touch |
| Personalization | Wallpaper, dark or light, accent colour, tablet layout, clock, **boot animation** (see 2) |
| Apps | Default apps, startup apps, installed apps (Flatpak apps can be removed), Wine, Waydroid, Flathub |
| Accounts | Your name, password, automatic sign-in |
| Time & language | Time zone, automatic time, 24-hour clock, language |
| Accessibility | Text size, pointer size, high contrast, animations, on-screen keyboard |
| Update & security | Check for and install updates (Debian packages), last update, Secure Boot state |
| About | PC maker and model, processor, memory, graphics, disks, Wi-Fi card, firmware type, versions; rename the PC |

Changes that need administrator rights (computer name, automatic sign-in, keyboard layout and language
for the whole system, lid and power button) ask for your password through a small helper that accepts
only those changes.

### 5. "Use our own installer, not Calamares"

Calamares is gone. **Install Altura OS** is our own installer, a GTK 4 window in the Altura OS style
with a separate backend that does the disk work:

- Welcome checks (disk size, memory, battery, Secure Boot), language, keyboard, time zone, your account.
- The disk page draws each disk with its partitions and the systems on it, and offers **install
  alongside** an existing system (in free space; Windows stays and appears in the boot menu), **erase
  the disk**, or **replace a partition**. What will be erased is shown in red, and you confirm once
  more. The USB stick you started from is never offered.
- Before it writes anything, the backend checks the disk again: not the live medium, no partition in
  use, the plan valid.
- It copies the system, sets up your account, language, keyboard and time zone, removes the live-only
  parts, and installs GRUB for UEFI or BIOS. It checks the generated boot menu before it reports success.
- A step list and progress bar; on an error, the message and the log.
- An automated install mode for testing; the CI install test above uses it.

### 6. "The GRUB menu does not appear; the installed system boots straight into Altura OS"

We did not find a setting in 1.0's own files that hides the menu. We could not see what the 1.0 installer
wrote on the laptop the report came from. In 1.1:

- The installer writes all boot menu settings itself: the menu is **always shown for 5 seconds**, also
  when Altura OS is the only system and after a failed boot, and other systems (Windows) are listed.
- The installation **fails with an error** instead of finishing if the generated boot menu would not
  show the menu with its countdown.
- The menu's layout was fixed: on small screens (800x600) 1.0's menu ran off the bottom of the screen.
  It now fits every screen from 800x600 to 1920x1080, including the common 1366x768 laptop panel.
- The CI install test starts the installed disk without pressing a key and checks in its screenshots
  that the Altura OS menu stays on screen with its countdown. For UEFI it also starts the disk with
  empty firmware settings, as on firmware that forgets or ignores the boot entry.

If a PC still skips the menu, its firmware is probably starting another boot entry; see
[docs/altura/install.md](../altura/install.md#troubleshooting).

## Upgrading from 1.0

There is no in-place upgrade yet. To move from 1.0 to 1.1, **back up your files and reinstall** from the
1.1 ISO. (Debian's package updates for the programs underneath can still be installed on 1.0 with `apt`,
but they do not bring the 1.1 changes.)

## Requirements

- A 64-bit (x86_64) Intel or AMD PC.
- 4 GB of RAM at least; 8 GB recommended (Android apps and Windows programs need more).
- 32 GB of disk space to install. A USB stick of 4 GB or more to try it live.
- UEFI firmware recommended (needed for the firmware's logo in the boot animation); legacy BIOS works.
- **Secure Boot turned off** in the firmware settings.
- Graphics, Wi-Fi and sound use the drivers of our kernel and Debian 13's firmware packages. We have
  not checked any real PC, so some hardware may not work.

## Try it live and install

1. Download `AlturaOS-1.1-x86_64.iso` (or all its parts, see below) and `SHA256SUMS`, and check the
   ISO: `sha256sum -c SHA256SUMS --ignore-missing` on Linux, or
   `certutil -hashfile AlturaOS-1.1-x86_64.iso SHA256` on Windows and compare.
2. Write it to a USB stick (this erases the stick) with Ventoy, Rufus (**"Write in DD Image mode"**),
   balenaEtcher, or on Linux
   `sudo dd if=AlturaOS-1.1-x86_64.iso of=/dev/sdX bs=4M status=progress conv=fsync`
   (check `/dev/sdX` with `lsblk` first).
3. Turn off Secure Boot, start the PC from the stick and choose **"Altura OS 1.1 (Live)"**. The live
   session logs in by itself as the user `altura`.
4. To install, open **Install Altura OS** on the desktop (or choose "Install Altura OS 1.1" in the boot
   menu). Step by step: [docs/altura/install.md](../altura/install.md).

## Phones

**This ISO is for x86_64 PCs only and does not start on any phone.** Altura OS itself for phones is not
ready; the plan (a separate build per phone; for the Huawei Y9 2019 a Halium port) is in
[docs/altura/mobile-plan.md](../altura/mobile-plan.md).

For the Huawei Y9 2019 (JKM) there is a **separate release, the Altura Kernel for Huawei Y9 2019 1.0**
(`altura-y9-kernel-1.0`): our own build of that phone's Android kernel (4.9.148-altura) for EMUI 9.1
firmware with a GSI. Android keeps running on it; it is not Altura OS. It is a pre-release that was only
compiled, never booted on a phone. Release notes and flashing steps:
[docs/releases/altura-y9-kernel-1.0.md](altura-y9-kernel-1.0.md).

## Files in this release

| File | What it is |
|---|---|
| `AlturaOS-1.1-x86_64.iso` | The live and install image, BIOS and UEFI (hybrid: USB stick or DVD). Volume name `ALTURA_OS_1_1`. |
| `AlturaOS-1.1-x86_64.iso.part00`, `.part01`, … and `JOIN-ISO.txt` | Only if the ISO is larger than GitHub's 2 GiB per-file limit: the ISO in parts and how to join them. |
| `SHA256SUMS` | SHA-256 checksums of the release's files. |
| `AlturaOS-1.1-x86_64.iso.json` | Facts about the ISO: size, volume name, squashfs compression, kernel version. |
| `AlturaOS-1.1-x86_64.packages.txt` | Every Debian package in the image, with its version and source package. |
| `AlturaOS-1.1-x86_64.sources.txt` | Where the source of each part comes from (including the Broadcom wl driver's package). |
| `AlturaOS-1.1-x86_64.debian-sources.part00.tar`, … and `.debian-sources.txt` | The unchanged Debian source packages of every package in the image, and their list with SHA-256. |
| `waydroid-…-source.tar.gz` (and `libgbinder`, `libglibutil`, `python3-gbinder`) | The upstream source of the Waydroid versions in the image. |
| `config-6.18.70-altura`, `kernel-build.json`, `linux-6.18.70.tar.xz`, `kernel-source.txt` | Our kernel's configuration, how it was built, and its unmodified kernel.org source (GPL-2.0). |
| `linux-headers-6.18.70-altura_…_amd64.deb` | Kernel headers, for building extra kernel modules (DKMS). |
| `AlturaOS-1.1-sources.tar.xz` | The source of everything that is ours: desktop, Settings, boot splash, installer, build scripts. |
| Boot test files (`boot-test*`) | What the CI boot test saw: its result, screenshots and serial logs. |
| Install test files (`install-test*`) | What the CI install test saw: its result, the boot menu and desktop screenshots of the installed systems, and serial logs. |
| `NOTICE.txt` | Licences, and where the source of every part of the image is. |

Joining a split ISO: Windows `copy /b AlturaOS-1.1-x86_64.iso.part00 + AlturaOS-1.1-x86_64.iso.part01 AlturaOS-1.1-x86_64.iso`
(every part, in order); Linux `cat AlturaOS-1.1-x86_64.iso.part* > AlturaOS-1.1-x86_64.iso`. The SHA-256 of
the joined ISO is in `JOIN-ISO.txt`.

## Known limitations

- Not tested on any real PC, laptop or tablet. The Wi-Fi, Bluetooth, Settings and installer changes
  were tested with simulated network tools and in virtual machines only.
- Secure Boot must be off (our kernel is not signed for it).
- The Broadcom wl driver is built only for the Altura OS kernel; if you install another kernel, it is
  not rebuilt. It marks the kernel as "tainted" (it is not open source).
- Bluetooth devices that need a PIN or passkey must be paired with `bluetoothctl`. Pairing started from
  a phone is not answered.
- The installer's Cancel button works until the installer has checked the disks again and is about to
  change them; after that it is greyed out. Encrypted installation is not offered yet.
- On BIOS (Legacy) PCs, "Erase disk" writes an MBR partition table with one active partition; disks of
  2 TiB or more get GPT. On UEFI, free space inside an MBR extended partition cannot hold a new EFI
  partition, so the installer refuses it.
- Changing the lid and power button actions takes effect after a restart.
- No in-place upgrade from 1.0 (see above). Altura OS's own parts and the kernel change only with a new
  release; Debian's package updates can be installed from Settings or with `apt`.
- One taskbar, on the main screen only. No blur behind the Start menu and panels.
- Wine: not all Windows programs run; anti-cheat games do not. Waydroid: needs a first-use download of
  about 1 GB; NVIDIA graphics are limited. Apple Mac apps: not supported.

## Licences and source

The Linux kernel is GPL-2.0; its unmodified source is attached to this release. The Debian packages keep
their own licences; their unchanged source packages are attached too, and `NOTICE.txt` says where
everything else comes from. The Broadcom wl Wi-Fi driver is proprietary and redistributed unmodified under
Broadcom's licence (see `NOTICE.txt`). Altura OS's own code and artwork are in this repository under
`altura/` and in `AlturaOS-1.1-sources.tar.xz`. Altura OS is not made, endorsed or supported by Debian,
kernel.org, the Wine project, Waydroid, LineageOS, or any PC maker whose logo or name your firmware may
show.
