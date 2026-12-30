# Harmony Boot

Custom UEFI bootloader for EarthOS S Desktop, replacing GRUB.

## Features

- Graphical menu with gradient background and rounded cards
- Keyboard navigation (arrow keys + Enter)
- Auto-boot with configurable countdown timer
- EFI stub kernel loading with command line and initrd
- Chainload support for installed OS
- Reboot, shutdown, and UEFI firmware settings actions
- Embedded bitmap font (no external dependencies on the ESP)
- Branded "HARMONY" header

## Build

Requires `gnu-efi` development headers and libraries:

    apt install gnu-efi

Build the UEFI application:

    make

Output: `BOOTX64.EFI`

## Install

    make install ESP=/boot/efi

This copies `BOOTX64.EFI` to `ESP/EFI/BOOT/` and `boot.cfg` to
`ESP/EFI/harmony/`.

## Configuration

Edit `boot.cfg`. Format:

    timeout=5
    default=0

    [entry]
    title=EarthOS S Desktop (Live)
    kernel=/kernel
    initrd=/initrd.img
    cmdline=root=/dev/ram0 quiet

Entry types:
- `kernel=` + `initrd=` + `cmdline=` : boot an EFI stub kernel
- `chainload=` : load another EFI application
- `action=reboot` / `action=shutdown` / `action=firmware` : system actions

## Testing

QEMU with OVMF:

    qemu-system-x86_64 -bios /usr/share/OVMF/OVMF_CODE.fd \
        -drive format=raw,file=fat:rw:esp/ -m 512M

> BOOT_TEST_RESULT: Not tested on real hardware. QEMU/OVMF only.
