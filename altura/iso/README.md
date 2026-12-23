# Altura OS ISO

Made by `scripts/altura/build_iso.sh <rootfs> <outdir>`:

- `AlturaOS-1.0-x86_64.iso`, volume id `ALTURA_OS_1_0`, hybrid (DVD and USB stick):
  El Torito BIOS boot (GRUB `i386-pc-eltorito`), El Torito + GPT EFI system partition for UEFI
  (GRUB `x86_64-efi` as `EFI/BOOT/BOOTX64.EFI`), MBR with GRUB's `boot_hybrid.img`.
- Layout: `live/vmlinuz`, `live/initrd.img`, `live/filesystem.squashfs` (xz by default),
  `boot/grub/grub.cfg` (from `scripts/altura/make_grub_cfg.py`), `boot/grub/themes/altura`
  (from `scripts/altura/make_grub_theme.py` + `make_grub_fonts.sh`), `README.txt`, `md5sum.txt`.
- Boot menu: "Altura OS 1.0 (Live)" (default, 5 s), "Altura OS 1.0 (Live, safe graphics)"
  (`nomodeset`), "Install Altura OS 1.0" (`altura.install=1`), "UEFI firmware settings". The
  boot test entry exists only when QEMU passes the SMBIOS OEM string `altura.boottest=1`.
- `NOTICE.txt` here is the licence notice attached to releases.

GRUB comes from the image's own Debian packages. There is no shim: Secure Boot must be off.
