# Altura OS Mobile for Huawei Y9 2019 1.1 (experimental, not tested on a phone)

Pre-release `altura-os-y9-1.1`. Experimental. Read [docs/y9-os/INSTALL.md](../y9-os/INSTALL.md)
to the end before you change anything on your phone.

## Boot test result

> BOOT_TEST_RESULT

## What it is

Altura OS Mobile 1.1 is Altura OS (a Linux system, not Android) for the Huawei Y9 2019 (model
JKM, for example JKM-LX2) on EMUI 9.1 firmware. It is a kernel-swap, no-wipe build:

- the kernel `4.9.148-altura-os` with our small startup code built in goes into the `kernel`
  partition (after a verified full backup of that partition);
- the system lives in image files in `/data/altura/` (`rootfs.img`, 6 GiB; `home.img`, 2 GiB) or on
  a microSD card;
- the system is a Debian-based userland from Droidian's rolling package snapshot 101.20261023
  (mostly Debian 13 trixie packages, with some newer Debian packages such as glibc 2.43,
  base-files 13.8). It uses packages from Droidian's repository;
- the default session is Altura's shell in its phone layout on phoc; phosh is the automatic
  fallback session;
- Android (your GSI) stays installed. Putting your Android kernel back (power menu
  "Restart into Android", the to-android zip in `/data/altura/`, or fastboot) starts it again.

1.1 publishes **both** the Phosh and the Plasma Mobile editions. They share one base; the shell
is selected per edition. Phosh is the primary edition exercised in the QEMU boot test; Plasma
Mobile is the second real image. `boot_tested` stays false for both — see the boot test result
above.

## What was checked

These statements are all that this release claims. Every job named here passed in the workflow
run that built this release; the run is linked in `build-info.json` (`workflow_run`).

1. Built by GitHub Actions from pinned inputs: kernel source Iceows/android_kernel_huawei_kirin710-9
   @ 259fed3e43b6edada452e43cf008da7c86160277, AOSP GCC 4.9 @
   a9b70fc1b59747d1334677e539b2ef4c752a59a1, Debian snapshot 20261222T000000Z (startup code), and
   Droidian's rolling package snapshot 101.20261023 (system; a Debian-based snapshot with
   base-files 13.8 and glibc 2.43), verified with key F5E431F127AFEA50AB6C37037AC7CFDDA43098E0.
2. The kernel image header uses the same load addresses as the stock JKM-LX2 kernel. The image is
   smaller than the 25,165,824-byte kernel partition (its exact size in bytes is `kernel.size` in
   `build-info.json`). Do not resize the partition.
3. Halium's kernel config checker passes except the listed options; each one has a reason
   (`halium-check.txt`).
4. SELinux is switched off by the startup code when Altura OS Mobile starts. Altura OS Mobile 1.1
   has no mandatory access control. The kernel is not meant to run Android.
5. to 8. The QEMU results (startup-code scenarios, the 4.9 test kernel, the full boot) are in the
   boot test result at the top of these notes. Only results that passed are listed there. In the
   QEMU boot test, the services that wait for the Android container's hardware services
   (Bluetooth, sensors, Wi-Fi enable) are switched off for that boot, because QEMU has no phone
   vendor partition and they would otherwise retry forever.
9. The installer writes only the kernel partition, files in /data/altura and backup files on
   the microSD card (`Download/ExperienceUpdates/`: kernel backups, and home.img when you
   remove Altura OS; the PC script also puts a temporary copy of the zips in
   `Download/ExperienceUpdates/altura-pc` and deletes it afterwards), and backs up the
   whole kernel partition first (checked by static checks and sandbox tests, not on a phone). It
   never formats or wipes anything. Android's own files are not opened. Linux mounts the data
   partition read-write at each Altura boot, so filesystem metadata is written.
10. Removal and switching steps are documented; they are untested on a phone.

These layers guard against accidents and bugs. The Android container is privileged, so they are
not a barrier against a determined attacker running as root.

## What is not known

- Whether it starts on the Huawei Y9 2019 at all. No Y9 kernel of this project has ever been
  booted.
- Whether any hardware works: display, touch, GPU, Wi-Fi, Bluetooth, audio, calls, SMS, mobile
  data, camera, GPS, fingerprint, sensors, charging, suspend.
- It is not stable and not meant for daily use. There is no lock screen in 1.1.

## Before you start

- Install from the normal Harmony Recovery (ExperienceTWRP, release `twrp-jkm-lx2`) or any TWRP.
  **Internet Recovery is not required and is not a dependency**: the installer backs up your whole
  Android kernel to `/data/altura/backup` (and the microSD card) before it writes anything, and any
  recovery or a computer with fastboot can restore that backup if a kernel ever fails to boot.
- Battery at 50 % or more; an unlocked bootloader; TWRP.
- Copy the kernel backup to your PC before the first boot (mandatory).
- Never repartition or resize `kernel`; never flash any other partition; never use
  `fastboot erase`.
