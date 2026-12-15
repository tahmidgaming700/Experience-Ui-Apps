package com.experience.settings

import com.experience.settings.update.InstallMethod
import com.experience.settings.update.ManifestException
import com.experience.settings.update.UpdateLogic
import com.experience.settings.update.UpdateStatus
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/** org.json is part of the Android framework, so these run under Robolectric. */
@RunWith(RobolectricTestRunner::class)
class UpdateLogicTest {
    private val sha = "a".repeat(64)

    private fun manifest(stableUrl: String? = "https://example.org/eui-20250301.img.xz", betaUrl: String? = null, sdk: Int = 30, schema: Int = 1, stableBuild: String = "20250301.1") = """
        {"schema_version":$schema,"product":"Experience UI","android_version":"11","sdk":$sdk,
         "channels":{
           "stable":{"version":"1.0.1","build_number":"$stableBuild","display":"Experience UI 1.0.1","date":"2025-03-01",
                     "variant":"arm64_bvN","url":${stableUrl?.let { "\"$it\"" } ?: "null"},"size":1234,"sha256":"${sha.uppercase()}",
                     "changelog":"First stable","boot_tested":true},
           "beta":{"version":"1.1.0","build_number":"20250410.0","display":"Experience UI 1.1 Beta","date":"2025-04-10",
                   "variant":"arm64_bvN","url":${betaUrl?.let { "\"$it\"" } ?: "null"},"size":0,"sha256":null,
                   "changelog":"","boot_tested":false}
         }}
    """.trimIndent()

    @Test fun parsesManifest() {
        val m = UpdateLogic.parse(manifest())
        assertEquals(1, m.schemaVersion)
        assertEquals("Experience UI", m.product)
        assertEquals(30, m.sdk)
        assertEquals(setOf("stable", "beta"), m.channels.keys)
        val s = m.channels.getValue("stable")
        assertEquals("20250301.1", s.buildNumber)
        assertEquals(sha, s.sha256) // normalised to lower case
        assertEquals("eui-20250301.img.xz", s.fileName)
        assertTrue(s.bootTested)
        val b = m.channels.getValue("beta")
        assertNull(b.url)
        assertNull(b.sha256)
        assertFalse(b.bootTested)
    }

    @Test fun buildNumbersCompareLexically() {
        assertTrue(UpdateLogic.isNewer("20250302.0", "20250301.9"))
        assertTrue(UpdateLogic.isNewer("20250301.2", "20250301.1"))
        assertFalse(UpdateLogic.isNewer("20250301.1", "20250301.1"))
        assertFalse(UpdateLogic.isNewer("20240101.0", "20250101.0"))
        assertTrue(UpdateLogic.isNewer("20250101.0", "0")) // unknown installed build
    }

    @Test fun evaluateStates() {
        val m = UpdateLogic.parse(manifest())
        assertTrue(UpdateLogic.evaluate(m, "stable", "20250201.0", 30) is UpdateStatus.Available)
        assertTrue(UpdateLogic.evaluate(m, "stable", "20250301.1", 30) is UpdateStatus.UpToDate)
        assertTrue(UpdateLogic.evaluate(m, "stable", "20250401.0", 30) is UpdateStatus.UpToDate)
        // url null -> no build published, even if the number is newer.
        assertTrue(UpdateLogic.evaluate(m, "beta", "20250201.0", 30) is UpdateStatus.NotPublished)
        assertTrue(UpdateLogic.evaluate(m, "nightly", "1", 30) is UpdateStatus.Error)
        val wrongSdk = UpdateLogic.parse(manifest(sdk = 31))
        assertTrue(UpdateLogic.evaluate(wrongSdk, "stable", "1", 30) is UpdateStatus.Error)
    }

    @Test fun rejectsBadManifests() {
        fun bad(json: String, fragment: String) {
            try { UpdateLogic.parse(json); fail("accepted: $json") } catch (e: ManifestException) {
                assertTrue("${e.message} should mention $fragment", e.message!!.contains(fragment))
            }
        }
        bad("not json", "JSON")
        bad(manifest(schema = 2), "schema")
        bad("""{"schema_version":1}""", "channels")
        bad(manifest(stableUrl = "http://insecure.example/x.img.xz"), "HTTPS")
        bad(manifest().replace("\"${sha.uppercase()}\"", "\"abc\""), "SHA-256")
        bad(manifest().replace("\"build_number\":\"20250301.1\",", ""), "build_number")
    }

    @Test fun installStepsUseFastbootd() {
        val steps = UpdateLogic.installSteps("eui.img.xz")
        assertTrue(steps.any { it.contains("xz -d eui.img.xz") })
        assertTrue(steps.any { it.contains("adb reboot fastboot") })
        assertTrue(steps.any { it.contains("fastboot flash system eui.img") })
        assertTrue(steps.any { it.contains("fastboot -w") })
        assertFalse(UpdateLogic.installSteps("eui.img").any { it.contains("xz -d") })
    }

