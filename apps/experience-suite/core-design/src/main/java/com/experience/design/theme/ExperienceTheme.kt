package com.experience.design.theme

import android.content.Context
import android.database.ContentObserver
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.TypedValue
import androidx.compose.animation.animateColorAsState
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.foundation.LocalIndication
import androidx.compose.material.ripple.RippleAlpha
import androidx.compose.material3.LocalRippleConfiguration
import androidx.compose.material3.RippleConfiguration
import androidx.compose.runtime.CompositionLocalProvider
import com.experience.design.tv.LocalIsTv
import com.experience.design.tv.TvFocusIndication
import com.experience.design.tv.rememberIsTv

/**
 * System-wide theme settings shared by all EarthOS apps.
 *
 * EarthOS Settings (a platform-signed privileged app) writes these keys to
 * Settings.Secure; every app reads them and observes changes so a new accent or
 * palette style is applied live, without restarting apps.
 */
object ExperienceThemeSettings {
    /** ARGB seed colour, or absent to use the system accent overlay. */
    const val KEY_SEED = "experience_theme_seed"
    /** One of [ExperienceColors.Style] names. */
    const val KEY_STYLE = "experience_theme_style"
    /** 1 = derive the seed from the wallpaper (EarthOS Settings keeps KEY_SEED updated). */
    const val KEY_FROM_WALLPAPER = "experience_theme_from_wallpaper"

    fun readSeed(context: Context): Int {
        val stored = runCatching { Settings.Secure.getString(context.contentResolver, KEY_SEED) }.getOrNull()
        stored?.toLongOrNull()?.let { return it.toInt() or 0xFF000000.toInt() }
        return systemAccent(context) ?: ExperienceColors.BRAND_SEED
    }

    fun readStyle(context: Context): ExperienceColors.Style {
        val stored = runCatching { Settings.Secure.getString(context.contentResolver, KEY_STYLE) }.getOrNull()
        return ExperienceColors.Style.entries.firstOrNull { it.name == stored } ?: ExperienceColors.Style.TONAL_SPOT
    }

    /**
     * Android 12+ (EarthOS 2.0): true when apps should take the system's
     * wallpaper-derived palette (Material You) as their colour scheme, i.e. the user's
     * choice is "Use system accent colour" (no seed stored) and no static accent overlay
     * (one of the EarthOS accents, picked directly in Style & wallpaper) is enabled.
     * Always false on Android 11, where the seed path below is used unchanged.
     */
    fun followsSystemPalette(context: Context): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return false
        val stored = runCatching { Settings.Secure.getString(context.contentResolver, KEY_SEED) }.getOrNull()
        if (stored?.toLongOrNull() != null) return false
        val accent = systemAccent(context) ?: return true
        return runCatching { (accent or 0xFF000000.toInt()) in ExperienceColors.systemPaletteTones(context) }.getOrDefault(false)
    }

    /** Settings.Secure key SystemUI rewrites whenever the Android 12+ system palette changes (hidden). */
    internal const val KEY_SYSTEM_PALETTE = "theme_customization_overlay_packages"

    /**
     * The accent of Theme.DeviceDefault. On Android 11 this reflects the accent colour
     * overlay (android.theme.customization.accent_color) currently enabled; on Android 12+
     * it is a tone of the wallpaper-derived palette unless such an overlay is enabled.
     */
    fun systemAccent(context: Context): Int? {
        val themed = android.view.ContextThemeWrapper(context, android.R.style.Theme_DeviceDefault)
        val tv = TypedValue()
        return if (themed.theme.resolveAttribute(android.R.attr.colorAccent, tv, true)) {
            if (tv.resourceId != 0) themed.getColor(tv.resourceId) else tv.data
        } else null
    }
}

/** The system theme: seed, palette style, and (Android 12+) whether to follow the system palette. */
private data class SystemTheme(val seed: Int, val style: ExperienceColors.Style, val systemPalette: Boolean)

