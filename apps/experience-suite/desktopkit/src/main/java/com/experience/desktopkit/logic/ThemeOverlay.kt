package com.experience.desktopkit.logic

import org.json.JSONException
import org.json.JSONObject
import java.util.Locale

/**
 * The Material You accent setting: Settings.Secure "theme_customization_overlay_packages", a JSON
 * object read by SystemUI's ThemeOverlayController (Android 12+) and written by the Wallpaper &
 * style picker (ThemePicker). Format, from AOSP android15-release:
 *
 * - frameworks/base packages/SystemUI/src/com/android/systemui/theme/ThemeOverlayApplier.java:
 *   keys android.theme.customization.system_palette, .accent_color, .color_source, .color_index,
 *   .color_both, .theme_style, .dynamic_color and "_applied_timestamp"; color_source values
 *   "preset", "home_wallpaper", "lock_wallpaper".
 * - ThemeOverlayController.java updateThemeOverlays(): system_palette is a colour string; SystemUI
 *   lower-cases it, prefixes "#" when missing and parses it with Color.parseColor, then builds the
 *   whole system palette from that seed. fetchThemeStyleFromSetting(): theme_style is a Style enum
 *   name (TONAL_SPOT, VIBRANT, EXPRESSIVE, SPRITZ, RAINBOW, FRUIT_SALAD, MONOCHROMATIC); a missing
 *   or unknown value falls back to TONAL_SPOT. When the wallpaper changes, SystemUI keeps the colour
 *   only if color_source is "preset" (otherwise it removes system_palette / accent_color).
 * - frameworks/base core/java/android/provider/Settings.java (Secure.THEME_CUSTOMIZATION_OVERLAY_
 *   PACKAGES, @Readable): example {"android.theme.customization.system_palette":"B1611C",
 *   "android.theme.customization.theme_style":"EXPRESSIVE"}.
 * - packages/apps/ThemePicker ColorCustomizationManager.applyOverlays(): merges into the stored
 *   JSON (other keys kept), writes system_palette and accent_color = ColorUtils.toColorString(seed)
 *   (packages/apps/WallpaperPicker2: String.format("%06X", 0xFFFFFF and color): six upper-case hex
 *   digits, no "#", no alpha), color_source, theme_style, and removes color_both for a preset;
 *   ColorOption.getJsonPackages() adds "_applied_timestamp" (System.currentTimeMillis(), a number).
 *
 * gbOS86 runs Google's Android 17 desktop build; this format is AOSP's and has not been checked
 * on that build (not tested on a device).
 */
object ThemeOverlay {
    const val SETTING = "theme_customization_overlay_packages"

    const val KEY_SYSTEM_PALETTE = "android.theme.customization.system_palette"
    const val KEY_ACCENT_COLOR = "android.theme.customization.accent_color"
    const val KEY_COLOR_SOURCE = "android.theme.customization.color_source"
    const val KEY_THEME_STYLE = "android.theme.customization.theme_style"
    const val KEY_COLOR_INDEX = "android.theme.customization.color_index"
    const val KEY_COLOR_BOTH = "android.theme.customization.color_both"
    const val KEY_TIMESTAMP = "_applied_timestamp"

    const val SOURCE_PRESET = "preset"
    const val STYLE_TONAL_SPOT = "TONAL_SPOT"

    /**
     * Styles kept as the user chose them (Style enum names). MONOCHROMATIC is not kept: it
     * ignores the seed colour, so the accent would not show; it and a missing or unknown value
     * are replaced with [STYLE_TONAL_SPOT] (SystemUI's own fallback).
     */
    val KEPT_STYLES: Set<String> = setOf("TONAL_SPOT", "VIBRANT", "EXPRESSIVE", "SPRITZ", "RAINBOW", "FRUIT_SALAD")

    /**
     * Keys Desktop Kit owns and [strip] removes. theme_style is not one of them: a style the user
     * chose is kept by [applyPreset], and one Desktop Kit filled in is TONAL_SPOT, which is what
     * SystemUI uses when the key is missing, so [strip] leaves it in place.
     */
    val OUR_KEYS: List<String> = listOf(KEY_SYSTEM_PALETTE, KEY_ACCENT_COLOR, KEY_COLOR_SOURCE)

    /** ThemePicker's toColorString: "%06X" of the RGB part, e.g. 0xFF4355B9 -> "4355B9". */
    fun hex(argb: Int): String = String.format(Locale.ROOT, "%06X", argb and 0xFFFFFF)

    /** Parses a colour as SystemUI accepts it ("4355b9", "#4355B9", "#FF4355B9"); null if invalid. */
    fun parseColor(value: String?): Int? {
        val s = value?.trim()?.removePrefix("#") ?: return null
        if (s.length != 6 && s.length != 8) return null
        if (!s.all { it in '0'..'9' || it in 'a'..'f' || it in 'A'..'F' }) return null
        val v = s.toLong(16)
        return if (s.length == 6) (v or 0xFF000000L).toInt() else v.toInt()
    }

    /** Parses the stored setting; null, blank or malformed JSON reads as an empty object. */
    fun parse(json: String?): JSONObject =
        if (json.isNullOrBlank()) JSONObject() else try { JSONObject(json) } catch (_: JSONException) { JSONObject() }

    /**
     * The setting with the preset accent [seed] applied, merged into [current]: every key we do
     * not manage is kept as it was (fonts, shapes, icon packs, keys of a newer Android). The
     * user's theme style is kept when it is one of [KEPT_STYLES]; otherwise it is set to
     * TONAL_SPOT.
     */
    fun applyPreset(current: String?, seed: Int, nowMillis: Long): String {
        val o = parse(current)
        val colour = hex(seed)
        o.put(KEY_SYSTEM_PALETTE, colour)
        o.put(KEY_ACCENT_COLOR, colour)
        o.put(KEY_COLOR_SOURCE, SOURCE_PRESET)
        val style = o.opt(KEY_THEME_STYLE) as? String
        if (style !in KEPT_STYLES) o.put(KEY_THEME_STYLE, STYLE_TONAL_SPOT)
        // Only meaningful for wallpaper colours (ThemePicker removes it for presets). color_index
        // is the position in the picker's own preset list, which this colour is not part of.
        o.remove(KEY_COLOR_BOTH)
        o.remove(KEY_COLOR_INDEX)
        o.put(KEY_TIMESTAMP, nowMillis)
        return o.toString()
    }

    /**
     * [current] without the keys in [OUR_KEYS] (colour then follows the wallpaper again); other
     * keys, theme_style included, are kept. The timestamp is refreshed so the change is a new value.
     */
    fun strip(current: String?, nowMillis: Long): String {
        val o = parse(current)
        OUR_KEYS.forEach { o.remove(it) }
        o.put(KEY_TIMESTAMP, nowMillis)
        return o.toString()
    }

    /** The preset seed in [json] (system_palette with color_source "preset"), or null. */
    fun presetSeed(json: String?): Int? {
        val o = parse(json)
        if (o.optString(KEY_COLOR_SOURCE) != SOURCE_PRESET) return null
        return parseColor(o.optString(KEY_SYSTEM_PALETTE, ""))
    }

    /** True when [json] holds one of the Experience accents as a preset (ours to remove). */
    fun carriesExperienceAccent(json: String?): Boolean = Palette.accentOf(presetSeed(json)) != null
}
