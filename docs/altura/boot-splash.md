# The glass boot animation (maker logo)

When Altura OS starts, it shows your PC maker's own boot logo inside an animated frosted-glass card,
with the maker and model name under it. On a laptop whose firmware shows its maker's logo at power-on,
you see a glass version of that same logo, at the same place on the screen, while Altura OS starts.
When there is no logo to read, the card shows the Altura OS mark.

**Not tested on a real PC.** It was checked in QEMU virtual machines only: with UEFI firmware (OVMF),
whose own boot logo it showed in the glass card at the same pixel position, and with BIOS firmware
(SeaBIOS), where it showed the Altura OS mark.

## Where the logo comes from

**Altura OS ships no logo of any company.** Nothing in the ISO or the repository is a maker's logo.

1. On UEFI PCs, the firmware draws the maker's logo at power-on and hands the same picture to the
   operating system in an ACPI table called **BGRT** (Boot Graphics Resource Table). Linux makes it
   available as `/sys/firmware/acpi/bgrt/image`, with its position on the screen.
2. The maker and model names come from the PC's DMI data (`/sys/class/dmi/id/sys_vendor`,
   `product_name`, `board_vendor`), which the firmware also provides.
3. Early in the boot (in the initramfs, before the splash starts), our small program
   `altura-brandglass` reads both, and renders the splash pictures into memory (`/run/altura/plymouth/`).
   It writes what it found to `/run/altura/brand.json`. Nothing is written to disk and nothing is sent
   anywhere.
4. The Plymouth theme `altura-glass` shows those pictures: the logo stays where the firmware drew it,
   the glass card and background fade in around it, a light sweep crosses the glass, and a progress
   bar and the "Altura OS" name appear below.

So what you see depends on your PC: its own logo, its own name. The same ISO shows a different
maker's logo on a different PC.

## When you see the Altura OS mark instead

- The PC started in legacy BIOS mode (there is no BGRT without UEFI).
- The firmware gives no logo, or says it did not display it (common on self-built desktops).
- The picture cannot be read safely (an unusual format, damaged, or larger than 4096×4096). The
  program treats the firmware picture as untrusted input and checks every size and offset before
  using it.
- `altura.brandglass=0` is on the kernel command line.

`/run/altura/brand.json` says which case it was: `"logo_source": "bgrt"` or `"fallback"`, with
`"fallback_reason"` (for example `"no-bgrt"`). Settings → About shows the maker and model it read.

## Other screens

- **Encrypted disk:** the password prompt is a glass field under the card, with a Caps Lock notice.
- **Shutdown and restart:** the same splash with "Shutting down" or "Restarting".

## Turning it off or changing it

- Text boot for one start: in the GRUB menu press `e`, remove `quiet splash` from the `linux` line,
  then press Ctrl+X.
- Keep the splash but always use the Altura OS mark: add `altura.brandglass=0` to the kernel command line.
- Use another Plymouth theme: `sudo plymouth-set-default-theme -R <theme>`.

## For developers

Source: `altura/brandboot/` (the C program, the theme, initramfs hooks, systemd units, tests in
`tests/altura/test_brandboot*.py`). Its README describes the BMP checks, the output files, the
`brand.json` fields and how it was checked in QEMU. The test pictures are synthetic shapes and the
word "VENDOR"; no real logo is used anywhere.

The splash does not appear when a serial console is the kernel console (`console=ttyS0`); add
`plymouth.ignore-serial-consoles` if you need one.
