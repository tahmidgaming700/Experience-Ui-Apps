package com.experience.design

import android.content.Context
import android.os.Build
import android.provider.Settings
import androidx.compose.ui.graphics.toArgb
import androidx.test.core.app.ApplicationProvider
import com.experience.design.theme.ExperienceBlur
import com.experience.design.theme.ExperienceColors
import com.experience.design.theme.ExperienceThemeSettings
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** Experience UI 2.0 (Android 12+) theme behaviour, and that Android 11 keeps the 1.x path. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [30, 32])
class Android12ThemeTest {
    private val context: Context = ApplicationProvider.getApplicationContext()

    @Test
    fun systemPaletteOnlyOnAndroid12WithoutChosenAccent() {
        val expected = Build.VERSION.SDK_INT >= 31
        assertEquals(expected, ExperienceThemeSettings.followsSystemPalette(context))
        // A chosen Experience accent (stored seed) always wins over the system palette.
        Settings.Secure.putString(context.contentResolver, ExperienceThemeSettings.KEY_SEED, (0xFFB4235AL).toString())
        assertFalse(ExperienceThemeSettings.followsSystemPalette(context))
        assertEquals(0xFFB4235A.toInt(), ExperienceThemeSettings.readSeed(context))
    }

    @Test
    fun systemSchemeMeetsContrast() {
        if (Build.VERSION.SDK_INT < 31) return
        for (dark in listOf(false, true)) for (style in ExperienceColors.Style.entries) {
            val s = ExperienceColors.system(context, dark, style)
            for ((fg, bg) in listOf(s.onSurface to s.surface, s.onPrimary to s.primary, s.onPrimaryContainer to s.primaryContainer, s.onBackground to s.background)) {
                val r = ExperienceColors.contrastRatio(fg.toArgb(), bg.toArgb())
                assertTrue("dark=$dark style=$style ratio=$r", r >= 4.5)
            }
        }
    }

    @Test
    fun tonalSpotTakesThePlatformPalette() {
        if (Build.VERSION.SDK_INT < 31) return
        val s = ExperienceColors.system(context, dark = false)
        assertEquals(context.getColor(android.R.color.system_accent1_600), s.primary.toArgb())
    }

    @Test
    fun reduceTransparencySetting() {
        assertFalse(ExperienceBlur.reduceTransparency(context))
        Settings.Secure.putInt(context.contentResolver, ExperienceBlur.KEY_REDUCE_TRANSPARENCY, 1)
        assertTrue(ExperienceBlur.reduceTransparency(context))
        assertEquals(Build.VERSION.SDK_INT >= 31, ExperienceBlur.platformSupported)
    }
}
