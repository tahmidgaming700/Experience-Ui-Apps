package com.experience.design.theme

import android.annotation.SuppressLint
import android.content.Context
import android.os.Build
import androidx.annotation.RequiresApi
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.ui.graphics.Color
import com.google.android.material.color.utilities.DynamicScheme
import com.google.android.material.color.utilities.Hct
import com.google.android.material.color.utilities.MaterialDynamicColors
import com.google.android.material.color.utilities.SchemeExpressive
import com.google.android.material.color.utilities.SchemeTonalSpot
import com.google.android.material.color.utilities.SchemeVibrant

/**
 * Builds Altura colour schemes (the EarthOS design language — see
 * docs/design/altura-design.md; the token slots are Compose's ColorScheme, the values
 * are Altura's own "altitude" palette).
 *
 * Android 11 has no system "Monet" palette, so EarthOS derives every app's
 * tonal palette from one seed (the system accent chosen in EarthOS Settings or
 * extracted from the wallpaper). The HCT colour space and scheme variants come from
 * material-color-utilities, the same algorithm Android 12+ uses for dynamic colour.
 * Whatever the seed, [scheme] then grades every surface toward the altitude neutrals
 * (warm paper in light, deep navy-black in dark): Altura's depth-by-tint-shift.
 *
 * On Android 12+ (EarthOS 2.0) [system] can instead follow the platform's
 * wallpaper-derived palette when no EarthOS accent is chosen; that path takes the
 * platform's own colours exactly.
 */
object ExperienceColors {

    /** The legacy seed ("EarthOS indigo", still a Settings swatch). */
    const val BRAND_SEED: Int = 0xFF4355B9.toInt()

    /** Altura brand accent, spark orange — the EarthOS 1.1 system_accent1 base. */
    const val ALTURA_SPARK_ORANGE: Int = 0xFFFF6A00.toInt()
    /** Altura secondary, deep indigo — the EarthOS 1.1 system_accent2 base. */
    const val ALTURA_DEEP_INDIGO: Int = 0xFF7E56E8.toInt()
    /** Altura tertiary, high-altitude teal — the EarthOS 1.1 system_accent3 base. */
    const val ALTURA_TEAL: Int = 0xFF2ACBBE.toInt()

    /** Altitude neutral grounds: deep navy-black night sky / warm paper. */
    val AlturaNightSurface = Color(0xFF0D1220)
    val AlturaPaperSurface = Color(0xFFFBF7F0)

    enum class Style { TONAL_SPOT, VIBRANT, EXPRESSIVE }

    @SuppressLint("RestrictedApi")
    fun scheme(seed: Int, dark: Boolean, style: Style = Style.TONAL_SPOT, contrast: Double = 0.0): ColorScheme {
        val hct = Hct.fromInt(seed)
        val dyn: DynamicScheme = when (style) {
            Style.TONAL_SPOT -> SchemeTonalSpot(hct, dark, contrast)
            Style.VIBRANT -> SchemeVibrant(hct, dark, contrast)
            Style.EXPRESSIVE -> SchemeExpressive(hct, dark, contrast)
        }
        val c = MaterialDynamicColors()
        fun col(dc: com.google.android.material.color.utilities.DynamicColor) = Color(dc.getArgb(dyn))
        val base = if (dark) darkColorScheme() else lightColorScheme()
        return base.copy(
            primary = col(c.primary()),
            onPrimary = col(c.onPrimary()),
            primaryContainer = col(c.primaryContainer()),
            onPrimaryContainer = col(c.onPrimaryContainer()),
            inversePrimary = col(c.inversePrimary()),
            secondary = col(c.secondary()),
            onSecondary = col(c.onSecondary()),
            secondaryContainer = col(c.secondaryContainer()),
            onSecondaryContainer = col(c.onSecondaryContainer()),
            tertiary = col(c.tertiary()),
            onTertiary = col(c.onTertiary()),
            tertiaryContainer = col(c.tertiaryContainer()),
            onTertiaryContainer = col(c.onTertiaryContainer()),
            background = col(c.background()),
            onBackground = col(c.onBackground()),
            surface = col(c.surface()),
            onSurface = col(c.onSurface()),
            surfaceVariant = col(c.surfaceVariant()),
            onSurfaceVariant = col(c.onSurfaceVariant()),
            surfaceTint = col(c.surfaceTint()),
            inverseSurface = col(c.inverseSurface()),
            inverseOnSurface = col(c.inverseOnSurface()),
            error = col(c.error()),
            onError = col(c.onError()),
            errorContainer = col(c.errorContainer()),
            onErrorContainer = col(c.onErrorContainer()),
            outline = col(c.outline()),
            outlineVariant = col(c.outlineVariant()),
            scrim = col(c.scrim()),
            surfaceBright = col(c.surfaceBright()),
            surfaceDim = col(c.surfaceDim()),
            surfaceContainer = col(c.surfaceContainer()),
            surfaceContainerHigh = col(c.surfaceContainerHigh()),
            surfaceContainerHighest = col(c.surfaceContainerHighest()),
            surfaceContainerLow = col(c.surfaceContainerLow()),
            surfaceContainerLowest = col(c.surfaceContainerLowest()),
        ).graded(dark)
    }

