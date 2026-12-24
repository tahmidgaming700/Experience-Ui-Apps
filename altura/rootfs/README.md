# Altura OS image pipeline

How the Altura OS live ISO is built and tested. The scripts live in `scripts/altura/`; this
directory holds what goes into the image.

```
altura/rootfs/
  packages.txt      Debian 13 packages of the image (plus altura/{shell,brandboot,installer}/deps.txt)
  snapshot.txt      snapshot.debian.org timestamp, Debian keyring pin, Waydroid repo + key pin, Flathub
  drivers.txt       out-of-tree Wi-Fi driver built at image build time (Broadcom wl), build-only packages
  keys/waydroid.gpg Waydroid apt repository key (fingerprint pinned in snapshot.txt)
  flatpak/          Flathub .flatpakrepo (carries Flathub's signing key)
  overlay/          files copied into the image (live session, login screen, boot test, Wi-Fi
                    driver fallback, rfkill check, GRUB defaults, installer start-up)
  hooks/*.sh        run inside the image chroot, in name order
altura/installer/        Altura OS's own installer (make install DESTDIR=<root>; deps.txt)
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
   (an apt pin also blocks Debian's kernel metapackages later); builds the Broadcom `wl` Wi-Fi
   module against the kernel's headers `.deb` (also from `ALTURA_KERNEL_DEBS`), then removes the
   headers and the build-only compiler packages again (see "Wi-Fi hardware"); checks that the
   Waydroid packages have the versions and SHA-256 pinned in `snapshot.txt`;
2. `make install DESTDIR=<root>` for `altura/shell` and `altura/brandboot` (`STATIC=0`:
   `altura-brandglass` uses the image's own Debian C library, and is test-run inside the image);
3. copies `overlay/`, then `make install DESTDIR=<root>` for `altura/installer` (so the
   installer's files win), the Flathub file and the Waydroid key;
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
- **Installer** (1.1): Altura OS's own installer (`altura/installer`), not Calamares. Calamares,
  `qt6-wayland` and `qt6-svg-plugins` (needed only by Calamares) are gone from the image. The
  installer's own packages are in `altura/installer/deps.txt` (merged into the package list by
  `build_rootfs.sh`, like the shell's and brand splash's); `customize_rootfs.sh` runs
  `make -C altura/installer install DESTDIR=<root>` after copying the overlay. The overlay keeps
  the installer-neutral start-up pieces: the "Install Altura OS" desktop entry
  (`Exec=altura-installer`) and `altura-live-installer(.service)` for the boot entry
  `altura.install=1`, which runs `/usr/bin/altura-installer --as-root --wayland-socket <path>`;
  `/usr/bin/altura-installer` itself comes from `altura/installer`. The GRUB packages it
  installs offline stay in `/usr/share/altura/installer/debs` (checked at build time).
- **Boot menu** (1.1): the menu is always shown for 5 seconds, on the live ISO
  (`make_grub_cfg.py`: `timeout=5`, `timeout_style=menu`, UEFI and BIOS) and on installed
  systems (`overlay/etc/default/grub.d/altura.cfg`: `GRUB_TIMEOUT=5`,
  `GRUB_TIMEOUT_STYLE=menu`, `GRUB_RECORDFAIL_TIMEOUT=5`, `GRUB_DISABLE_OS_PROBER=false`,
  `GRUB_GFXMODE=auto,1024x768,800x600`). The installer's drop-in
  `/etc/default/grub.d/zz-altura-installer.cfg` (sourced last) repeats exactly these values as a
  safety net against other files, and adds the kernel command line; keep the two in step. The theme's layout is
  computed in `make_grub_theme.py` (`layout()`) and tested for 800x600 up to 1920x1080
  (1366x768 included): every part on screen, nothing overlapping, 5 menu entries without
  scrolling. See "GRUB menu not shown (1.0)" below for what is known about the user report.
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

## Wi-Fi hardware

### The reporting user's 2013 laptop

The 1.1 report came from a 2013 15.6" laptop (Intel Haswell-ULT, Insyde UEFI firmware, 1366x768
panel). Public hardware probes of that model on linux-hardware.org (checked 2026-12-24; probes
[011165485f](https://linux-hardware.org/?probe=011165485f),
[0fd8fe7c1f](https://linux-hardware.org/?probe=0fd8fe7c1f),
[126874ad19](https://linux-hardware.org/?probe=126874ad19),
[215f1b7db3](https://linux-hardware.org/?probe=215f1b7db3),
[962ee01b20](https://linux-hardware.org/?probe=962ee01b20),
[ada1f9c8c7](https://linux-hardware.org/?probe=ada1f9c8c7),
[553ca692da](https://linux-hardware.org/?probe=553ca692da)) show:

- Wi-Fi: Qualcomm Atheros QCA9565 / AR9565, PCI `168c:0036` (subsystem `11ad:0642`), driver
  `ath9k`, "works" on Debian 12, Ubuntu-based, Fedora-based and other distributions (kernels
  6.1 to 7.2). `ath9k` needs no firmware file. One probe (553ca692da) lists no Wi-Fi device at
  all (card absent, disabled in the firmware setup, or hidden).
- Bluetooth (same combo card): Atheros AR3012, USB `04ca:300b`, drivers `ath3k`/`btusb`,
  firmware `ar3k/*` from `firmware-atheros`.
- Wired: Broadcom BCM57786 (`tg3`). Firmware: Insyde.
- Other cards sold in laptops of that family and age (and as replacements): Broadcom BCM43142
  (`14e4:4365`, only the proprietary `wl` driver supports it; its Bluetooth part needs a
  Broadcom `BCM43142A0*.hcd` patch file that Debian does not ship — `firmware-brcm80211` has
  only two other `.hcd` files — so Bluetooth may stay off), Intel
  Wireless 7260 (`8086:08b1`, `iwlwifi`/`iwlmvm` + `firmware-iwlwifi`, Intel Bluetooth firmware
  in the same package), Realtek RTL8723BE / RTL8188EE (`10ec:b723` / `10ec:8179`,
  `rtl8723be` / `rtl8188ee` + `firmware-realtek`, Realtek Bluetooth `rtl_bt/*` in the same
  package).

So on that laptop the Wi-Fi hardware almost certainly has a working free driver, and the 1.0
image had it (`ath9k`) — the likely reasons Wi-Fi "did not work" are the desktop (1.0 had only
an on/off toggle and no network list, user issue 3, fixed in altura/shell) and/or the rfkill
problem below. Nothing of this was verified on that laptop.

### What the image contains

- Kernel (checked in the built `config-6.18.70-altura`): `ATH9K` (+`ATH9K_PCI`, `ATH9K_HTC`),
  `ATH10K_PCI`, `ATH11K_PCI`, `ATH12K`, `IWLWIFI` + `IWLDVM` + `IWLMVM` (+`IWLMLD` in the current
  configuration), `RTLWIFI` with `RTL8723BE`, `RTL8188EE`, `RTL8192CE/EE`, `RTL8821AE`, `RTW88`
  (8723DE/8821CE/8822BE/8822CE), `RTW89` (8852AE/BE/CE), `B43` (+BCMA/SSB), `B43LEGACY`,
  `BRCMSMAC`, `BRCMFMAC` (PCIe/USB/SDIO), `MT76x0E/x2E`, `MT7615E`, `MT7921E`, `MT7925E`,
  `MT7996E`, `RT2800PCI/USB`, `RTL8XXXU`, Bluetooth `BTUSB` (+RTL/BCM/MTK), `BT_ATH3K`,
  `BT_INTEL`, `BT_RTL`, `BT_BCM`, all as modules. (`MT7603E` is not set; a kernel-config
  change, not part of this directory.)
- Firmware packages (`packages.txt`): `firmware-iwlwifi`, `firmware-atheros`,
  `firmware-ath9k-htc`, `firmware-realtek`, `firmware-brcm80211`, `firmware-mediatek`,
  `firmware-libertas`, `firmware-misc-nonfree`, `firmware-intel-misc`, `firmware-carl9170`,
  `firmware-zd1211`, plus `wireless-regdb`, `iw`, `rfkill`, `wpasupplicant`. Not included:
  `firmware-ipw2x00` (asks a licence question through debconf; 2003-2006 cards) and b43
  firmware (`firmware-b43-installer` downloads it from a third-party site at install time;
  cannot be redistributed) — b43-only chips use the `wl` fallback instead.
- **Broadcom `wl`** (`drivers.txt`): Debian 13's own `broadcom-sta` (6.30.223.271-26) does not
  build on Linux 6.15+ (kbuild dropped `EXTRA_CFLAGS`, so its include paths are lost:
  `typedefs.h: No such file`). The trixie-backports version 6.30.223.271-30~bpo13+1 (also
  Debian, non-free) builds on 6.18.70 unchanged (tried here against
  `linux-headers-6.18.70-altura` with gcc 13; the image build uses Debian's gcc 14). Stage 1
  downloads exactly that `.deb` (sha256 pinned) and installs the build-only packages
  (`gcc make libelf1t64`, recorded in `/var/lib/altura-build/build-only.list`); stage 2 installs
  the kernel headers `.deb`, builds `wl.ko` from the unpacked source (the package itself is never
  installed, so its `/etc/modprobe.d/broadcom-sta-dkms.conf`, which blacklists `b43`, `bcma`,
  `ssb`, `brcmsmac`, `brcm80211` and `b44` for every PC, never lands), installs it to
  `/lib/modules/<kver>/updates/dkms/wl.ko`, runs `depmod`, then purges the headers and exactly
  the build-only packages (apt's simulation must remove nothing else) and fails if `gcc`/`make`
  are still there. **Decision: no DKMS and no compiler in the image.** Kernels only change with
  Altura OS releases, which rebuild `wl.ko`; keeping DKMS + headers + gcc would add a few hundred
  MB for nothing. If a user installs another kernel, `wl` is not rebuilt for it.
  Licence: Broadcom's agreement allows redistribution of the unmodified binary with a copy of
  the agreement, which is installed as `/usr/share/doc/altura-broadcom-wl/copyright`; the
  `.sources.txt` manifest names the package version and source URL (the package is not in
  `.packages.txt` because it is removed after the build). `wl.ko` is not signed with the
  kernel's (discarded) module key; the kernel does not enforce signatures, so it loads and taints
  the kernel (proprietary module).
- **When `wl` is used** (`overlay/`): `wl`'s only module alias is `pci:v*d*sv*sd*bc02sc80i*` —
  every PCI Wi-Fi card — so `/etc/modprobe.d/altura-broadcom-wl.conf` has `blacklist wl`
  (stops loading by alias; an explicit `modprobe wl` still works) and nothing else is
  blacklisted. The udev rule `70-altura-broadcom-wl.rules` starts `altura-broadcom-wl.service`
  for a Broadcom (`0x14e4`) PCI device of class `0x0280xx`;
  `/usr/libexec/altura/altura-broadcom-wl` then, for each such device whose ID is in
  `/usr/share/altura/drivers/broadcom-wl.ids` (all IDs from Debian's `broadcom-sta.ids`,
  including those Debian marks as b43/brcmsmac-supported), waits up to 20 s for an in-kernel
  driver to create a Wi-Fi interface (an `ieee80211/phy*` below the device, also below a bcma
  core). Only if none appears does it unbind that one device from the driver holding it
  (usually `bcma-pci-bridge`) and `modprobe wl`. Result: `/run/altura/broadcom-wl` and the
  journal. Kernel arguments: `altura.wl=off` (never), `altura.wl=force` (use `wl` for listed
  chips even when an in-kernel driver works).
- `altura/iso/NOTICE.txt` names the `wl` driver and its licence (section on firmware and
  drivers).

### rfkill (radio blocks)

- Live session: `hooks/40-services.sh` writes NetworkManager's state file with
  `WirelessEnabled=true`; `hooks/90-cleanup.sh` deletes `/var/lib/systemd/rfkill`, so
  systemd-rfkill restores no block on the first boot; `altura-rfkill-check.service` unblocks
  Wi-Fi radios that are only soft-blocked when the kernel command line has `boot=live`.
  Installed systems keep the user's own choice.
- Known problem on that laptop family: its WMI platform driver (module name ending in `_wmi`)
  registers a Wi-Fi rfkill switch (`<driver>-wireless`) that on some models reports a **hard**
  block while the card is fine; NetworkManager then says "disabled by hardware switch". Reports:
  [kernel bug 193751](https://bugzilla.kernel.org/show_bug.cgi?id=193751) (the driver forces a
  Wi-Fi hard block), [Launchpad 1410611](https://bugs.launchpad.net/bugs/1410611) (the same
  driver loaded on another maker's laptop breaks Wi-Fi), [Launchpad 578909](https://bugs.launchpad.net/bugs/578909),
  [Arch FS#52960](https://bugs.archlinux.org/task/52960), and a 2017 upstream kernel
  discussion of a newer model of the same family (platform-driver-x86 list, "wifi blocked and Fn
  keys don't work"), after which the driver gained per-model quirks. The fix other distributions and their users
  apply is `blacklist <that module>` (per model; it can disable some hotkeys); there is no
  generic automatic fix that is safe on all models. So Altura OS **detects and reports** it:
  `/usr/libexec/altura/altura-rfkill-check` (no maker names: any `type=wlan` rfkill whose parent
  is a platform/WMI/ACPI device named `*-wireless`, `*-wifi` or `*-wlan`) writes
  `/run/altura/rfkill-note` (`state=platform-hard-block`, `platform_rfkill`,
  `platform_driver`, `platform_module`, `phy`, `phy_hard`, `phy_soft`, `action`, `message`,
  `fix`) when that switch is hard-blocked while the card's own `phyN` switch is not, and logs
  it. Manual fix, in the note: try the kernel argument `altura.rfkill_quirk=unload` once
  (unloads that module for this boot), then make it permanent with
  `echo 'blacklist <module>' | sudo tee /etc/modprobe.d/altura-rfkill-quirk.conf` and
  `sudo update-initramfs -u`.

### GRUB menu not shown (1.0)

The report "boots straight into Altura OS" could not be reproduced from the 1.0 configuration:
the live ISO's `grub.cfg` sets `timeout=5` and `timeout_style=menu` on both UEFI and BIOS, and
on installed systems Debian's `grub-mkconfig` (`/etc/grub.d/00_header` of grub2
2.12-9+deb13u4, read here) emits `timeout_style=menu`, `timeout=5` when `GRUB_TIMEOUT_STYLE` is
unset and no `GRUB_HIDDEN_TIMEOUT` is set; Calamares' `grubcfg` module only writes
`GRUB_CMDLINE_LINUX_DEFAULT`, `GRUB_DISTRIBUTOR`, `GRUB_ENABLE_CRYPTODISK` and
`GRUB_SAVEDEFAULT` (read in its source), and the 1.0 `altura.cfg` had `GRUB_TIMEOUT=5`. Possible
causes that remain: the menu was drawn but not visible on the panel (graphics mode or theme;
the 1.0 theme left the boot menu running off the bottom of an 800x600 screen), the firmware
started another boot entry, or the report was about something else. 1.1 sets every value
explicitly (see "Boot menu" above) and makes the theme fit small screens. Not verified on the
laptop.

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
- The ISO written to a real USB stick, real firmware logos, real GPUs, Wi-Fi, sound, printers.
- `wl` on a real Broadcom chip, the `altura-broadcom-wl` fallback and `altura-rfkill-check` on
  real hardware (both are tested only with a fake sysfs tree in `tests/altura/test_pipeline.py`).
