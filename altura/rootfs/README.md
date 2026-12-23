# Altura OS image pipeline

How the Altura OS 1.0 live ISO is built and tested. The scripts live in `scripts/altura/`; this
directory holds what goes into the image.

```
altura/rootfs/
  packages.txt      Debian 13 packages of the image (plus altura/shell/deps.txt and altura/brandboot/deps.txt)
  snapshot.txt      snapshot.debian.org timestamp, Debian keyring pin, Waydroid repo + key pin, Flathub
  keys/waydroid.gpg Waydroid apt repository key (fingerprint pinned in snapshot.txt)
  flatpak/          Flathub .flatpakrepo (carries Flathub's signing key)
  overlay/          files copied into the image (live session, login screen, boot test, installer launcher)
  hooks/*.sh        run inside the image chroot, in name order
altura/installer/root/   Calamares configuration (copied into the image)
altura/iso/NOTICE.txt    licences and notices (release asset)
```

## Build

Needs a Debian/Ubuntu x86_64 machine with root, about 15 GB of free disk, network access, and
`mmdebstrap squashfs-tools xorriso dosfstools mtools gcc make libc6-dev python3-pil gpg curl`.

```sh
# 1. the kernel (see altura/kernel/README.md)
scripts/altura/kernel/build.sh /tmp/kernel-out
# 2. root file system: Debian 13 from the pinned snapshot + our kernel and components
sudo ALTURA_KERNEL_DEBS=/tmp/kernel-out scripts/altura/build_rootfs.sh /tmp/altura/rootfs /tmp/altura/out
# 3. ISO
sudo scripts/altura/build_iso.sh /tmp/altura/rootfs /tmp/altura/out
# 4. boot test (QEMU; KVM if available, otherwise very slow TCG)
python3 scripts/altura/boottest.py --iso /tmp/altura/out/AlturaOS-1.0-x86_64.iso --out /tmp/altura/boot-test
```

`build_rootfs.sh` stage 1 (`ALTURA_STAGE=base`) is mmdebstrap only (network); stage 2
(`ALTURA_STAGE=customize`, `scripts/altura/customize_rootfs.sh`) is offline:

1. installs the Altura OS kernel `.deb` and checks that no Debian `linux-image` is installed
   (an apt pin also blocks Debian's kernel metapackages later); checks that the Waydroid
   packages have the versions and SHA-256 pinned in `snapshot.txt`;
2. `make install DESTDIR=<root>` for `altura/shell` and `altura/brandboot` (`STATIC=0`:
   `altura-brandglass` uses the image's own Debian C library, and is test-run inside the image);
3. copies `overlay/`, the installer configuration, the Flathub file and the Waydroid key;
4. builds the GRUB theme (also used by installed systems);
5. runs `hooks/*.sh` in the chroot: identity (os-release, hostname, locale), the live user,
   app support (Flathub remote, apt sources, caches), services (greetd, boot test unit, brand
   boot splash `install-hook.sh --no-initramfs`), cleanup (also removes mmdebstrap's apt and
   dpkg settings, so the finished system checks Release file expiry again);
   then checks, offline with apt's simulation, that the `grub-pc` and `grub-efi-amd64` packages
   the installer installs find all their dependencies in the image (`ucf`, for example);
6. rebuilds the initramfs once (live-boot, Plymouth with the `altura-glass` theme,
   `altura-brandglass` in init-top);
7. writes `AlturaOS-1.0-x86_64.packages.txt` (package, version, architecture, source package,
   source version) and `AlturaOS-1.0-x86_64.sources.txt`.

`ALTURA_APT_CACHE=<dir>` keeps downloaded `.deb` files between runs. `ALTURA_MIRROR=deb.debian.org`
builds from the normal Debian mirror instead of the snapshot (versions may then be newer).

## Decisions

- **Package sources**: everything Debian comes from one snapshot.debian.org timestamp
  (`snapshot.txt`), so a rebuild gets the same versions and the GPL sources stay downloadable
  from the same place. The Debian archive keyring is pinned by sha256 (the host's keyring may be
  too old for trixie). The finished image points apt at the normal Debian mirrors and
  security.debian.org, so installed systems get updates.
- **No Recommends in the image**: the package list is explicit; Recommends are not installed
  at build time. The finished system uses apt's normal Debian defaults (Recommends are installed
  with packages the user adds).
- **Waydroid**: from the Waydroid project's repository (`repo.waydro.id`, suite `trixie`
  exists; key fingerprint `7CE0331F71E0A238BB1002D70E406D181DCEE19C`), at exact versions pinned
  in `snapshot.txt` with the SHA-256 of each `.deb` (the repository keeps older versions). The Android images are
  not downloaded at build time; Waydroid fetches them (LineageOS-based, about 1 GB) when the
  user sets it up. Altura OS itself is not Android.
- **Wine**: Debian's Wine 10.0 with `wine64` and `wine32:i386` (i386 multiarch), because many
  Windows installers and programs are 32-bit. 32-bit OpenGL (`libgl1-mesa-dri:i386`) is left
  out to save space, so 32-bit 3D programs will not work. Wine runs many, not all, Windows
  programs; games with anti-cheat usually do not work.