    @Test fun installStepsUseRecoveryForDeviceZips() {
        val steps = UpdateLogic.installSteps("ExperienceUI-1.0.1-chagalllte.zip", "/sdcard/updates")
        assertTrue(steps.any { it.contains("adb reboot recovery") })
        assertTrue(steps.any { it.contains("ExperienceUI-1.0.1-chagalllte.zip in /sdcard/updates") })
        assertTrue(steps.any { it.contains("adb sideload ExperienceUI-1.0.1-chagalllte.zip") })
        assertFalse(steps.any { it.contains("fastboot") })
    }

    /** The manifests CI publishes (scripts/rom/make-ota-manifest.py) must parse and evaluate. */
    @Test fun parsesPublishedManifestShape() {
        val sha = "0123456789abcdef".repeat(4)
        val json = """
            {"schema_version":1,"product":"Experience UI","android_version":"11","sdk":30,"device":"chagalllte",
             "channels":{
               "stable":{"version":"1.0.1","build_number":"EXP1.0.1.202612020101.userdebug","display":"Experience UI 1.0.1",
                         "date":"2026-12-02","variant":"chagalllte",
                         "url":"https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/experience-ui-1.0.1-chagalllte/ExperienceUI-1.0.1-chagalllte.zip",
                         "size":510000000,"sha256":"$sha","changelog":"First release","boot_tested":false},
               "beta":{"version":"1.0.1","build_number":"EXP1.0.1.202612020101.userdebug","display":"Experience UI 1.0.1",
                       "date":"2026-12-02","variant":"chagalllte",
                       "url":"https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/experience-ui-1.0.1-chagalllte/ExperienceUI-1.0.1-chagalllte.zip",
                       "size":510000000,"sha256":"$sha","changelog":"First release","boot_tested":false}}}
        """.trimIndent()
        val m = UpdateLogic.parse(json)
        assertEquals("ExperienceUI-1.0.1-chagalllte.zip", m.channels.getValue("stable").fileName)
        // Same build installed -> up to date; older build -> update available.
        assertTrue(UpdateLogic.evaluate(m, "stable", "EXP1.0.1.202612020101.userdebug", 30) is UpdateStatus.UpToDate)
        assertTrue(UpdateLogic.evaluate(m, "stable", "EXP1.0.1.202611291643.userdebug", 30) is UpdateStatus.Available)
        assertTrue(UpdateLogic.DEFAULT_MANIFEST_URL.startsWith(UpdateLogic.OTA_BASE_URL))
        // The phone default is unchanged; a TV without ro.experience.updater.uri uses the TV manifest.
        assertEquals(UpdateLogic.DEFAULT_MANIFEST_URL, UpdateLogic.defaultManifestUrl(isTv = false))
        assertEquals(UpdateLogic.OTA_BASE_URL + "experience-ui-11-tv.json", UpdateLogic.defaultManifestUrl(isTv = true))
    }

    /** The Android 11 manifest offering 2.0: root "sdk" stays 30, the channel says 32. */
    private fun majorManifest(channelSdk: String = "32", rootSdk: Int = 30, bootTested: Boolean = false) = """
        {"schema_version":1,"product":"Experience UI","android_version":"11","sdk":$rootSdk,
         "channels":{
           "stable":{"version":"2.0","build_number":"EXP2.0.202612080000.userdebug","display":"Experience UI 2.0",
                     "date":"2026-12-08","variant":"arm64_bgS","android_version":"12L","sdk":$channelSdk,
                     "url":"https://example.org/ExperienceUI-2.0-arm64_bgS.img.xz","size":1,"sha256":"$sha",
                     "changelog":"Android 12L","boot_tested":$bootTested}}}
    """.trimIndent()

    @Test fun channelSdkIsOptional() {
        // Old manifests (no per-channel keys) parse exactly as before.
        val old = UpdateLogic.parse(manifest()).channels.getValue("stable")
        assertNull(old.sdk)
        assertNull(old.androidVersion)
        assertFalse(UpdateLogic.isMajorUpgrade(old, 30))
        val m = UpdateLogic.parse(majorManifest()).channels.getValue("stable")
        assertEquals(32, m.sdk)
        assertEquals("12L", m.androidVersion)
        // An explicit null is the same as absent; a present but unusable sdk is refused.
        assertNull(UpdateLogic.parse(majorManifest(channelSdk = "null")).channels.getValue("stable").sdk)
        for (bad in listOf("0", "-3", "\"twelve\"")) {
            try { UpdateLogic.parse(majorManifest(channelSdk = bad)); fail("accepted sdk $bad") } catch (e: ManifestException) {
                assertTrue(e.message!!.contains("sdk"))
            }
        }
    }