    /**
     * Altura altitude grading: depth by tint shift, not shadow. Every derived scheme's
     * surfaces are pulled toward the altitude neutrals (warm paper in light, deep
     * navy-black in dark), whatever accent seed the user chose, so the layered-tint
     * depth reads the same across accents. Only surface slots move — accents and all
     * on-colours are untouched, and the shift goes lighter-in-light / darker-in-dark,
     * so text contrast is preserved (the WCAG unit tests cover every style and seed).
     */
    private fun ColorScheme.graded(dark: Boolean): ColorScheme {
        val ground = if (dark) AlturaNightSurface else AlturaPaperSurface
        val amount = if (dark) 0.40f else 0.45f
        fun g(c: Color) = androidx.compose.ui.graphics.lerp(c, ground, amount)
        return copy(
            background = g(background), surface = g(surface),
            surfaceDim = g(surfaceDim), surfaceBright = g(surfaceBright),
            surfaceVariant = g(surfaceVariant),
            surfaceContainerLowest = g(surfaceContainerLowest),
            surfaceContainerLow = g(surfaceContainerLow),
            surfaceContainer = g(surfaceContainer),
            surfaceContainerHigh = g(surfaceContainerHigh),
            surfaceContainerHighest = g(surfaceContainerHighest),
        )
    }

    /**
     * The static Altura "altitude" reference scheme (docs/design/altura-design.md):
     * spark-orange primary, deep-indigo secondary, high-altitude-teal tertiary, exactly
     * the EarthOS 1.1 system-accent overlay ramps, on warm-paper (light) or deep
     * navy-black (dark) neutrals. [ExperienceTheme] normally derives the scheme live
     * from the system accent; this is the canonical palette those accents ship.
     */
    fun altitude(dark: Boolean): ColorScheme = if (dark) {
        darkColorScheme().copy(
            primary = Color(0xFFFDC49B), onPrimary = Color(0xFF642B02),
            primaryContainer = Color(0xFF994000), onPrimaryContainer = Color(0xFFF8E2D3),
            inversePrimary = Color(0xFFCC5500),
            secondary = Color(0xFFBBA7F1), onSecondary = Color(0xFF220E58),
            secondaryContainer = Color(0xFF321386), onSecondaryContainer = Color(0xFFDFD7F4),
            tertiary = Color(0xFF80E5DC), onTertiary = Color(0xFF0D2624),
            tertiaryContainer = Color(0xFF13534E), onTertiaryContainer = Color(0xFFD9F2F0),
            background = Color(0xFF0D1220), onBackground = Color(0xFFE7E9F2),
            surface = Color(0xFF0D1220), onSurface = Color(0xFFE7E9F2),
            surfaceVariant = Color(0xFF3A4256), onSurfaceVariant = Color(0xFFB6BCCD),
            surfaceTint = Color(0xFFFDC49B),
            inverseSurface = Color(0xFFE7E9F2), inverseOnSurface = Color(0xFF2A3042),
            error = Color(0xFFF2B8B5), onError = Color(0xFF601410),
            errorContainer = Color(0xFF8C1D18), onErrorContainer = Color(0xFFF9DEDC),
            outline = Color(0xFF7E8499), outlineVariant = Color(0xFF3A4256),
            scrim = Color(0xFF000000),
            surfaceBright = Color(0xFF2A3042), surfaceDim = Color(0xFF0A0E1A),
            surfaceContainer = Color(0xFF151C2E),
            surfaceContainerHigh = Color(0xFF1B2336), surfaceContainerHighest = Color(0xFF222A3F),
            surfaceContainerLow = Color(0xFF111726), surfaceContainerLowest = Color(0xFF080C16),
        )
    } else {
        lightColorScheme().copy(
            primary = Color(0xFFCC5500), onPrimary = Color(0xFFFFFFFF),
            primaryContainer = Color(0xFFF8E2D3), onPrimaryContainer = Color(0xFF642B02),
            inversePrimary = Color(0xFFFDC49B),
            secondary = Color(0xFF521EDC), onSecondary = Color(0xFFFFFFFF),
            secondaryContainer = Color(0xFFDFD7F4), onSecondaryContainer = Color(0xFF220E58),
            tertiary = Color(0xFF1A7F76), onTertiary = Color(0xFFFFFFFF),
            tertiaryContainer = Color(0xFFD9F2F0), onTertiaryContainer = Color(0xFF13534E),
            background = Color(0xFFFBF7F0), onBackground = Color(0xFF1C1B17),
            surface = Color(0xFFFBF7F0), onSurface = Color(0xFF1C1B17),
            surfaceVariant = Color(0xFFE9E2D2), onSurfaceVariant = Color(0xFF4C4639),
            surfaceTint = Color(0xFFCC5500),
            inverseSurface = Color(0xFF322F28), inverseOnSurface = Color(0xFFF6F1E8),
            error = Color(0xFFB3261E), onError = Color(0xFFFFFFFF),
            errorContainer = Color(0xFFF9DEDC), onErrorContainer = Color(0xFF410E0B),
            outline = Color(0xFF7D7667), outlineVariant = Color(0xFFCEC6B4),
            scrim = Color(0xFF000000),
            surfaceBright = Color(0xFFFFFDF8), surfaceDim = Color(0xFFE6E0D6),
            surfaceContainer = Color(0xFFEFE9DE),
            surfaceContainerHigh = Color(0xFFE9E2D6), surfaceContainerHighest = Color(0xFFE3DBCE),
            surfaceContainerLow = Color(0xFFF5F0E7), surfaceContainerLowest = Color(0xFFFFFFFF),
        )
    }