- **Browser**: Firefox ESR (Debian's build, Wayland-native).
- **Apps**: Files (Nautilus), Text Editor, Calculator, Image Viewer (Loupe), Celluloid (video),
  Papers (PDF), File Roller, Disks, Software (GNOME Software with the Flatpak plugin only, for
  Flathub apps), foot terminal.
- **Printing**: CUPS + cups-browsed (driverless network printers appear in print dialogs). There
  is no printer page in Settings; the CUPS web page is http://localhost:631.
- **Live session**: live-boot (no live-config). The live user `altura` (uid 1000, password
  `altura`) logs in automatically through greetd's `initial_session`; it may use sudo and polkit
  without a password (`/etc/sudoers.d/altura-live`, `/etc/polkit-1/rules.d/49-altura-live.rules`).
- **Login screen** (installed systems): greetd + gtkgreet inside the cage kiosk compositor, all
  Debian packages. `/usr/libexec/altura/greetd-launch` picks the live configuration only when the
  kernel command line has `boot=live` and the live user exists.
- **Installer**: Calamares 3.3 with our configuration (`altura/installer`). It copies the live
  squashfs, removes the live user and the live-only files (`installer-target-setup`), installs
  `grub-efi-amd64` or `grub-pc` from copies kept in the image (no network needed), removes
  live-boot, rebuilds the initramfs and installs GRUB (with the EFI fallback path). No GeoIP
  lookup. **The installer has not been run end to end yet** (see "Not verified").
- **Secure Boot**: not supported. The kernel is not signed for Secure Boot and no shim is
  shipped; Secure Boot must be disabled in the firmware.
- **Squashfs**: zstd level 19 by default; xz is available (`ALTURA_SQUASHFS_COMP=xz`). Measured
  on the same root file system: xz gave a 1.24 GB squashfs (1.41 GB ISO) and reached "systemd
  ready" after 122 s in QEMU TCG; zstd -3 gave 1.58 GB (1.75 GB ISO) and 75-81 s. zstd
  decompresses much faster at any level and the ISO stays under 2 GiB, so zstd -19 is used
  (smaller than -3, same decompression speed).
- **Initramfs**: Debian's default `MODULES=most` with zstd. Because the GPU firmware packages are
  installed, the live initrd is large (about 125 MB: amdgpu and NVIDIA GSP firmware make up most
  of it), so that the boot splash can use the real GPU driver early.

## Boot test

`scripts/altura/boottest.py` boots the real ISO in QEMU (through GRUB, not with `-kernel`):

- QEMU gets the SMBIOS OEM string `altura.boottest=1`; only then does the ISO's `grub.cfg` add
  and select the hidden "boot test" entry (kernel arguments `altura.boottest=1`, a serial
  console and `plymouth.ignore-serial-consoles`). On real PCs the entry does not appear.
- `altura-boottest.service` (only with `altura.boottest=1`) writes `ALTURA-BT <key> <value>` lines
  to `/dev/ttyS0`. Its `ExecStartPre` (`altura-boottest --early`, ordered before
  `plymouth-quit.service`) reports `plymouth_running` (`plymouth --ping`) and `plymouth_unit`;
  the main run reports `start kernel cmdline os_release brand_vendor brand_product brand_logo
  brand_frames plymouth_theme binderfs flatpak waydroid_installed systemd_ready failed_units
  shell_ready shell_alive wine wine32 shell_alive_end done` (`shell_alive*`: the shell process,
  not only its ready file). While it waits for the desktop it also writes `ALTURA-LOG`
  diagnostics (sessions, processes, greetd and user journal) every 10 minutes and on timeout.
- Run `uefi` (full): OVMF (provides a BGRT logo like a PC maker's firmware), ISO as a USB stick,
  SMBIOS maker/model "Example Maker" / "Example Laptop 14" (made-up test values). Expected:
  `brand_vendor=Example Maker`, `brand_logo=bgrt`, `plymouth_theme=altura-glass`,
  `plymouth_running=yes`, `shell_ready=1.0`, `shell_alive=yes`, `wine=ok`, `binderfs=ok`,
  `flatpak=flathub`, Waydroid installed, `systemd_ready=running` (`degraded` fails unless every
  failed unit is allowed with `--allow-failed-unit`), the kernel command line of the default
  "Live" entry, at least one screenshot of the boot splash (not black and not GRUB: its border
  must differ from the GRUB menu screenshot's) and a desktop screenshot that is not blank.
- Run `bios` (short): SeaBIOS, ISO as a CD, expected `brand_logo=fallback`; stops at the desktop.
  Splash screenshots are reported there, not required.
- Screenshots: GRUB menu, up to 6 boot splash frames, desktop, Start menu (Super key sent over
  QMP), final screen. Output: `boot-test.json`, `boot-test.md`, PNGs, serial logs.

Without KVM, QEMU's TCG emulation is used (slow, deadlines x4) with the CPU model
`max,avx=off,avx2=off,fma=off,f16c=off,smap=off,pku=off`, because of two TCG problems seen here
that do not happen with KVM on a real CPU: Mesa's llvmpipe (software OpenGL, used by the
compositor in a VM without 3D) segfaulted when LLVM generated AVX2/FMA code, and Wine's
user-mode `iretq` faulted as a supervisor access with SMAP enabled. The CI workflow uses KVM
with `-cpu host`.

## Not verified

- Nothing has run on a real PC; only QEMU.
- The Calamares installation has not been run end to end.
- The ISO written to a real USB stick, real firmware logos, real GPUs, Wi-Fi, sound, printers.
