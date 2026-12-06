package com.experience.settings

import android.content.Context
import android.content.pm.PackageManager
import androidx.test.core.app.ApplicationProvider
import com.experience.settings.update.UpdateLogic
import com.experience.settings.update.Updater
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowSystemProperties

/**
 * Which OTA manifest Settings > System updates reads ("Update source").
 * Pure selection logic first, then [Updater.manifestUrl] on Robolectric devices: a phone,
 * a device with FEATURE_LEANBACK, a television UI mode, and images carrying the
 * Experience OTA props.
 */
@RunWith(RobolectricTestRunner::class)
class ManifestSelectionTest {
    private val gsi = UpdateLogic.OTA_BASE_URL + "experience-ui-11-gsi.json"
    private val tv = UpdateLogic.OTA_BASE_URL + "experience-ui-11-tv.json"
    private val custom = "https://example.org/ota/experience-ui-11-chagalllte.json"
    private val context: Context get() = ApplicationProvider.getApplicationContext()

    @After fun resetProps() = ShadowSystemProperties.reset()

    // --- UpdateLogic.selectManifestUrl ------------------------------------------------------

    @Test fun phoneOrTabletWithoutPropsKeepsTheGsiManifest() {
        assertEquals(gsi, UpdateLogic.selectManifestUrl("", "", "", deviceIsTv = false))
        assertEquals(gsi, UpdateLogic.selectManifestUrl("", "", "default", deviceIsTv = false))
        assertEquals(gsi, UpdateLogic.selectManifestUrl("", "", "tablet", deviceIsTv = false))
        assertEquals(gsi, UpdateLogic.selectManifestUrl("", "", "nosdcard,tablet", deviceIsTv = false))
    }

    @Test fun televisionWithoutPropsUsesTheTvManifest() {
        // The stock Google Android TV emulator: ro.build.characteristics=emulator, leanback.
        assertEquals(tv, UpdateLogic.selectManifestUrl("", "", "emulator", deviceIsTv = true))
        assertEquals(tv, UpdateLogic.selectManifestUrl("", "", "", deviceIsTv = true))
    }

    @Test fun updaterUriAlwaysWins() {
        assertEquals(custom, UpdateLogic.selectManifestUrl(custom, "", "", deviceIsTv = false))
        assertEquals(custom, UpdateLogic.selectManifestUrl(custom, "", "", deviceIsTv = true))
        assertEquals(custom, UpdateLogic.selectManifestUrl("  $custom ", "tv", "tv", deviceIsTv = true))
        assertEquals(gsi, UpdateLogic.selectManifestUrl(gsi, "", "", deviceIsTv = true))
    }

    @Test fun experienceVariantAndTvCharacteristicsAsBefore() {
        assertEquals(tv, UpdateLogic.selectManifestUrl("", "tv", "", deviceIsTv = false))
        assertEquals(tv, UpdateLogic.selectManifestUrl("", "", "tv", deviceIsTv = false))
        assertEquals(tv, UpdateLogic.selectManifestUrl("", "", "nosdcard,tv", deviceIsTv = false))
        // An Experience build that names a non-TV variant is not overridden by the device.
        assertEquals(gsi, UpdateLogic.selectManifestUrl("", "gsi", "", deviceIsTv = true))
        assertEquals(gsi, UpdateLogic.selectManifestUrl("", "gsi", "", deviceIsTv = false))
    }

    // --- Updater.manifestUrl(context) on Robolectric devices ----------------------------

    @Test fun phoneDevice() {
        assertEquals(gsi, Updater.manifestUrl(context))
        assertEquals("experience-ui-11-gsi.json", Updater.manifestName(context))
    }

    @Test fun leanbackDevice() {
        shadowOf(context.packageManager).setSystemFeature(PackageManager.FEATURE_LEANBACK, true)
        assertEquals(tv, Updater.manifestUrl(context))
        assertEquals("experience-ui-11-tv.json", Updater.manifestName(context))
    }

    @Config(qualifiers = "television")
    @Test fun televisionUiMode() {
        assertEquals(tv, Updater.manifestUrl(context))
    }

    @Test fun leanbackDeviceWithExperienceUpdaterUri() {
        shadowOf(context.packageManager).setSystemFeature(PackageManager.FEATURE_LEANBACK, true)
        ShadowSystemProperties.override("ro.experience.updater.uri", custom)
        assertEquals(custom, Updater.manifestUrl(context))
    }

    @Test fun phoneWithTvGsiProps() {
        ShadowSystemProperties.override("ro.experience.variant", "tv")
        assertEquals(tv, Updater.manifestUrl(context))
    }
}
