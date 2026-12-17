package com.experience.desktopkit

import com.experience.desktopkit.logic.Palette
import com.experience.desktopkit.logic.ThemeOverlay
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Plain JUnit (org.json from Maven on the test classpath). */
class ThemeOverlayTest {
    private val now = 1_765_000_000_000L

    @Test fun hexIsSixUpperCaseDigitsWithoutAlphaOrHash() {
        assertEquals("4355B9", ThemeOverlay.hex(0xFF4355B9.toInt()))
        assertEquals("00639B", ThemeOverlay.hex(0xFF00639B.toInt()))
        assertEquals("0000FF", ThemeOverlay.hex(0x000000FF))
        assertEquals("ABCDEF", ThemeOverlay.hex(0x12ABCDEF))
        assertEquals("000000", ThemeOverlay.hex(0))
        Palette.ACCENTS.forEach { assertTrue(it.name, Regex("[0-9A-F]{6}").matches(ThemeOverlay.hex(it.seed))) }
    }

    @Test fun parsesColoursAsSystemUiDoes() {
        assertEquals(0xFF4355B9.toInt(), ThemeOverlay.parseColor("4355B9"))
        assertEquals(0xFF4355B9.toInt(), ThemeOverlay.parseColor("4355b9"))
        assertEquals(0xFF4355B9.toInt(), ThemeOverlay.parseColor("#4355B9"))
        assertEquals(0xFF4355B9.toInt(), ThemeOverlay.parseColor("#FF4355B9"))
        assertNull(ThemeOverlay.parseColor("com.android.theme.color.ocean"))
        assertNull(ThemeOverlay.parseColor("12345"))
        assertNull(ThemeOverlay.parseColor(""))
        assertNull(ThemeOverlay.parseColor(null))
    }

    @Test fun applyWritesThePresetKeys() {
        val o = JSONObject(ThemeOverlay.applyPreset(null, 0xFF006A60.toInt(), now))
        assertEquals("006A60", o.getString(ThemeOverlay.KEY_SYSTEM_PALETTE))
        assertEquals("006A60", o.getString(ThemeOverlay.KEY_ACCENT_COLOR))
        assertEquals("preset", o.getString(ThemeOverlay.KEY_COLOR_SOURCE))
        assertEquals("TONAL_SPOT", o.getString(ThemeOverlay.KEY_THEME_STYLE))
        assertEquals(now, o.getLong(ThemeOverlay.KEY_TIMESTAMP))
        assertEquals(5, o.length())
    }

    @Test fun mergeKeepsUnknownKeys() {
        val current = """
            {"android.theme.customization.font":"com.android.theme.font.notoserifsource",
             "android.theme.customization.adaptive_icon_shape":"com.android.theme.icon.squircle",
             "android.theme.customization.color_source":"home_wallpaper",
             "android.theme.customization.color_both":"1",
             "android.theme.customization.color_index":"2",
             "android.theme.customization.system_palette":"B1611C",
             "android.theme.customization.theme_style":"EXPRESSIVE",
             "vendor.future.key":{"nested":[1,2,{"x":true}]},
             "_applied_timestamp":1}
        """.trimIndent()
        val o = JSONObject(ThemeOverlay.applyPreset(current, 0xFF7444AA.toInt(), now))
        assertEquals("com.android.theme.font.notoserifsource", o.getString("android.theme.customization.font"))
        assertEquals("com.android.theme.icon.squircle", o.getString("android.theme.customization.adaptive_icon_shape"))
        assertEquals(JSONObject("""{"nested":[1,2,{"x":true}]}""").toString(), o.getJSONObject("vendor.future.key").toString())
        assertEquals("7444AA", o.getString(ThemeOverlay.KEY_SYSTEM_PALETTE))
        assertEquals("preset", o.getString(ThemeOverlay.KEY_COLOR_SOURCE))
        // The user's own style is kept.
        assertEquals("EXPRESSIVE", o.getString(ThemeOverlay.KEY_THEME_STYLE))
        assertFalse(o.has(ThemeOverlay.KEY_COLOR_BOTH))
        assertFalse(o.has(ThemeOverlay.KEY_COLOR_INDEX))
        assertEquals(now, o.getLong(ThemeOverlay.KEY_TIMESTAMP))
    }

    @Test fun themeStyleIsKeptUnlessItHidesTheAccent() {
        ThemeOverlay.KEPT_STYLES.forEach { style ->
            val o = JSONObject(ThemeOverlay.applyPreset("""{"android.theme.customization.theme_style":"$style"}""", 0xFF4355B9.toInt(), now))
            assertEquals(style, o.getString(ThemeOverlay.KEY_THEME_STYLE))
        }
        // Monochrome ignores the seed; a missing, unknown or non-string value falls back to Tonal spot.
        listOf(
            """{"android.theme.customization.theme_style":"MONOCHROMATIC"}""",
            """{"android.theme.customization.theme_style":"NOT_A_STYLE"}""",
            """{"android.theme.customization.theme_style":3}""",
            """{}""",
        ).forEach {
            val o = JSONObject(ThemeOverlay.applyPreset(it, 0xFF4355B9.toInt(), now))
            assertEquals(it, "TONAL_SPOT", o.getString(ThemeOverlay.KEY_THEME_STYLE))
        }
    }

    @Test fun stripKeepsTheThemeStyle() {
        val applied = ThemeOverlay.applyPreset("""{"android.theme.customization.theme_style":"VIBRANT"}""", Palette.ACCENTS[0].seed, 5L)
        val o = JSONObject(ThemeOverlay.strip(applied, now))
        assertEquals("VIBRANT", o.getString(ThemeOverlay.KEY_THEME_STYLE))
        assertFalse(o.has(ThemeOverlay.KEY_SYSTEM_PALETTE))
        assertFalse(o.has(ThemeOverlay.KEY_COLOR_SOURCE))
    }

    @Test fun malformedOrBlankReadsAsEmpty() {
        listOf(null, "", "  ", "not json", "[1,2]").forEach {
            val o = JSONObject(ThemeOverlay.applyPreset(it, 0xFF4355B9.toInt(), now))
            assertEquals(it.toString(), "4355B9", o.getString(ThemeOverlay.KEY_SYSTEM_PALETTE))
        }
    }

    @Test fun stripRemovesOnlyOurKeys() {
        val applied = ThemeOverlay.applyPreset("""{"android.theme.customization.font":"f","x":[1]}""", 0xFF4355B9.toInt(), 5L)
        val o = JSONObject(ThemeOverlay.strip(applied, now))
        ThemeOverlay.OUR_KEYS.forEach { assertFalse(it, o.has(it)) }
        assertEquals("f", o.getString("android.theme.customization.font"))
        assertEquals(1, o.getJSONArray("x").getInt(0))
        assertEquals(now, o.getLong(ThemeOverlay.KEY_TIMESTAMP))
    }

    @Test fun presetSeedOnlyForPresets() {
        assertEquals(0xFF4355B9.toInt(), ThemeOverlay.presetSeed(ThemeOverlay.applyPreset(null, 0xFF4355B9.toInt(), now)))
        assertNull(ThemeOverlay.presetSeed("""{"android.theme.customization.system_palette":"4355B9","android.theme.customization.color_source":"home_wallpaper"}"""))
        assertNull(ThemeOverlay.presetSeed(null))
        assertTrue(ThemeOverlay.carriesExperienceAccent(ThemeOverlay.applyPreset(null, Palette.ACCENTS[3].seed, now)))
        assertFalse(ThemeOverlay.carriesExperienceAccent(ThemeOverlay.applyPreset(null, 0xFFB1611C.toInt(), now)))
    }
}
