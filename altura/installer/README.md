# Altura OS installer configuration (Calamares 3.3)

`root/` is copied into the image as is (`scripts/altura/customize_rootfs.sh`):

- `root/etc/calamares/settings.conf`: the steps. Shown: welcome, locale, keyboard, partition,
  users, summary, finished. Run: partition, mount, unpackfs (copies
  `/run/live/medium/live/filesystem.squashfs`), machineid, fstab, locale, keyboard, localecfg,
  LUKS helpers, initramfscfg, `shellprocess@altura-target`, removeuser (the live user
  `altura`), users, networkcfg, hwclock, services-systemd, packages (removes live-boot and
  Calamares), initramfs, grubcfg (`quiet splash`), bootloader (GRUB, EFI fallback path), umount.
- `root/etc/calamares/branding/altura/`: name, colours, stylesheet. The pictures (Altura OS mark,
  wallpaper) are copied in from `altura/branding` and `altura/shell/data/wallpapers` at build time.
- `root/usr/libexec/altura/installer-target-setup`: runs inside the new system; installs
  `grub-efi-amd64` (UEFI) or `grub-pc` (BIOS) from `/usr/share/altura/installer/debs` (downloaded
  at build time, so no network is needed) and deletes the live-only files (password-less sudo
  and polkit rule, automatic login, installer launcher).

No GeoIP lookup is configured. Secure Boot is not supported (unsigned kernel, no shim).

Start it from the live desktop ("Install Altura OS" icon or Start menu) or with the boot menu
entry "Install Altura OS 1.0" (kernel argument `altura.install=1`).

**Not verified yet:** a complete installation has not been run (not in QEMU and not on a PC).
