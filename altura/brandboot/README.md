# altura/brandboot: brand-aware glass boot splash

When Altura OS boots, the splash shows the PC maker's own boot logo, the one the firmware itself
draws at power-on, inside an animated frosted-glass card. A laptop whose firmware shows a maker logo
gets a glass version of that logo; a PC whose firmware publishes no logo gets the Altura OS mark in
the same card.

Altura OS ships no logo of any other company. The logo is read at boot from the running PC's own
firmware: UEFI firmware publishes the image it drew in the ACPI BGRT table, and Linux exposes it as
`/sys/firmware/acpi/bgrt/image`. The maker and model names under the card are read from DMI
(`/sys/class/dmi/id`) at boot. Both are runtime data only.

## Pieces

| Path in the repo | Installed as | What it does |
|---|---|---|
| `src/altura-brandglass.c` | `/usr/libexec/altura/altura-brandglass` | Reads BGRT + DMI, renders the splash pictures into `/run/altura/plymouth/`, writes `/run/altura/brand.json`. C11, libc + libm only. |
| `plymouth/altura-glass.{plymouth,script}` | `/usr/share/plymouth/themes/altura-glass/` | Plymouth script theme that shows those pictures. |
| (built by `make`) | `/usr/share/plymouth/themes/altura-glass/static/*.png` | The same pictures rendered with the Altura OS mark at 1280x720, used only when `/run/altura/plymouth` is missing. |
| `initramfs/hooks/altura-brandglass` | `/usr/share/initramfs-tools/hooks/` | Copies the program, the label helper, the mark and (if active) the theme into the initramfs. |
| `initramfs/scripts/init-top/altura-brandglass` | `/usr/share/initramfs-tools/scripts/init-top/` | Runs the program before plymouthd starts. |
| `initramfs/scripts/init-premount/altura-brandglass-label` | `/usr/share/initramfs-tools/scripts/init-premount/` | After plymouthd started, sends the maker/model line to the theme. |
| `libexec/altura-splash-label` | `/usr/libexec/altura/altura-splash-label` | `plymouth update --status="altura-vendor:<label>"`. |
| `systemd/altura-brandglass.service` | `/usr/lib/systemd/system/` | Renders again in the booted system if `/run/altura/brand.json` is missing. |
| `systemd/altura-splash-label.service` | `/usr/lib/systemd/system/` | The label, for a plymouthd started by systemd instead of the initramfs. |
| `install-hook.sh` | `/usr/share/altura/brandboot/install-hook.sh` | Run in the target chroot: default theme, enable units, rebuild initramfs. |
| `tools/bgrtfixtures.py`, `tools/preview.py` | (not installed) | Test fixtures; desktop preview renders (needs Pillow). |

## Boot order (Debian 13 initramfs-tools)