    /**
     * Android 12+: the scheme of the system's wallpaper-derived palette (Material You).
     * Tonal spot (the default style, the one Android 12 itself uses) takes the platform's
     * own colours exactly; vibrant/expressive re-derive the EarthOS style from the
     * system palette's key accent (system_accent1_500) as the seed.
     */
    @RequiresApi(Build.VERSION_CODES.S)
    fun system(context: Context, dark: Boolean, style: Style = Style.TONAL_SPOT): ColorScheme = when (style) {
        Style.TONAL_SPOT -> if (dark) dynamicDarkColorScheme(context) else dynamicLightColorScheme(context)
        else -> scheme(systemPaletteSeed(context), dark, style)
    }

    /** Android 12+: the key colour of the system's wallpaper-derived accent palette. */
    @RequiresApi(Build.VERSION_CODES.S)
    fun systemPaletteSeed(context: Context): Int = context.getColor(android.R.color.system_accent1_500)

    /**
     * Android 12+: the tones of the system accent palette (system_accent1_10..900). A
     * DeviceDefault accent that is one of these comes from the wallpaper palette; any
     * other colour means a static accent overlay (an EarthOS accent) is enabled.
     */
    @RequiresApi(Build.VERSION_CODES.S)
    fun systemPaletteTones(context: Context): Set<Int> = listOf(
        android.R.color.system_accent1_10, android.R.color.system_accent1_50,
        android.R.color.system_accent1_100, android.R.color.system_accent1_200, android.R.color.system_accent1_300,
        android.R.color.system_accent1_400, android.R.color.system_accent1_500, android.R.color.system_accent1_600,
        android.R.color.system_accent1_700, android.R.color.system_accent1_800, android.R.color.system_accent1_900,
    ).mapNotNull { runCatching { context.getColor(it) }.getOrNull() }.toSet()

    /** WCAG relative-luminance contrast ratio between two opaque colours. */
    fun contrastRatio(a: Int, b: Int): Double {
        fun lum(c: Int): Double {
            fun ch(v: Int): Double {
                val s = v / 255.0
                return if (s <= 0.03928) s / 12.92 else Math.pow((s + 0.055) / 1.055, 2.4)
            }
            return 0.2126 * ch((c shr 16) and 0xFF) + 0.7152 * ch((c shr 8) and 0xFF) + 0.0722 * ch(c and 0xFF)
        }
        val la = lum(a); val lb = lum(b)
        return (maxOf(la, lb) + 0.05) / (minOf(la, lb) + 0.05)
    }
}
