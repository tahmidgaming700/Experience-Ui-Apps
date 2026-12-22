# Experience Desktop OS branding

Everything here is generated, at build time, by `scripts/desktopos/make_branding.py`. No generated
picture is committed; the build makes them fresh and `tests/desktopos/test_branding.py` checks them.

```sh
python3 scripts/desktopos/make_branding.py --out OUT [--preview PREVIEW_DIR]
```

Needs Python 3 with Pillow and the Inter font from the Debian/Ubuntu package `fonts-inter`
(4.0+ds-1, the version on ubuntu-24.04; the script checks the two font files' SHA-256). For
byte-identical output on another machine, use the Pillow version pinned in
`scripts/inetrec/ui-assets-requirements.txt` (13.0.0). One run takes about 10 seconds.

| Output | Goes to | What it is |
|---|---|---|
| `OUT/grub/theme/` | ISO `/boot/grub/theme/` (replace the whole directory) | GRUB menu theme for 1024x768: background with the Experience mark and wordmark, a rounded menu card, a pill highlight for the selected entry, a slim countdown bar and key hints. It uses only the fonts the base ISO already has in `/boot/grub/fonts` (`DejaVu Sans Regular 14`, `Terminus Regular 14`), which `load_theme` in `android.cfg` loads. Entries with `--class android-x86` get the mark as their icon (`icons/android-x86.png`). |
| `OUT/isolinux/android-x86.png`, `OUT/isolinux/android-x86_480p.png` | ISO `/isolinux/` (same names) | BIOS boot menu backgrounds, 1024x768 and 640x480 like the base files. The top two thirds stay plain so the menu text is readable. |
| `OUT/isolinux/menu-colors.cfg` | optional, paste into `isolinux.cfg` | `menu color` lines that match the background. |
| `OUT/media/bootanimation.zip` | `/system/media/bootanimation.zip` | Boot animation: the four shapes spring in, then the mark turns a quarter and each shape morphs into its neighbour (a seamless loop), then it shrinks away when boot completes. 720x480 frames drawn centred on a `#05070D` screen, so it suits any resolution. STORED zip, about 0.6 MB. |
| `OUT/wallpapers/*.png` | not installed into the 1.0 system image (Experience Desktop bundles and sets its own default wallpaper); used for the website artwork | Six wallpapers (`experience-night`, `-dusk`, `-aurora`, `-mark` dark; `-paper`, `-dawn` light), each at 1920x1080 and 3840x2160. |
| `OUT/banner.txt` | the ASCII-art block of the initrd `init` script | Console banner, ASCII only, at most 80 columns, never a line `EOF`. |
| `OUT/info.txt` | ISO `/.disk/info` | One line naming the release and its base. |
| `OUT/SHA256SUMS` | not shipped | Checksums of every output file. |

`--preview DIR` also writes mock-ups that are never shipped: the GRUB menu rendered from
`theme.txt`, the BIOS menu, a boot animation contact sheet and a wallpaper overview.

## Rules

- Original artwork only: the Experience mark (circle, squircle, scalloped cookie and soft flower in
  the Experience tonal colours) and the word "Experience" set in Inter. No other vendor's logo,
  icon or artwork. The base's own boot artwork (its GRUB theme, class icons and console art) is
  replaced, not reused.
- The base is credited in plain words only ("based on BlissOS 16.9.7 FOSS"), never shown as our brand.
- Inter is under the SIL Open Font License 1.1; it is used only to draw text into the images, no
  font file is shipped.
