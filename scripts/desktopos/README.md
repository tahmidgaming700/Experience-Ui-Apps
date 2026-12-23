# Experience Desktop OS: ISO pipeline

Experience Desktop OS (version in `desktop-os/VERSION`, now 1.0.1) is the BlissOS 16.9.7 FOSS ISO (Android 13, x86_64, no Google apps) remastered
with Experience Desktop (`com.experience.desktopos`), Experience apps and Experience branding. Everything
here runs unprivileged: the system image is edited with `debugfs`, never mounted.

| File | What it does |
|---|---|
| `remaster.sh` | base ISO + signed APKs + branding output -> `ExperienceDesktopOS-<version>-x86_64.iso`, manifest, sources tarball, `SHA256SUMS`, `checks/` |
| `sysimg.py` | plan / edit / verify the ext4 `system.img` (remove, install, label, replace files, the one property override, `ro.adb.secure=1`, append `ro.experience.*` properties) |
| `fonts_prune.py` | drop the families of `fonts_customization.xml` whose font files `remove.txt` removes |
| `cpio_patch.py` | replace or delete members of `initrd.img` / `install.img` (gzip newc cpio) keeping everything else byte for byte |
| `brand_boot.py` | text changes in the initrd `/init` banner, `00-ver`, the installer (labels, GRUB-only UEFI choice) and its GRUB template |
| `manifest.py`, `NOTICE.in` | manifest JSON; licence, security and source notice (also in the sources tarball; `desktop-os/third-party-sources.txt` is appended) |
| `kernel_source.sh`, `ikconfig.py` | GPL source of the (unmodified) base kernel: `git archive` of the commit in `desktop-os/base.lock` and of its git submodules (KernelSU), plus the config embedded in the kernel |
| `boottest.sh`, `boottest.py` | boot the ISO in QEMU (KVM, or TCG with longer limits), grade the milestones, the adb check and that Experience Updater is a system app; `--menu-shots` screenshots the BIOS and UEFI boot menus |
| `version.py` | reads `desktop-os/VERSION`, the one source of the product version (ISO name, volume id, `ro.experience.desktop.version`, boot menus, installer folder `android-<version>`) |
| `make_branding.py` | (branding) GRUB theme, isolinux backgrounds, boot animation, wallpapers, console banner |

Inputs in `desktop-os/`: `VERSION` (the product version), `base.lock` (the exact base and the source pins: kernel, KernelSU, installer,
BlissOS manifest), `apps.txt`, `remove.txt`, `third-party-sources.txt` (GPL programs of the base and where
their source is), `overlay/` (copied into the system image as is) and `boot/` (GRUB `grub.cfg` and
`android.cfg`, isolinux).

## What remaster.sh does

1. Checks the base ISO's size and SHA-256 against `base.lock`; extracts it with xorriso; unpacks
   `system.efs` (EROFS) with `fsck.erofs --extract`.
