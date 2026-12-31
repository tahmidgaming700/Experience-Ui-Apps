package com.experience.updater.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily

/**
 * Updater-scoped visual tokens for the HarmonyOS-faithful Software-update screen.
 *
 * These are deliberately kept in the updater module (not in the shared, wallpaper-dynamic
 * Material-You theme) so that locking the hero to a fixed reference blue, a matte grey
 * sphere and a neutral grotesque never touches any other EarthOS screen. Every
 * `MaterialTheme.colorScheme.primary` read in the hero / ring / underline / status and
 * every geometric-Poppins display role used for the wordmark / ring / numeral is replaced
 * by one of these fixed values, so the front screen stops rendering wallpaper-tinted
 * periwinkle on geometric Poppins.
 */

/** The fixed Harmony reference accent: a stable blue that does not follow the wallpaper. */
val HarmonyBlue = Color(0xFF2E6BFF)

/** Near-black backdrop the sphere sits on (the single luminous element on the hero). */
val HarmonyNearBlack = Color(0xFF0B0B0D)

/** The matte grey the sphere is drawn in — a low-contrast "grey planet", not a brand glow. */
val HarmonySphereGrey = Color(0xFF3C3C42)

/**
 * The hero sans. There is NO HarmonyOS Sans TTF bundled — `res/font` holds only
 * `poppins_regular/medium/semibold.ttf` — so the neutral hero type falls back to the
 * platform neutral grotesque rather than referencing a non-existent
 * `R.font.harmonyos_sans_*`. If a real HarmonyOS Sans is ever added to `res/font`, only
 * this one line changes to `FontFamily(Font(R.font.harmonyos_sans_regular), ...)`.
 */
val HeroSansFamily: FontFamily = FontFamily.SansSerif