    @Test fun majorUpgradeIsOfferedButNeverADowngrade() {
        val m = UpdateLogic.parse(majorManifest())
        // Android 11 device, 1.x build installed: 2.0 (API 32) is offered from the API 30 manifest.
        val s = UpdateLogic.evaluate(m, "stable", "EXP1.0.3.202612070000.userdebug", 30)
        assertTrue(s is UpdateStatus.Available)
        assertTrue(UpdateLogic.isMajorUpgrade((s as UpdateStatus.Available).build, 30))
        // The root manifest sdk must still equal the device's: a 2.0 device (API 32) doesn't read the 11 manifest.
        assertTrue(UpdateLogic.evaluate(m, "stable", "0", 32) is UpdateStatus.Error)
        // Same SDK channel: a normal update, not a major one.
        val same = UpdateLogic.parse(majorManifest(channelSdk = "32", rootSdk = 32))
        val sameStatus = UpdateLogic.evaluate(same, "stable", "0", 32)
        assertTrue(sameStatus is UpdateStatus.Available)
        assertFalse(UpdateLogic.isMajorUpgrade((sameStatus as UpdateStatus.Available).build, 32))
        // A channel for an older Android than the device is never offered, whatever its build number.
        val down = UpdateLogic.parse(majorManifest(channelSdk = "30", rootSdk = 32))
        val downStatus = UpdateLogic.evaluate(down, "stable", "0", 32)
        assertTrue(downStatus is UpdateStatus.Error)
        assertTrue((downStatus as UpdateStatus.Error).message.contains("Downgrades"))
    }

    @Test fun majorUpgradePrefersTwrpAndSaysSo() {
        val major = UpdateLogic.parse(majorManifest()).channels.getValue("stable")
        val normal = UpdateLogic.parse(manifest()).channels.getValue("stable")
        assertEquals(InstallMethod.Twrp, UpdateLogic.preferredMethod(major, 30, InstallMethod.Fastboot, dynamicPartitions = false))
        // Dynamic partitions: only fastbootd can write system, so the choice is kept.
        assertEquals(InstallMethod.Fastboot, UpdateLogic.preferredMethod(major, 30, InstallMethod.Fastboot, dynamicPartitions = true))
        assertEquals(InstallMethod.Fastboot, UpdateLogic.preferredMethod(normal, 30, InstallMethod.Fastboot, dynamicPartitions = false))
        assertEquals(
            "Major upgrade to Android 12L (Experience UI 2.0). It installs with TWRP and keeps your apps and data: don't wipe. " +
                "Back up your files and app data first; TWRP can't back up encrypted data on many phones. " +
                "This upgrade hasn't been boot-tested.",
            UpdateLogic.majorUpgradeNotice(major),
        )
        val tested = UpdateLogic.parse(majorManifest(bootTested = true)).channels.getValue("stable")
        assertFalse(UpdateLogic.majorUpgradeNotice(tested).contains("boot-tested"))
        val fastboot = UpdateLogic.majorUpgradeNotice(major, viaTwrp = false)
        assertTrue(fastboot.contains("keeps your apps and data"))
        assertTrue(fastboot.contains("don't run fastboot -w"))
        // No device-specific promise of a TWRP Data backup (the JKM-LX2's TWRP can't make one).
        for (text in listOf(UpdateLogic.majorUpgradeNotice(major), fastboot)) {
            assertTrue(text.contains(UpdateLogic.BACKUP_FIRST))
            assertFalse(text.contains("TWRP Backup"))
        }
        // Without android_version the API level names the target.
        assertTrue(UpdateLogic.majorUpgradeNotice(major.copy(androidVersion = null)).startsWith("Major upgrade to Android API 32 "))
    }

    /** Wiping is only for other ROMs: nothing says an Experience UI update (1.x to 2.0 included) needs one. */
    @Test fun wipeIsOnlyForOtherRoms() {
        for (steps in listOf(UpdateLogic.installSteps("eui.img.xz"), UpdateLogic.installSteps("ExperienceUI-2.0-arm64_bgS.zip", "/sd"))) {
            val wipe = steps.filter { it.contains("wipe", ignoreCase = true) }
            assertEquals(1, wipe.size)
            assertTrue(wipe.single().startsWith("Coming from a ROM other than Experience UI?"))
            assertTrue(wipe.single().contains("including from 1.x to 2.0, keeps your data: don't wipe"))
            assertFalse(steps.any { it.contains("different base") })
        }
    }

    @Test fun hexEncoding() {
        assertEquals("00ff10", UpdateLogic.hex(byteArrayOf(0, -1, 16)))
    }
}
