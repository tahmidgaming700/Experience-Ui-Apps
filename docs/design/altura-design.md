# Altura design — the EarthOS design language

Altura is EarthOS's own design language. It is **not Material 3 and not Material 3
Expressive**: EarthOS apps keep Compose's `MaterialTheme` *mechanism* (the
`ColorScheme` / `Typography` / `Shapes` slots every Compose component reads) but every
token **value** in those slots is Altura's own, defined here and implemented in
`apps/experience-suite/core-design` (package `com.experience.design` — load-bearing id,
never renamed). Retokenizing core-design reskins all EarthOS suite apps at once.

Altura = altitude. The system reads like the view from height: a warm paper ground in
the light theme, a deep navy night sky in the dark theme, colour that comes from
atmosphere (tint) rather than from cast shadows, and one signature silhouette — the
**horizon cut** — used from the adaptive-icon mask down to buttons.

## Principles

1. **Altitude, atmosphere, horizon.** Every screen is a vertical atmosphere: the
   backdrop is the ground/sky, panels float above it as layers of air. Accents are the
   sun (spark orange), the night sky (deep indigo) and high-altitude ice (teal).
2. **Depth by tint shift, not shadow.** A layer that is "higher" is separated by a
   shift of surface tint (`surfaceContainerLow → surfaceContainer → surfaceContainerHigh`
   on the altitude-graded neutrals), not by a heavier drop shadow. Shadows that remain
   are shallow and soft (≤ 6dp, see `Modifier.glass`) and never carry the hierarchy.
3. **Flat layered translucency.** Panels are flat translucent planes (the EarthOS glass
   material, `theme/Glass.kt`): a tinted body, a light rim, no bevels, no skeuomorphic
   thickness. Stacking order is told by tint and translucency, not by elevation.
4. **Generous padding.** Content breathes: 20dp screen gutters, 4dp-grid spacing scale
   (`Spacing`), large touch targets (≥ 48dp), grouped lists with wide row padding.
5. **One silhouette everywhere.** The horizon cut (below) is the signature shape of the
   OS: app-icon mask, hero cards, cards, sheets and buttons all carry the same
   asymmetric large/small corner pairing, so any EarthOS surface is recognisable at a
   glance.

## Signature shape: the horizon cut

An asymmetric rounded rectangle: a **LARGE** radius on the **top-left** and
**bottom-right** corners, a **SMALL** radius on the **top-right** and **bottom-left**
corners — a horizon line cutting diagonally through the form.

Canonical icon-mask path (100×100 viewport, large = 34, small = 14):

```
M0,34 A34,34 0 0 1 34,0 L86,0 A14,14 0 0 1 100,14 L100,66 A34,34 0 0 1 66,100 L14,100 A14,14 0 0 1 0,86 Z
```

In Compose the family is built by `horizonCut(large, small)` in
`core-design/src/main/java/com/experience/design/theme/ExperienceTokens.kt`
(`RoundedCornerShape(topStart = large, topEnd = small, bottomEnd = large,
bottomStart = small)`).

Component shape scale (large/small radii in dp):

| Component (slot)                    | large | small |
|-------------------------------------|-------|-------|
| chip / small control (`extraSmall`) | 10    | 4     |
| field / row (`small`)               | 14    | 6     |
| button (`medium`, `ExperienceShape.button`) | 22 | 8 |
| card (`large`, `ExperienceShape.card`)      | 28 | 10 |
| sheet / dialog (`extraLarge`, `ExperienceShape.sheet`) | 32 | 12 |
| hero panel (`ExperienceShape.hero`)         | 32 | 12 |
| floating bar / dock (`ExperienceShape.bar`) | 30 | 12 |
| icon mask (100×100 viewport)                | 34 | 14 |

Exceptions (deliberate):

- **Pills** (`ExperienceShape.pill`) stay fully round — chips, FAB-like actions and
  search fields read as capsules.
- **Grouped lists** (`ExperienceShape.listTop/Middle/Bottom/Single`, radius
  `GROUP_RADIUS` = 26dp) keep symmetric outer corners: a group is one continuous pane
  whose segments tile seamlessly, and the glass rim (`Modifier.glassSegment`) draws a
  symmetric rounded outline across segment boundaries.

## Palette "altitude"

Brand accents are **exactly** the EarthOS 1.1 system-accent overlay values
(`scripts/rom/earthos-branding/overlays/treble-overlay-earthos-framework/res/values/colors.xml`),
so app themes and the system accents always match:

- **Spark orange** `#FF6A00` — brand accent (system_accent1 family; tones 100 `#F8E2D3`,
  200 `#FDC49B`, 400 `#FF8833`, 500 `#FA6800`, 600 `#CC5500`, 700 `#994000`, 800 `#642B02`).
- **Deep indigo** `#7E56E8` — secondary (system_accent2 family; tones 100 `#DFD7F4`,
  200 `#BBA7F1`, 500 `#521EDC`, 700 `#321386`, 800 `#220E58`).
- **High-altitude teal** `#2ACBBE` — tertiary (system_accent3 family; tones 100 `#D9F2F0`,
  300 `#80E5DC`, 700 `#1A7F76`, 800 `#13534E`, 900 `#0D2624`).

Neutrals are Altura's own, not a seed-neutral ramp:

- **Dark: deep navy-black** — surfaces sit on `#0D1220` (a night sky, never pure
  `#000000`), graded upward by tint shift.