2. `system.img` (4718592000 bytes, ext4, system-as-root): removes every path of `remove.txt` (each must
   exist), installs the APKs of `apps.txt` as `/<dir>/<Name>/<Name>.apk` and the files of `overlay/`
   (files 0644, directories 0755, root:root, `security.selinux` = `u:object_r:system_file:s0`, the label
   the base gives its own apps), replaces every `bootanimation.zip` the base has (`/system/media/`) keeping
   its mode, owner and label, rewrites `/system/product/etc/fonts_customization.xml` without the
   families of removed fonts (`fonts_prune.py`, report in `checks/fonts-customization.json`), sets
   `ro.adb.secure=1` in every prop file that defines it (the base's adbd listens on TCP 5555 and let any
   computer in without authorization; this is the only base property changed, and `sysimg.py` refuses
   any other; adbd still starts, because init turns adb on for debuggable builds), and appends `ro.experience.desktop.version=<version>` and
   `ro.experience.desktop.base=BlissOS-16.9.7-foss-20241011` to `/system/build.prop` (`ro.build.*` and
   fingerprints stay the base's). Then `e2fsck -fy` (log in `checks/e2fsck-after-edit.log`), a read-only
   `e2fsck -fn` and `sysimg.py verify` (every removal, file content, mode, owner, label and property).
3. Free blocks are zero-filled (`e2image -ra`) and the image keeps the base's size: the zeros cost
   nothing in the squashfs, and the installer copies `system.img` as it is (no `resize2fs -M`; the free
   space inside is about the base's 560 MiB plus what the removals free, minus what is installed;
   `checks/system-image-free.txt` has the exact figure).
4. `system.img` goes into `system.sfs` (squashfs, 1 MiB blocks, zstd level 19 by default: on the real
   base 1704 MB against 1625 MB with xz, and about 8x faster to decompress, which the live system does
   for every read; `--sfs-comp xz` for the smaller one), which the base initrd mounts before
   `system.efs`; `system.efs` is dropped from the ISO (GitHub release assets must stay under 2 GiB).
5. initrd `/init`: the BlissOS ASCII art and tagline become `banner.txt` (GPL header and credits kept);
   `scripts/00-ver` names the OS. `install.img`: EFI/volume label `ExperienceDesktop`, the GRUB
   template installed systems get (made from `desktop-os/boot/android.cfg`, without the live menu's
   entry for an installed system), and rEFInd deleted (its icons and themes are other systems' logos;
   the installer then offers GRUB only on UEFI). `checks/install-img.txt` lists what is left.
6. Boot menus from `desktop-os/boot/` (templates: `@VERSION@` is filled in from `desktop-os/VERSION`; default entry "Experience Desktop OS <version> (Live)" with
   `PC_MODE=1 quiet`, GRUB timeout 5 s, isolinux 5 s), the branding GRUB theme replaces the base's whole
   theme, isolinux backgrounds, `/.disk/info`. `efi.img` holds only EFI binaries (checked every build).
7. xorriso rebuilds both boot paths exactly like the base: BIOS isolinux (no emulation, boot-info-table,
   the base's own isohybrid MBR) and UEFI `efi.img` with GPT (`-isohybrid-gpt-basdat`), volume id
   `EXPERIENCE_DESKTOP_<version, dots as underscores>` (`EXPERIENCE_DESKTOP_1_0_1`); the result is checked with `-report_el_torito` / `-report_system_area`
   and by reading files back. An ISO of 2 GiB or more fails unless `--split`.

8. Sources tarball: our initrd/installer scripts with the base versions, the remaster tooling,
   `desktop-os/`, the workflow and the Experience app sources (`apps/experience-suite`, no build
   outputs); `NOTICE.txt` with the source of every GPL program of the base.

Timestamps come from `SOURCE_DATE_EPOCH` (default: the last commit), so the same inputs give the same
system image.

## Boot test

`boottest.sh --iso ISO --out DIR` boots the ISO's kernel and initrd with the live entry's command line plus
`HWACCEL=0 console=ttyS0 androidboot.console=ttyS0 androidboot.enable_console=1` (QEMU's emulated VGA has
no GPU acceleration; the base is a userdebug build whose init offers a console shell on the serial port).
The ISO is the CD-ROM where the initrd finds `system.sfs`. Milestones: kernel booted, initrd found the
system, Android init (console shell answered), `sys.boot_completed=1`, resumed activity in
`com.experience.desktopos`, and the shell's window holding the input focus (all three last ones are needed
to pass; an "isn't responding" dialog or a home-app chooser in front fails), plus the check `adb_auth_required`
(`ro.adb.secure=1`, and an adb CONNECT sent to the guest's TCP 5555 through a QEMU port forward is answered
with AUTH, or nothing listens there). Screens come from QMP `screendump`
(periodic ones stop early so milestone and final screens always fit); logcat, dmesg and getprop are read
through the console. After grading, Settings is opened once for an informational `window_open` screen.
The boot menus are not part of this boot; `--menu-shots` first starts the ISO from the CD-ROM with SeaBIOS
and with OVMF only to screenshot the isolinux and GRUB menus (an arrow key stops their countdown).
`boot-test.json` and `boot-test.md` say exactly what was seen.

## Tests

`tests/desktopos/test_remaster.py` builds a small mock of the base ISO (ext4 system image with SELinux
labels inside EROFS, initrd/installer cpio archives, isolinux + efi.img) and runs `remaster.sh` end to end;
`tests/desktopos/test_boottest.py` covers the boot test's parsing and grading.