`/init` mounts `/sys`, `/proc`, `/dev` and a tmpfs on `/run`, then runs `scripts/init-top`, loads
modules, then runs `scripts/init-premount`, where Debian's `plymouth` script starts `plymouthd`.
Our init-top script therefore always runs before plymouthd. It mounts nothing and only writes
`/run/altura`. At the end `/init` moves `/run` into the real root (`mount -o move /run
${rootmnt}/run`), so `/run/altura/brand.json` and the pictures are still there in the booted
system (for the desktop's About page and the boot test). `altura-brandglass.service` only runs when
that file is missing.

If the pictures are not there when the theme starts (another initramfs generator, a failure,
`altura.brandglass=0` on the kernel command line), the theme uses its static copies and keeps trying
to load the generated ones every half second for 15 seconds.

The program takes about 0.3 s for a 1920x1080 screen with 24 sheen frames on the development machine
(measured by the test suite), writes about 1 MiB to `/run/altura/plymouth`, and stops itself after
10 s whatever happens (`alarm`); on slow CPUs it renders fewer sheen frames (see below).

## What the program does

1. Screen size: `--width/--height`, else the first connected DRM connector's first mode
   (`/sys/class/drm/card*-*/modes`), else `/sys/class/graphics/fb0/virtual_size`, else 1920x1080.
   Pictures are rendered at most 1920x1080 (keeping the aspect ratio); the theme scales them to the
   real window.
2. Firmware logo: `status` must have bit 0 set (the firmware really displayed it), `type` must be 0
   (BMP). The BMP is treated as hostile input: 1/4/8/16/24/32 bpp, bottom-up or top-down, BI_RGB or
   BI_BITFIELDS; sizes over 4096x4096, inconsistent offsets, truncation, RLE, odd depths are
   rejected; logos smaller than 8x8 or with nothing visible are rejected. Any rejection means the
   Altura OS mark is used and `fallback_reason` says why.
3. A solid background around the logo (border pixels at least 90 % one colour, usually black) is
   removed with a colour-to-alpha key, the logo is cropped to its visible pixels and shrunk if it
   does not fit the card. It is never enlarged, so it keeps the size the firmware drew.
4. The logo's dominant saturated colour tints the background glow. A dark logo (drawn on white) gets
   a light frosted card so it stays readable.
5. Outputs, all PNG (written atomically):
   `background.png`, `card.png`, `logo.png`, `mark.png`, `sheen-00..NN.png`, `entry.png`,
   `bullet.png`, `progress-track.png`, `progress-fill.png`, `layout.png` (layout hint), `label.txt`,
   `source-bgrt.png` (1x1 marker present only for a firmware logo), and `/run/altura/brand.json`.

### brand.json

What it wrote in QEMU with OVMF (UEFI), a fake SMBIOS maker/model (`-smbios type=1,manufacturer=...,product=...`)
at 1280x800 (the logo is OVMF's own TianoCore boot logo, read from BGRT). The fake maker/model strings below
are shown as "Example Maker" / "Example Laptop 14"; the recorded run used other fake strings, and it was made
before the `frames_requested` key was added:

```json
{"generator": "altura-brandglass 1.0", "vendor": "Example Maker", "product": "Example Laptop 14",
 "label": "Example Maker Example Laptop 14", "vendor_raw": "Example Maker", "product_raw": "Example Laptop 14",
 "product_version_raw": "pc-q35-8.2", "board_vendor_raw": "",
 "logo_source": "bgrt", "fallback_reason": null, "logo": true, "logo_width": 187, "logo_height": 52,
 "bgrt": {"status": 1, "xoffset": 543, "yoffset": 371, "width": 193, "height": 58, "bpp": 24, "top_down": false,
          "keyed": "white"},
 "dominant_color": "#ff5600", "logo_is_colourful": true, "card_style": "light", "card_center_y": 0.5,
 "screen": {"width": 1280, "height": 800, "detected_by": "fb"},
 "render": {"width": 1280, "height": 800, "card_width": 400, "card_height": 248, "card_margin": 40},
 "frames": 24, "image_dir": "/run/altura/plymouth", "errors": 0, "elapsed_ms": 2327.3}
```

`vendor`/`product` are display names ("" when unknown or a placeholder), `label` is the line under the
card, `logo_source` is `"bgrt"` or `"fallback"`, and `fallback_reason` says why (`no-bgrt`,
`bgrt-not-displayed`, `bgrt-not-bmp`, `bmp-truncated`, `bmp-too-large`, `bgrt-too-small`,
`bgrt-blank`, `disabled`, ...). Without BGRT (legacy BIOS, SeaBIOS in QEMU) the same QEMU gives
`"vendor": "QEMU"`, `"label": "QEMU Standard PC (Q35 + ICH9, 2009)"` (QEMU's own DMI strings; with the
current generic rules, see below), `"logo_source": "fallback"`,
`"fallback_reason": "no-bgrt"`. `elapsed_ms` above is under QEMU without KVM (software CPU emulation);
on the development machine the same work takes about 0.3 s.

Maker names are normalised for display with generic rules only; the program contains no table of
makers, so every name shown comes from the running PC's own DMI data. Whitespace is trimmed and
collapsed, company-form suffixes are removed ("Inc.", "Co., Ltd", "Corporation", "GmbH", ...), words of
more than four capital letters get title case (acronyms of up to four letters stay as they are),
placeholder strings ("To Be Filled By O.E.M.", "System manufacturer", "Default string", ...) are dropped,
and the board vendor is used when the system vendor is a placeholder. When `product_name` is a one-word
type code without lower-case letters and `product_version` holds a name with a space (some firmware
does this), `product_version` is shown, without a leading copy of the maker name. Virtual machines show
whatever their DMI strings say. The rules are in `src/altura-brandglass.c` and are tested with made-up
strings in `tests/altura/test_brandboot.py`.

Limits that protect the boot: the firmware logo is decoded only up to 3840x2400 pixels (enough for a
full-screen 4K logo) and only if that needs at most a quarter of `MemAvailable` (about 16 bytes per
pixel), else the Altura OS mark is shown (`bmp-too-large`). The renderer runs before udev, so it
holds up device probing: about 0.3-0.4 s on the development machine. When the first light-sweep frame
shows that the run would take longer than 1.5 s (`--budget-ms`), fewer frames are rendered (at least 4;
`frames` in brand.json is the number written, `frames_requested` the number asked for), and a hang
is ended after 10 s (`alarm`).

`altura-brandglass --normalize SYS_VENDOR [PRODUCT [BOARD_VENDOR [PRODUCT_VERSION]]]` prints the
result.

## The theme

Layout (any resolution; everything is scaled from a 1920x1080 design): the card is centred where the
firmware drew its logo, so the logo does not move when the splash starts. altura-brandglass computes
that from the BGRT offsets and passes it to the script as the width of `layout.png` (a Plymouth script
cannot read files); without usable offsets the centre is at 38.2 % of the height, where firmware
usually centres its logo. Margins around the firmware logo are cropped evenly on opposite sides for the
same reason. At boot a firmware logo is shown at full opacity from the first frame; the background and
the glass card fade in around it. Then a light sweep crosses the
glass every few seconds. Under the card: the maker/model line, a slim progress bar, and "Altura OS"
with the mark at the bottom. Password prompts (encrypted disks) and questions use a glass entry field
with bullets; Caps Lock is reported. Shutdown/reboot show "Shutting down" / "Restarting"; update
modes show progress. A display hotplug (for example the GPU driver replacing the boot framebuffer)
re-runs the layout.

Text uses Plymouth's label plugin (`plymouth-label`); without it the splash still works, without text.

Plymouth shows no graphical splash at all when a serial console is the kernel console
(`console=ttyS0` last on the command line): it falls back to text. Add `plymouth.ignore-serial-consoles`
when a serial console is needed (checked in QEMU).

## What was checked, and how

Only in QEMU (no KVM, software CPU emulation), never on a real PC:

* `tools/qemu-splash-check.py`: a Debian 13 chroot (mmdebstrap, Debian's 6.12 kernel, plymouth
  24.004.60, `make install` + `install-hook.sh`) booted with OVMF and a fake `-smbios` maker/model.
  Screenshots show OVMF's logo, then the glass splash with that logo at the same pixel position (within
  1 px), the fake maker/model under the card, the progress bar and the light sweep; then, started again
  from the initramfs shell, the password prompt (bullets typed with QEMU key events) and the shutdown
  splash. The same with SeaBIOS: no BGRT, Altura OS mark, QEMU's own DMI strings (that run used the
  earlier maker table, which named it "QEMU virtual machine"; that table has since been removed).