- If a stock eRecovery screen appears, choose nothing. Hold Power to turn the phone off, then
  hold Volume Down and plug in USB for fastboot.
- Follow the staged first use in INSTALL.md: facts, then a kernel-only test with a microSD card
  (your data partition is not touched), then the install.

Initial password: the installer shows a random password for the user `altura` and stores it in
`/data/altura/config/initial-password`. The rescue mode has an unauthenticated root telnet shell
on the USB network only.

## Assets

Each edition (Phosh and Plasma Mobile) ships the same set of zips; the Plasma Mobile edition zips
carry a `-plasma` marker in their names (e.g. `AlturaOS-Mobile-Y9-1.1-plasma-install.zip`) and
their own `SHA256SUMS-plasma`.

| asset | goes to | notes |
|---|---|---|
| `AlturaOS-Mobile-Y9-1.1-install.zip` | TWRP → installs to `kernel` + /data/altura | main installer (contains the to-android zip) |
| `AlturaOS-Mobile-Y9-1.1-rootfs-part1..N.zip` | microSD or internal storage, next to the install zip | read by the installer (or the PC script) |
| `AlturaOS-Mobile-Y9-1.1-to-android.zip` | TWRP → `kernel` | restores the backed-up Android kernel (also in /data/altura) |
| `AlturaOS-Mobile-Y9-1.1-to-altura.zip` | TWRP → `kernel` | writes kernels/altura.img |
| `AlturaOS-Mobile-Y9-1.1-remove.zip` | TWRP → `kernel`, then deletes Altura files (keeps backups) | |
| `AlturaOS-Mobile-Y9-1.1-kernel.img` | `kernel` partition (`fastboot flash kernel`) | also inside the install zip |
| `altura-y9-pc.sh` | PC | adb/fastboot route, `facts`, `logs` |
| `AlturaOS-Mobile-Y9-1.1-initramfs.cpio` | none (informational; already inside the kernel) | |
| `config-4.9.148-altura-os`, `kernel-build.json`, `halium-check.txt` | none | |
| `rootfs-packages.txt`, `build-info.json`, `qemu-results.json`, `qemu-altura-phone.png`, `qemu-phosh.png`, `qemu-logs.zip` | none | QEMU only |
| `altura-y9-os-1.1-changes.tar.gz`, `android_kernel_huawei_kirin710-9-259fed3e....tar.gz`, `initramfs-sources.tar`, `rootfs-sources-partK.tar`, `SOURCES.txt` | none | GPL sources and notes |
| `SHA256SUMS` | none | every asset |

Not released: the plan-B recovery_ramdisk image (workflow artifact only), `tests-modules.cpio`,
`Image-4.9-qemu`, and any zip that turns off Android's data encryption (see below).

Check the download with `sha256sum -c SHA256SUMS` before you copy anything to the phone.

## Android's data encryption stays on (no disable-encryption zip)

This release has **no** zip that turns off Android's data encryption ("DFE"). Altura OS Mobile
cannot read Android's own files on the data partition; it uses only its own `/data/altura` folder.
To share photos and files between Android and Altura OS Mobile, use the microSD card.

Why: the setting that switches encryption on is in a file on the vendor partition, which is
read-only (EROFS), checked at every start and on our never-touch list. Both of our Android 13/14
system images are read-only too (PixelOS 14 is EROFS, Pixel Experience 13 is ext4 with
`shared_blocks`), so TWRP cannot add a replacement file. A zip could only refuse on every build we
ship, so none was made. The research, the evidence and a prepared, unused build-time overlay for a
possible future PixelOS 14 build are in [docs/y9-dfe/README.md](../y9-dfe/README.md). That
material was never tested on a phone, and none of it is built or released by this workflow.

If such a build is ever made, using it would require **Format Data in TWRP, which erases
everything on the phone's internal storage** (back up first, including `/data/altura` and its
kernel backups), and undoing it would need Format Data again. Without encryption, anyone who holds
the phone can read every file on it, and a recovery wipe request (see "pending wipe" in
INSTALL.md) would no longer be stopped by TWRP's encryption check.

## Documentation

[Overview](../y9-os/README.md) · [Install](../y9-os/INSTALL.md) · [Switch](../y9-os/SWITCH.md) ·
[Remove](../y9-os/REMOVE.md) · [Reporting](../y9-os/REPORTING.md) ·
[Architecture](../y9-os/ARCHITECTURE.md)

## Source

GPL corresponding source is attached (kernel source tarball, our changes tarball, the startup
code's Debian source packages, the system's source packages with `SOURCES.txt`, which lists every
package as fetched or missing with a reason). `android-system-gsi-28` is a repackaged prebuilt
Halium 9 / LineageOS image; `SOURCES.txt` points to its upstream sources. Build scripts:
`scripts/y9-os/`, `scripts/y9-kernel/`; workflow `.github/workflows/altura-os-y9.yml`.
