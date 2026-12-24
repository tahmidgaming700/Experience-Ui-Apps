# Altura OS

Altura OS is a desktop operating system for 64-bit PCs in the Experience UI design language (frosted
glass, rounded shapes, soft gradients, dark by default). Version 1.1 is a **pre-release** for x86_64
PCs. **It has not been tested on any real PC; only in QEMU virtual machines.**

It is a Linux system. It is not based on Android and is not Android:

| Layer | What it is | Who makes it |
|---|---|---|
| Kernel | Linux 6.18.70 (longterm), unmodified kernel.org source, built by our CI with our configuration | kernel.org source; configuration and build: us |
| System and apps | Debian 13 "trixie" packages, unchanged | Debian |
| Desktop | `altura-shell` on the labwc compositor: taskbar, Start menu, quick settings (with Wi-Fi and Bluetooth lists), notifications, Altura OS Settings | us |
| Installer | "Install Altura OS" (`altura/installer`): GTK 4 window and a backend that partitions, copies and installs GRUB | us |
| Boot animation | Glass boot splash that shows the PC maker's own firmware logo (or the maker's name, or a picture the user chose) | us |
| Look | Altura OS mark, wallpapers, window theme | us |
| Windows programs | Wine (Debian package) | the Wine project |
| Android apps | Waydroid container (downloads Android images on first use) | the Waydroid project |

## Documents

- [Release notes for 1.1](../releases/altura-os-1.1.md): the problems reported on 1.0 and what changed, requirements, files, limitations.
- [Release notes for 1.0](../releases/altura-os-1.0.md): the first release.
- [Install guide](install.md): try it live, install to a disk, Secure Boot, troubleshooting.
- [Apps](apps.md): Linux apps, Windows programs (Wine), Android apps (Waydroid), and what does not work.
- [Boot splash](boot-splash.md): how the glass maker-logo boot animation works, and how to turn it off.
- [Phones](mobile-plan.md): research and plan; phones are not part of 1.1.

## Where the source is

| Path | What |
|---|---|
| `altura/VERSION` | The version (`1.1`). |
| `altura/branding/` | The Altura OS mark and colour palette, drawn by `make_branding.py`. |
| `altura/shell/` | The desktop shell, Altura OS Settings, file handlers for `.exe` and `.apk`, labwc configuration, wallpapers. |
| `altura/brandboot/` | The boot splash: `altura-brandglass` (C), the Plymouth theme `altura-glass`, initramfs hooks, `altura-set-boot-logo`. |
| `altura/installer/` | The installer: window (`ui/`), backend (`backend/`, partitioning, copy, configuration, GRUB), automated install for tests. |
| `altura/rootfs/` | Package list, Wi-Fi driver pin (`drivers.txt`), files and hooks added to the image. |
| `altura/kernel/` | Kernel version lock (`kernel.lock`), the Debian starting configuration, our config fragments. |
| `scripts/altura/` | Build scripts (kernel, image, ISO, boot test, install test). |
| `tests/altura/` | Tests for all of the above. |
| `.github/workflows/altura-os.yml` | The build: kernel, image, boot test, install test, publish. |

## How a release is made

Only GitHub Actions builds and publishes Altura OS (workflow `altura-os.yml`, started by hand):

1. **kernel**: downloads the kernel.org source, checks its SHA-256 and kernel.org's PGP signatures,
   starts from Debian 13's kernel configuration, adds our fragments, builds the Debian packages and
   boots the result once in QEMU.
2. **image**: assembles a Debian 13 root file system from a fixed snapshot.debian.org date, installs our
   kernel, desktop and boot splash, and makes the hybrid BIOS/UEFI ISO.
3. **boot-test**: starts the ISO in QEMU/KVM and checks what the image reports on the serial port
   and what its screenshots show (boot splash, desktop).
4. **install-test**: installs the ISO with its own installer onto a blank virtual disk (UEFI and BIOS),
   then starts the installed disk alone and checks that the boot menu stays on screen with its
   countdown and that the desktop starts.
5. **publish**: only if both tests passed, creates a GitHub pre-release (tag `altura-os-<version>`,
   for example `altura-os-1.1`) and writes the boot and install test results into the release notes. It refuses to run if the tag or a release
   with that name already exists. The release also carries the source of everything in the image
   (kernel.org tarball, Debian source packages, Waydroid source, our own code).

## Honesty rules for Altura OS

- No logos or artwork of other companies in the repository or the ISO. A PC maker's logo is only read
  at boot from that PC's own firmware.
- No fingerprint or identity spoofing of any kind.
- We say what was tested and how. Today that is: unit tests, and QEMU virtual machines. Not real PCs,
  not phones.
- Windows programs: many run under Wine, not all; anti-cheat games do not. Android apps run in the
  Waydroid container, which downloads its Android images on first use. Apple Mac apps are not
  supported.