* The same image booted to systemd from a disk: `/run/altura/brand.json` from the initramfs is still
  there after switch_root (so `altura-brandglass.service` is skipped by its condition),
  `altura-splash-label.service` runs, the splash lasts until the login prompt, and `systemctl poweroff`
  shows the shutdown splash.
* The initramfs contains the program, the mark, the theme; `/scripts/init-top/ORDER` runs
  `altura-brandglass` and `/scripts/init-premount/ORDER` runs `plymouth` before
  `altura-brandglass-label`.

Not checked: real PCs and their firmware logos, HiDPI panels with Plymouth's device scale, multiple
monitors, other initramfs generators (dracut), the Altura OS kernel itself (the checks used Debian's
kernel, which has efifb; with simpledrm the screen size is read from the DRM connector instead).

## Install

In the image build (the pipeline does this):

```sh
make -C altura/brandboot install DESTDIR=/path/to/rootfs   # builds with the host compiler
# inside the chroot, after the deps.txt packages and a kernel are installed:
sh /usr/share/altura/brandboot/install-hook.sh                # or --no-initramfs
```

`make STATIC=1 ...` links the program statically, if the build host's C library is newer than the
target's. The kernel command line needs `quiet splash`.

## Tests

`make -C altura/brandboot check` runs `tests/altura/test_brandboot*.py` (standard library only;
needs gcc and make; shellcheck optional): `-O2 -Wall -Wextra -Werror` build, an ASan/UBSan build fed
with hostile BMPs, every BMP layout, fuzzed BMPs, the DMI name table, screen detection, PNG validity
(own decoder with CRC checks), the time budget, the theme script's structure, the shell scripts and
`make install`.

`python3 altura/brandboot/tools/preview.py BINARY OUTDIR` renders contact sheets of the splash with
placeholder logos (generic shapes and the word "VENDOR"). `tools/qemu-splash-check.py` is the QEMU
check described above (needs a kernel and an initramfs built with this component).

## Licence

Our code in this directory: GPL-2.0-or-later (`SPDX-License-Identifier: GPL-2.0-or-later`, also stated
in `src/altura-brandglass.c`). The full licence text is to be added at the repository root.
