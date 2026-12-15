package com.experience.settings

import com.experience.settings.ui.pages.basePlatform
import org.junit.Assert.assertEquals
import org.junit.Test

/** About's "Base platform" on 1.x (label in ro.experience.base) and 2.0 (ro.experience.base.label). Plain JVM. */
class AboutTest {
    @Test
    fun basePlatformPrefersTheLabel() {
        val label = "Pixel Experience 12.1 arm64 A/B slim 20221117 v416 (ponces) + TrebleDroid (Android 12L)"
        assertEquals(label, basePlatform(label, "pe12"))
        // 1.x sets only ro.experience.base (a readable label): unchanged.
        assertEquals("LineageOS 18.1 bgS", basePlatform("", "LineageOS 18.1 bgS"))
        assertEquals("LineageOS 18.1 bgS", basePlatform("  ", "LineageOS 18.1 bgS"))
        assertEquals("", basePlatform("", ""))
    }
}
