# Altura OS

Altura OS is a desktop operating system for 64-bit PCs in the Experience UI design language (frosted
glass, rounded shapes, soft gradients, dark by default). Version 1.0 is a **pre-release** for x86_64
PCs. **It has not been tested on any real PC; only in QEMU virtual machines.**

It is a Linux system. It is not based on Android and is not Android:

| Layer | What it is | Who makes it |
|---|---|---|
| Kernel | Linux 6.18.70 (longterm), unmodified kernel.org source, built by our CI with our configuration | kernel.org source; configuration and build: us |
| System and apps | Debian 13 "trixie" packages, unchanged | Debian |
| Desktop | `altura-shell` on the labwc compositor: taskbar, Start menu, quick settings, notifications, Settings | us |
| Boot animation | Glass boot splash that shows the PC maker's own firmware logo | us |
| Look | Altura OS mark, wallpapers, window theme | us |
| Windows programs | Wine (Debian package) | the Wine project |
| Android apps | Waydroid container (downloads Android images on first use) | the Waydroid project |

## Documents

- [Release notes for 1.0](../releases/altura-os-1.0.md): what is in it, requirements, files, limitations.
- [Install guide](install.md): try it live, install to a disk, Secure Boot, troubleshooting.
- [Apps](apps.md): Linux apps, Windows programs (Wine), Android apps (Waydroid), and what does not work.
- [Boot splash](boot-splash.md): how the glass maker-logo boot animation works, and how to turn it off.
- [Phones](mobile-plan.md): research and plan; phones are not part of 1.0.

## Where the source is

| Path | What |
|---|---|
| `altura/VERSION` | The version (`1.0`). |
| `altura/branding/` | The Altura OS mark and colour palette, drawn by `make_branding.py`. |
| `altura/shell/` | The desktop shell, Altura OS Settings, file handlers for `.exe` and `.apk`, labwc configuration, wallpapers. |
| `altura/brandboot/` | The boot splash: `altura-brandglass` (C), the Plymouth theme `altura-glass`, initramfs hooks. |
| `altura/kernel/` | Kernel version lock (`kernel.lock`), the Debian starting configuration, our config fragments. |
| `scripts/altura/` | Build scripts (kernel, image, ISO, boot test). |
| `tests/altura/` | Tests for all of the above. |
| `.github/workflows/altura-os.yml` | The build: kernel, image, boot test, publish. |

## How a release is made

Only GitHub Actions builds and publishes Altura OS (workflow `altura-os.yml`, started by hand):

1. **kernel**: downloads the kernel.org source, checks its SHA-256 and kernel.org's PGP signatures,
   starts from Debian 13's kernel configuration, adds our fragments, builds the Debian packages and
   boots the result once in QEMU.
2. **image**: assembles a Debian 13 root file system from a fixed snapshot.debian.org date, installs our
   kernel, desktop and boot splash, and makes the hybrid BIOS/UEFI ISO.
3. **boot-test**: starts the ISO in QEMU/KVM and checks what the image reports on the serial port
   and what its screenshots show (boot splash, desktop).
4. **publish**: only if the boot test passed, creates a GitHub pre-release (tag `altura-os-1.0`) and
   writes the boot test result into the release notes. It refuses to run if the tag or a release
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