- **Light: warm paper** — surfaces sit on `#FBF7F0`, graded by slightly deeper paper
  tones.

On-device the theme remains live: the user can still choose an accent seed in EarthOS
Settings (Style & wallpaper), and `ExperienceColors.scheme` then derives the accent
families from that seed — but the *surfaces* of every derived scheme are graded toward
the altitude neutrals (warm paper / deep navy), so depth-by-tint is constant whatever
accent is chosen. The static reference scheme is `ExperienceColors.altitude(dark)`.

### Light tokens (warm paper)

| Token | Value | | Token | Value |
|---|---|---|---|---|
| primary | `#CC5500` | | background | `#FBF7F0` |
| onPrimary | `#FFFFFF` | | onBackground | `#1C1B17` |
| primaryContainer | `#F8E2D3` | | surface | `#FBF7F0` |
| onPrimaryContainer | `#642B02` | | onSurface | `#1C1B17` |
| secondary | `#521EDC` | | surfaceVariant | `#E9E2D2` |
| onSecondary | `#FFFFFF` | | onSurfaceVariant | `#4C4639` |
| secondaryContainer | `#DFD7F4` | | surfaceDim | `#E6E0D6` |
| onSecondaryContainer | `#220E58` | | surfaceBright | `#FFFDF8` |
| tertiary | `#1A7F76` | | surfaceContainerLowest | `#FFFFFF` |
| onTertiary | `#FFFFFF` | | surfaceContainerLow | `#F5F0E7` |
| tertiaryContainer | `#D9F2F0` | | surfaceContainer | `#EFE9DE` |
| onTertiaryContainer | `#13534E` | | surfaceContainerHigh | `#E9E2D6` |
| error | `#B3261E` | | surfaceContainerHighest | `#E3DBCE` |
| onError | `#FFFFFF` | | outline | `#7D7667` |
| errorContainer | `#F9DEDC` | | outlineVariant | `#CEC6B4` |
| onErrorContainer | `#410E0B` | | inverseSurface | `#322F28` |
| inversePrimary | `#FDC49B` | | inverseOnSurface | `#F6F1E8` |
| scrim | `#000000` | | surfaceTint | `#CC5500` |

### Dark tokens (deep navy-black)

| Token | Value | | Token | Value |
|---|---|---|---|---|
| primary | `#FDC49B` | | background | `#0D1220` |
| onPrimary | `#642B02` | | onBackground | `#E7E9F2` |
| primaryContainer | `#994000` | | surface | `#0D1220` |
| onPrimaryContainer | `#F8E2D3` | | onSurface | `#E7E9F2` |
| secondary | `#BBA7F1` | | surfaceVariant | `#3A4256` |
| onSecondary | `#220E58` | | onSurfaceVariant | `#B6BCCD` |
| secondaryContainer | `#321386` | | surfaceDim | `#0A0E1A` |
| onSecondaryContainer | `#DFD7F4` | | surfaceBright | `#2A3042` |
| tertiary | `#80E5DC` | | surfaceContainerLowest | `#080C16` |
| onTertiary | `#0D2624` | | surfaceContainerLow | `#111726` |
| tertiaryContainer | `#13534E` | | surfaceContainer | `#151C2E` |
| onTertiaryContainer | `#D9F2F0` | | surfaceContainerHigh | `#1B2336` |
| error | `#F2B8B5` | | surfaceContainerHighest | `#222A3F` |
| onError | `#601410` | | outline | `#7E8499` |
| errorContainer | `#8C1D18` | | outlineVariant | `#3A4256` |
| onErrorContainer | `#F9DEDC` | | inverseSurface | `#E7E9F2` |
| inversePrimary | `#CC5500` | | inverseOnSurface | `#2A3042` |
| scrim | `#000000` | | surfaceTint | `#FDC49B` |

Window backgrounds (pre-draw, `core-design/res/values*/colors.xml`): light `#FBF7F0`,
dark `#0D1220`.

## The Altura type ramp

Five roles, keeping the Compose slot names (the mechanism) with Altura's own names,
faces and metrics (`ExperienceTypography`). Display/headline/title/label set in the
Altura display face (Poppins, OFL); body in the platform sans-serif so the system font
chosen in EarthOS Settings still applies to running text.

| Altura name | Slot | Weight | Size/Line |
|---|---|---|---|
| **Summit** | displayLarge / Medium / Small | Medium | 57/64 · 45/52 · 36/44 |
| **Ridge** | headlineLarge / Medium / Small | SemiBold | 34/42 · 28/36 · 24/32 |
| **Ledge** | titleLarge / Medium / Small | SemiBold·Medium | 22/28 · 17/24 · 14/20 |
| **Plain** | bodyLarge / Medium / Small | Regular | 16/26 · 14/22 · 12/18 |
| **Marker** | labelLarge / Medium / Small | Medium | 14/20 · 12/16 · 11/16 |

Body line heights are looser than M3's defaults (26/22/18 instead of 24/20/16):
generous air is an Altura principle. A ten-foot variant (`ExperienceTvTypography`)
raises body/label minimums for TV.

## Status & honesty

Implemented in `apps/experience-suite/core-design` as token values plus additive APIs
(`horizonCut`, `ExperienceShape.button/sheet`, `ExperienceColors.altitude`,
`AlturaDesign`); no public symbol was renamed or removed, so the suite apps compile
unchanged. Compiled only in CI; nothing here is hardware-tested (`boot_tested=false`).
Structure tests: `tests/androui/test_altura_design.py`.
