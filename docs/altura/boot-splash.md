# The glass boot animation (maker logo)

When Altura OS starts, it shows your PC maker's own boot logo inside an animated frosted-glass card,
with the maker and model name under it. On a laptop whose firmware shows its maker's logo at power-on,
you see a glass version of that same logo, at the same place on the screen, while Altura OS starts.
Since Altura OS 1.1 you can also choose your own picture, and when the firmware gives no logo the
card shows your PC maker's name as plain text. Only when there is no name either does it show the
Altura OS mark.

**Not tested on a real PC.** It was checked in QEMU virtual machines only (the 1.1 additions only
with the unit tests and rendered sample pictures, see "For developers"): with UEFI firmware (OVMF),
whose own boot logo it showed in the glass card at the same pixel position, and with BIOS firmware
(SeaBIOS), where it showed the Altura OS mark.

## Which picture is shown (1.1)

The first of these that is available is shown in the glass card:

1. **Your own picture**, if you chose one (Settings, or `altura-set-boot-logo`, see below).
2. **The firmware's boot logo** (BGRT, below), on UEFI PCs whose firmware publishes one.
3. **Your PC maker's name**, written in plain white letters (the free DejaVu Sans Bold font, with a
   soft shadow) when the firmware gives no logo but its DMI data names the maker. Placeholder texts
   that firmware sometimes leaves there ("To Be Filled By O.E.M.", "System manufacturer", "Default
   string", "Not Applicable", empty, ...) do not count. The name is ordinary text, not any
   company's logo. Long names are made smaller and, if still too long, shortened with "…".
4. **The Altura OS mark.**

The maker and model line under the card is shown as before.

## Choosing your own picture

```sh
pkexec /usr/libexec/altura/altura-set-boot-logo ~/Pictures/my-logo.png   # PNG, JPEG or BMP, under 8 MB
pkexec /usr/libexec/altura/altura-set-boot-logo --reset                   # back to the automatic choice
/usr/libexec/altura/altura-set-boot-logo --status
```

The picture is checked, shrunk to at most 1024×1024 and saved as `/etc/altura/boot-logo.png`; then
the initramfs is rebuilt (`update-initramfs -u`, this takes a little while), because the splash runs
from the initramfs. A plain background around the picture (one colour on all edges) is removed, the
same way as around a firmware logo. Changing it needs an administrator password (polkit action
`org.altura.bootlogo.set`). JPEG pictures need the Pillow library (`python3-pil`); PNG and BMP work
without it.

## Where the firmware logo comes from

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

## When you see the maker's name or the Altura OS mark instead of the firmware logo

- **The PC started in legacy BIOS (CSM) mode.** There is no BGRT without UEFI. This is the most
  common cause on laptops from the Windows 8 era: their firmware offers a "Boot Mode" (UEFI or
  Legacy) setting, and Legacy is often chosen to avoid Secure Boot. Altura OS needs Secure Boot off
  (see [install.md](install.md)), but it should be started in **UEFI** mode: in the firmware setup
  (often F2 at power-on), Boot tab, set Boot Mode to UEFI and Secure Boot to Disabled. Some
  firmware only allows turning Secure Boot off after a supervisor password has been set; you can
  remove the password again afterwards. An Altura OS that was installed in legacy mode has to be
  installed again in UEFI mode (the boot loader is different).
- The firmware publishes no logo (common on self-built desktops).
- The picture cannot be read safely (an unusual format, damaged, or larger than 4096×4096). The
  program treats the firmware picture as untrusted input and checks every size and offset before
  using it.
- `altura.brandglass=0` is on the kernel command line (then the splash uses its built-in pictures).

`/run/altura/brand.json` says which case it was:

| key | values |
|---|---|
| `logo_source` | `"user"`, `"bgrt"`, `"name"` or `"mark"` (1.0 wrote `"fallback"` for the last two) |
| `reason` | short reason: `"user-logo"`, `"firmware-logo"`, `"firmware-logo-not-displayed"`, `"bios-mode"`, `"no-bgrt"`, `"bmp-truncated"`, ... |
| `firmware` | `"uefi"` if `/sys/firmware/efi` exists, else `"bios"` |
| `bgrt` | `"present"`, `"absent"` or `"rejected:<reason>"` (for example `"rejected:bgrt-not-bmp"`) |
| `bgrt_info` | the table's status, version, type, offsets, picture size and depth (1.0 called this object `bgrt`) |
| `user_logo`, `wordmark` | what happened with your picture and with the name text |
| `fallback_reason` | as in 1.0: why the firmware logo is not shown (`null` when it is) |

Settings → About shows the maker and model it read.

Quick check on a running system:

```sh
ls /sys/firmware/efi >/dev/null 2>&1 && echo UEFI || echo "legacy BIOS"
ls /sys/firmware/acpi/bgrt/ 2>/dev/null && cat /sys/firmware/acpi/bgrt/{version,status,type}
sudo dmesg | grep -i bgrt
python3 -m json.tool /run/altura/brand.json
```

## Why the logo can be missing: what we checked for 1.1

A user's 2013 laptop (Intel Haswell, 15.6" 1366×768 panel, Insyde UEFI firmware from May 2013)
showed no maker logo. We have no boot log from that machine, so the cause is not proven. What we
found:

- **Public hardware probes** of that model on linux-hardware.org (66 computers listed) show the
  Haswell-ULT platform, the 1366×768 panel and Insyde firmware V2.04 of 2013-05-21. The probe logs
  that would show the ACPI table list and the kernel's BGRT messages could not be read (the site
  rate-limited our requests), so whether this model publishes a BGRT, and in which format, is
  unknown. Laptops sold with Windows 8 started in UEFI mode with a firmware logo, so a BGRT is
  likely in UEFI mode, but this was not confirmed.