@Composable
private fun rememberSystemTheme(): SystemTheme {
    val context = LocalContext.current
    var seed by remember { mutableIntStateOf(ExperienceThemeSettings.readSeed(context)) }
    var style by remember { mutableStateOf(ExperienceThemeSettings.readStyle(context)) }
    var systemPalette by remember { mutableStateOf(ExperienceThemeSettings.followsSystemPalette(context)) }
    DisposableEffect(context) {
        val observer = object : ContentObserver(Handler(Looper.getMainLooper())) {
            override fun onChange(selfChange: Boolean) {
                seed = ExperienceThemeSettings.readSeed(context)
                style = ExperienceThemeSettings.readStyle(context)
                systemPalette = ExperienceThemeSettings.followsSystemPalette(context)
            }
        }
        val resolver = context.contentResolver
        runCatching {
            resolver.registerContentObserver(Settings.Secure.getUriFor(ExperienceThemeSettings.KEY_SEED), false, observer)
            resolver.registerContentObserver(Settings.Secure.getUriFor(ExperienceThemeSettings.KEY_STYLE), false, observer)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                // Android 12+: a new wallpaper palette or accent overlay applied by SystemUI.
                resolver.registerContentObserver(Settings.Secure.getUriFor(ExperienceThemeSettings.KEY_SYSTEM_PALETTE), false, observer)
            }
        }
        onDispose { resolver.unregisterContentObserver(observer) }
    }
    return SystemTheme(seed, style, systemPalette)
}

/**
 * Root theme for every EarthOS application: the **Altura** design language
 * (docs/design/altura-design.md). The MaterialTheme slots below are the mechanism
 * only — the values they carry (the altitude palette, the horizon-cut shape family
 * and the Altura type ramp) are Altura's own, not Material 3's.
 *
 * @param seedOverride use a fixed seed instead of the system one (previews, tests).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ExperienceTheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    seedOverride: Int? = null,
    content: @Composable () -> Unit,
) {
    val system = rememberSystemTheme()
    val style = system.style
    val seed = seedOverride ?: system.seed
    val context = LocalContext.current
    // Android 12+: Material You. With "Use system accent colour" and no EarthOS accent
    // overlay, follow the wallpaper-derived system palette; a chosen accent still wins.
    val systemPalette = seedOverride == null && system.systemPalette && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S
    // The configuration changes when SystemUI applies a new palette; recompute then too.
    val configuration = LocalConfiguration.current
    val target = if (systemPalette && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
        remember(seed, darkTheme, style, configuration) { ExperienceColors.system(context, darkTheme, style) }
    } else {
        remember(seed, darkTheme, style) { ExperienceColors.scheme(seed, darkTheme, style) }
    }
    val isTv = rememberIsTv()
    CompositionLocalProvider(LocalExperienceBlur provides rememberExperienceBlur()) {
        MaterialTheme(
            colorScheme = target.animated(),
            typography = if (isTv) ExperienceTvTypography else ExperienceTypography,
            shapes = ExperienceShapes,
        ) {
            if (isTv) {
                // Ten-foot UI: a strong focus indication for every clickable and Material
                // component (the default focus state layer is a 10% overlay). Text placed
                // straight on the transparent glass scaffold (e.g. GroupedRow titles) would
                // otherwise fall back to black, unreadable on a dark TV backdrop.
                val accent = MaterialTheme.colorScheme.primary
                CompositionLocalProvider(
                    LocalIsTv provides true,
                    androidx.compose.material3.LocalContentColor provides MaterialTheme.colorScheme.onBackground,
                    LocalIndication provides remember(accent) { TvFocusIndication(accent) },
                    LocalRippleConfiguration provides RippleConfiguration(rippleAlpha = TvRippleAlpha),
                    content = content,
                )
            } else {
                // Text placed straight on the transparent glass scaffold (GroupedRow titles,
                // switch rows) follows the theme instead of falling back to black, which was
                // unreadable on the dark glass (fixed in 1.0.3 for every Android version).
                CompositionLocalProvider(
                    androidx.compose.material3.LocalContentColor provides MaterialTheme.colorScheme.onBackground,
                    content = content,
                )
            }
        }
    }
}

private val TvRippleAlpha = RippleAlpha(draggedAlpha = 0.16f, focusedAlpha = 0.38f, hoveredAlpha = 0.12f, pressedAlpha = 0.24f)

/** Cross-fades the key roles when the palette changes (accent change, dark mode). */
@Composable
private fun ColorScheme.animated(): ColorScheme {
    @Composable fun a(c: Color) = animateColorAsState(c, ExperienceMotion.slowEffects(), label = "scheme").value
    return copy(
        primary = a(primary), onPrimary = a(onPrimary),
        primaryContainer = a(primaryContainer), onPrimaryContainer = a(onPrimaryContainer),
        secondaryContainer = a(secondaryContainer), onSecondaryContainer = a(onSecondaryContainer),
        tertiaryContainer = a(tertiaryContainer), onTertiaryContainer = a(onTertiaryContainer),
        background = a(background), surface = a(surface),
        surfaceContainer = a(surfaceContainer), surfaceContainerHigh = a(surfaceContainerHigh),
        surfaceContainerLow = a(surfaceContainerLow),
    )
}
