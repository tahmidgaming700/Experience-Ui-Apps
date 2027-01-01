package com.experience.updater

import com.experience.updater.logic.AlturaEdition
import com.experience.updater.logic.AlturaReleases
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/**
 * How the updater CONSUMES the (unchanged) Altura OTA manifest: the download set and the flash
 * order the normal-recovery install uses. Uses org.json, so it runs under Robolectric.
 */
@RunWith(RobolectricTestRunner::class)
class AlturaConsumeTest {
    private val a = "a".repeat(64)
    private val b = "b".repeat(64)
    private val c = "c".repeat(64)
    private val d = "d".repeat(64)
    private val e = "e".repeat(64)
    private val f = "f".repeat(64)
    private val one = "1".repeat(64)
    private val nine = "9".repeat(64)

    private val manifest = """
        {"schema_version": 2, "product": "Altura OS Mobile", "device": "jkm-lx2",
         "kernel": {"release": "4.9.148-altura-os", "url": "https://x/AlturaOS-Mobile-Y9-1.1-kernel.img", "size": 12345678, "sha256": "$nine"},
         "editions": {
           "phosh": {"version": "1.1", "date": "2027-01-01",
             "installer": {"url": "https://x/AlturaOS-Mobile-Y9-1.1-install.zip", "size": 32376, "sha256": "$a"},
             "rootfs": [{"name": "part1", "url": "https://x/AlturaOS-Mobile-Y9-1.1-rootfs-part1.zip", "size": 900000000, "sha256": "$b"}],
             "to_altura": {"url": "https://x/AlturaOS-Mobile-Y9-1.1-to-altura.zip", "size": 1000, "sha256": "$c"},
             "to_android": {"url": "https://x/AlturaOS-Mobile-Y9-1.1-to-android.zip", "size": 1001, "sha256": "$d"},
             "url": "https://x/AlturaOS-Mobile-Y9-1.1-install.zip", "size": 32376, "sha256": "$a"},
           "plasma": {"version": "1.1", "date": "2027-01-01",
             "installer": {"url": "https://x/plasma-install.zip", "size": 32400, "sha256": "$e"},
             "rootfs": [
               {"name": "part1", "url": "https://x/plasma-rootfs-part1.zip", "size": 900000001, "sha256": "$f"},
               {"name": "part2", "url": "https://x/plasma-rootfs-part2.zip", "size": 800000002, "sha256": "$one"}]}
         }}
    """.trimIndent()

    @Test fun downloadSetAndFlashOrder() {
        val builds = AlturaReleases.parse(manifest)
        val phosh = builds[AlturaEdition.Phosh]!!
        // Download set: installer, rootfs part 1, kernel, to-altura (in that order).
        assertEquals(
            listOf("Installer", "Rootfs part 1", "Kernel 4.9.148-altura-os", "Switch to Altura"),
            phosh.downloadSet().map { it.label },
        )
        // Flash zips: installer, rootfs, to-altura — no raw kernel .img.
        assertEquals(
            listOf("Installer", "Rootfs part 1", "Switch to Altura"),
            phosh.flashZips().map { it.label },
        )
        assertTrue(phosh.flashZips().none { it.url.endsWith(".img") })
        // Each downloadable part carries a size + sha256 for verify.
        phosh.downloadSet().forEach { assertTrue(it.label, it.size > 0 && it.sha256 != null) }
        // The switch zips are parsed with their size + sha (not just a URL).
        assertEquals(1000L, phosh.toAltura!!.size)
        assertEquals(c, phosh.toAltura!!.sha256)
        assertEquals("https://x/AlturaOS-Mobile-Y9-1.1-to-android.zip", phosh.toAndroidUrl)
        assertEquals(1001L, phosh.toAndroid!!.size)
        // Back-compat accessors still expose the installer.
        assertEquals("https://x/AlturaOS-Mobile-Y9-1.1-install.zip", phosh.installerUrl)
        assertEquals(32376L, phosh.installerSize)
    }

    @Test fun plasmaHasTwoRootfsPartsAndNoSwitchZips() {
        val plasma = AlturaReleases.parse(manifest)[AlturaEdition.Plasma]!!
        assertEquals(listOf("Rootfs part 1", "Rootfs part 2"), plasma.rootfs.map { it.label })
        // No switch zips published for Plasma here -> not in its sets.
        assertNull(plasma.toAltura)
        assertNull(plasma.toAndroid)
        assertEquals(
            listOf("Installer", "Rootfs part 1", "Rootfs part 2", "Kernel 4.9.148-altura-os"),
            plasma.downloadSet().map { it.label },
        )
        assertEquals(listOf("Installer", "Rootfs part 1", "Rootfs part 2"), plasma.flashZips().map { it.label })
    }
}
