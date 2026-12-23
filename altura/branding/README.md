# Altura OS branding

Original Altura OS brand assets. Nothing here is copied from, or imitates, any other company's logo.

| File | What it is |
|------|------------|
| `altura-mark.svg` | The Altura OS logo mark, 512 x 512 user units. |
| `altura-mark-64.png`, `-128`, `-256`, `-512` | PNG renders of the mark (RGBA, transparent corners). |
| `palette.json` | Named colours, the default accent, the accent choices offered in Settings and the glass panel values. |
| `make_branding.py` | Deterministic generator for all of the above. |

## The mark

A rounded squircle tile in deep indigo holding an abstract "A": two round-capped strokes rising to a
shared apex (sky to cyan on the left, violet to rose on the right, blending where they overlap), a
frosted glass crossbar and a small light point at the summit. It follows the Experience UI design
language: rounded geometry, translucent glass layers, soft gradients, dark by default.

## Palette

| Name | Hex | Use |
|------|-----|-----|
| deep | `#0A0F24` | darkest background |
| night | `#141B3D` | panels, dark surfaces |
| indigo | `#2B2F7A` | tile, gradients |
| sky | `#3D8BFF` | default accent |
| cyan | `#3CD6E8` | accent, highlights |
| violet | `#8B5CF6` | accent |
| rose | `#F472B6` | accent |
| mint | `#34D399` | accent, success |
| amber | `#FBBF24` | accent, warning |
| snow | `#F4F6FF` | text on dark, light surfaces |
| mist | `#B8C2E6` | secondary text |
| danger | `#F87171` | errors, destructive actions |

## Regenerating

    python3 altura/branding/make_branding.py            # writes next to the script
    python3 altura/branding/make_branding.py /tmp/out   # writes elsewhere

The SVG and the PNGs are computed from the same point lists. PNGs are drawn with Pillow (4x supersampled,
then Lanczos-downscaled) and numpy for the gradients, so no SVG renderer is needed. Two runs with the same
library versions produce byte-identical files.

Committed files were generated with Python 3.12.3, Pillow 10.2.0, numpy 1.26.4. Other Pillow/numpy
versions can change PNG bytes by tiny anti-aliasing differences; the SVG and palette.json do not depend on
library versions.

## Licence

Our code and artwork in this directory: GPL-2.0-or-later (`SPDX-License-Identifier: GPL-2.0-or-later`),
the same as `altura/brandboot`. The full licence text is to be added at the repository root.