- **Legacy (CSM) boot** gives no BGRT at all. Because Altura OS requires Secure Boot to be off, many
  users of such laptops switch the whole firmware to Legacy mode instead. That is the most likely
  cause. 1.1 reports it as `"reason": "bios-mode"` and shows the maker's name instead of the mark.
- **The Linux kernel** (our pinned 6.18.70, `drivers/firmware/efi/efi-bgrt.c`) ignores a BGRT whose
  version is above 1, whose image type is not 0 (BMP), whose image address is 0 or not in EFI
  boot-services memory, or whose picture does not start with "BM". It already accepts version 0
  (some 2012-2013 firmware writes 0;
  [upstream patch](https://lore.kernel.org/linux-efi/?q=%22efi%2Fbgrt%3A+Accept+BGRT+tables+with+a+version+of+0%22))
  and no longer checks the status field
  ([upstream patch](https://lore.kernel.org/linux-efi/?q=%22efi%2Fbgrt%3A+Drop+BGRT+status+field+reserved+bits+check%22),
  because ACPI 6.2 gave the former reserved bits a meaning; before that patch, kernels logged for
  example "Ignoring BGRT: invalid status 0 (expected 1)"). The memory check must stay: the kernel
  keeps exactly that memory reserved so the picture survives, reading other memory is not safe. So
  no kernel patch was needed (`altura/kernel/patches/README.md`); a test watches these three points
  in the pinned source. The kernel's messages all start with "Ignoring BGRT:" (see the quick check
  above).
- **Our own decoder** (altura-brandglass) accepted the usual firmware formats already (1/4/8/16/24/32
  bits per pixel, bottom-up and top-down, BI_BITFIELDS, 32-bit pictures whose alpha is zero
  everywhere). 1.1 also accepts:
  - a picture whose last stored row lacks its padding to 4 bytes (some firmware sizes the picture
    without it, and the kernel then exposes exactly that many bytes);
  - a BGRT whose status bit 0 ("displayed") is clear. The picture is still the firmware's logo; it is
    shown, faded in like any other picture, and the firmware's position is not used. 1.0 showed the
    Altura OS mark in that case (`bgrt-not-displayed`).

## Other screens

- **Encrypted disk:** the password prompt is a glass field under the card, with a Caps Lock notice.
- **Shutdown and restart:** the same splash with "Shutting down" or "Restarting".

## Turning it off or changing it

- Text boot for one start: in the GRUB menu press `e`, remove `quiet splash` from the `linux` line,
  then press Ctrl+X.
- Keep the splash but use the built-in Altura OS pictures: add `altura.brandglass=0` to the kernel
  command line.
- Your own picture: see "Choosing your own picture" above.
- Use another Plymouth theme: `sudo plymouth-set-default-theme -R <theme>`.

## For developers

Source: `altura/brandboot/` (the C program, the theme, initramfs hooks, systemd units, tests in
`tests/altura/test_brandboot*.py`). Its README describes the BMP checks, the output files, the
`brand.json` fields and how it was checked in QEMU. The test pictures are synthetic shapes and the
word "VENDOR"; no real logo is used anywhere. Maker names in tests are made up ("Example Maker").

1.1 checks (development machine, no real PC): `make -C altura/brandboot check` (C build with
`-Werror`, an AddressSanitizer/UBSan build fed with hostile BMPs, PNGs and damaged fonts, the name
text with made-up, placeholder, long and non-ASCII names, the logo priority, `--convert`,
`altura-set-boot-logo` with `--root`, the polkit policy and the initramfs hook run against a fake
`hook-functions`), and sample frames rendered with `altura/brandboot/tools/preview.py` at 1366×768
and 1920×1080 for each `logo_source`. The 1.1 changes were not booted, not even in QEMU.

The splash does not appear when a serial console is the kernel console (`console=ttyS0`); add
`plymouth.ignore-serial-consoles` if you need one.
