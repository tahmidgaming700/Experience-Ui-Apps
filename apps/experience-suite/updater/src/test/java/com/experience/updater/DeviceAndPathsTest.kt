package com.experience.updater

import com.experience.updater.Fixtures.build
import com.experience.updater.download.Downloader
import com.experience.updater.download.Saved
import com.experience.updater.logic.DataPolicy
import com.experience.updater.logic.DeviceGate
import com.experience.updater.logic.InstallRecords
import com.experience.updater.logic.InstallSteps
import com.experience.updater.logic.Installed
import com.experience.updater.logic.RecoveryPaths
import com.experience.updater.logic.Selection
import com.experience.updater.system.DeviceInfo
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/** Pure JVM tests (no Android classes). */
class DeviceAndPathsTest {
    // ---- device gate ----------------------------------------------------------------------

    /** A Pixel Experience GSI on the JKM-LX2: generic system props, EMUI 9.1 vendor props. */
    private val jkmGsi = mapOf(
        "ro.product.model" to "mainline", "ro.product.device" to "phhgsi_arm64_ab", "ro.product.name" to "treble_arm64_bvN",
        "ro.product.vendor.model" to "JKM-LX2", "ro.product.vendor.device" to "HWJKM-H", "ro.product.board" to "JKM",
        "ro.hardware" to "kirin710", "ro.board.platform" to "kirin710",
    )

    @Test fun acceptsTheJkmLx2OnAGsi() {
        val r = DeviceGate.evaluate(jkmGsi, "kirin710")
        assertTrue(r.message, r.supported)
        assertTrue(r.evidence.any { it.contains("JKM-LX2") })
    }

    @Test fun acceptsVendorDeviceOnlyWithTheKirin710() {
        assertTrue(DeviceGate.evaluate(mapOf("ro.product.vendor.device" to "HWJKM-H"), "kirin710").supported)
        assertTrue(DeviceGate.evaluate(mapOf("ro.product.board" to "JKM"), "kirin710").supported)
    }

    @Test fun rejectsOtherPhones() {
        val generic = mapOf("ro.product.model" to "Pixel 5", "ro.product.device" to "redfin", "ro.hardware" to "redfin")
        val r = DeviceGate.evaluate(generic, "redfin")
        assertFalse(r.supported)
        assertTrue(r.message.startsWith("This updater only supports the Huawei Y9 2019 (JKM-LX2)"))
        // Another Kirin 710 phone (Huawei P30 lite, MAR-LX1A).
        assertFalse(DeviceGate.evaluate(mapOf("ro.product.vendor.model" to "MAR-LX1A", "ro.hardware" to "kirin710"), "kirin710").supported)
        // A JKM name on a different SoC.
        assertFalse(DeviceGate.evaluate(mapOf("ro.product.vendor.model" to "JKM-LX2", "ro.hardware" to "qcom"), "qcom").supported)
        assertFalse(DeviceGate.evaluate(emptyMap(), "").supported)
    }

    @Test fun otherJkmModelsGetANoticeNotARefusal() {
        // Huawei's shared JKM vendor may report another variant on the owner's LX2: not blocked.
        val lx1 = DeviceGate.evaluate(jkmGsi + ("ro.product.vendor.model" to "JKM-LX1"), "kirin710")
        assertTrue(lx1.supported)
        assertTrue(lx1.notice!!.contains("JKM-LX1"))
        assertTrue(lx1.evidence.any { it.contains("JKM-LX1") })
        assertNull(DeviceGate.evaluate(jkmGsi, "kirin710").notice)
        // Still refused on another SoC.
        assertFalse(DeviceGate.evaluate(mapOf("ro.product.vendor.model" to "JKM-LX1", "ro.hardware" to "qcom"), "qcom").supported)
    }

    // ---- recovery paths ----------------------------------------------------------------------

    @Test fun mapsTheCardToExternalSd() {
        val p = "/storage/6471-1425/Download/ExperienceUpdates/ExperienceUpdate-jkm-lx2-pe13.zip"
        assertEquals("/external_sd/Download/ExperienceUpdates/ExperienceUpdate-jkm-lx2-pe13.zip", RecoveryPaths.recoveryPath(p))
        assertTrue(RecoveryPaths.readableByRecovery(p))
        assertEquals("Download/ExperienceUpdates", RecoveryPaths.folderOnCard(p))
        val app = "/storage/6471-1425/Android/data/com.experience.updater/files/ExperienceUpdates/a.zip"
        assertEquals("/external_sd/Android/data/com.experience.updater/files/ExperienceUpdates/a.zip", RecoveryPaths.recoveryPath(app))
        assertEquals("/external_sd/x/a.zip", RecoveryPaths.recoveryPath("/mnt/media_rw/6471-1425/x/a.zip"))
        val saved = Saved("ms:content://media/6471-1425/downloads/12", "a (1).zip", "/storage/6471-1425/Download/ExperienceUpdates/a (1).zip")
        assertEquals("Download/ExperienceUpdates", saved.folder)
        assertEquals("/external_sd/Download/ExperienceUpdates/a (1).zip", saved.recoveryPath)
    }

    @Test fun internalStorageIsNotReadableByThisRecovery() {
        assertFalse(RecoveryPaths.readableByRecovery("/storage/emulated/0/Download/a.zip"))
        assertEquals("/data/media/0/Download/a.zip", RecoveryPaths.recoveryPath("/storage/emulated/0/Download/a.zip"))
        assertNull(RecoveryPaths.removableRelative("/storage/self/primary/a.zip"))
        assertNull(RecoveryPaths.removableRelative("/storage/6471-1425"))
    }

    @Test fun orsOnlyInstallsAndQuotes() {
        assertEquals("install /external_sd/a.zip\n", RecoveryPaths.script("/external_sd/a.zip"))
        try { RecoveryPaths.script("/external_sd/a.zip\nwipe data"); fail() } catch (_: IllegalArgumentException) {}
        val s = RecoveryPaths.rootScript("/external_sd/Download/ExperienceUpdates/it's.zip", "/storage/6471-1425/Download/ExperienceUpdates/it's.zip")
        assertTrue(s.contains("[ -f '/storage/6471-1425/Download/ExperienceUpdates/it'\\''s.zip' ]"))
        assertTrue(s.contains("/cache/recovery") && s.contains("openrecoveryscript"))
        assertTrue(s.contains("reboot recovery"))
        assertFalse(s.contains("wipe"))
        assertFalse(RecoveryPaths.rootScript("/external_sd/a.zip", "/storage/x/a.zip", reboot = false).contains("reboot"))
    }

    @Test fun cancelRemovesBothQueuedScripts() {
        val c = RecoveryPaths.cancelScript()
        assertTrue(c.contains("rm -f /cache/recovery/openrecoveryscript /data/cache/recovery/openrecoveryscript"))
        assertTrue(c.contains("ORS_CANCELLED"))
        assertFalse(c.contains("reboot"))
        // Exactly the two places rootScript writes to.
        val s = RecoveryPaths.rootScript("/external_sd/a.zip", "/storage/x/a.zip")
        assertTrue(s.contains("d=/cache/recovery") && s.contains("d=/data/cache/recovery"))
    }

    // ---- install steps -----------------------------------------------------------------------

    private val device = Installed(33, false, null, 1L)

    @Test fun manualStepsKeepData() {
        val o = Selection.classify(build(34, "PE14.1"), device)!!
        val steps = InstallSteps.manual("X.zip", "Download/ExperienceUpdates", o)
        assertTrue(steps.any { it == "Turn the phone off." })
        assertTrue(steps.any { it.contains("Power + Volume Up") })
        assertTrue(steps.any { it.contains("Apply update from SD card") && it.contains("X.zip") && it.contains("Download/ExperienceUpdates") })
        assertTrue(steps.last().startsWith("Choose Reboot system now"))
        assertFalse(steps.any { it.contains("Factory data reset") })
    }

    @Test fun manualStepsEraseBeforeReboot() {
        for (o in listOf(
            Selection.classify(build(32, "EXP2.0", eui = true), device)!!, // downgrade
            Selection.classify(build(34, "PE14.1", data = DataPolicy.Erase), device)!!,
        )) {
            val steps = InstallSteps.manual("X.zip", "Download/ExperienceUpdates", o)
            val reset = steps.indexOfFirst { it.contains("Factory data reset") }
            val install = steps.indexOfFirst { it.contains("Apply update from SD card") }
            assertTrue(reset > install)
            assertTrue(reset < steps.indexOfFirst { it.startsWith("Choose Reboot system now") })
            assertTrue(InstallSteps.automaticNote(o).contains("Factory data reset"))
        }
    }

    @Test fun selfErasingBuildsHaveNoSecondReset() {
        val selfErasing = build(32, "EXP2.1.0.1.pe", data = DataPolicy.Erase).copy(selfErasing = true)
        val withSteps = selfErasing.copy(extraFlash = listOf("This zip restarts the phone into the new recovery by itself, which erases the phone. Only if it stops, choose Factory data reset."))
        val steps = InstallSteps.manual("X.zip", "Download/ExperienceUpdates", Selection.classify(withSteps, device)!!)
        // The build's own step is the only reset instruction: no contradictory "choose Factory data reset" afterwards.
        assertEquals(1, steps.count { it.contains("Factory data reset") })
        assertFalse(steps.any { it.startsWith("When the install has finished") })
        val bare = InstallSteps.manual("X.zip", "Download/ExperienceUpdates", Selection.classify(selfErasing, device)!!)
        assertTrue(bare.any { it.startsWith("This zip erases the phone by itself") })
        assertTrue(InstallSteps.automaticNote(Selection.classify(selfErasing, device)!!).contains("erases the phone by itself"))
    }

    // ---- install records -----------------------------------------------------------------------

    @Test fun pendingIsConfirmedOnlyAfterTheSystemChanged() {
        val pending = InstallRecords.State(InstallRecords.Pending("PE13.1", 33, 100), null)
        // Same system: still pending.
        assertEquals(pending, InstallRecords.reconcile(pending, 32, 100))
        // New system at the right API level: confirmed.
        val after = InstallRecords.reconcile(pending, 33, 200)
        assertNull(after.pending)
        assertEquals(InstallRecords.Confirmed("PE13.1", 33, 200), after.confirmed)
        assertEquals("PE13.1", InstallRecords.installedBuild("", after))
        // Something else flashed: dropped.
        assertNull(InstallRecords.reconcile(pending, 34, 200).confirmed)
        assertNull(InstallRecords.reconcile(after, 33, 300).confirmed)
        // Experience UI's own property wins.
        assertEquals("EXP2.0.0.1.user", InstallRecords.installedBuild("EXP2.0.0.1.user", after))
    }

    // ---- download helpers & base name ------------------------------------------------------------

    @Test fun fileNamesOnTheCardAreBuildSpecific() {
        val a = build(33, "PE13.202612141200").copy(url = "https://x/ExperienceUpdate-jkm-lx2-pe13-personal.zip")
        val b = a.copy(buildNumber = "PE13.202701010000")
        assertEquals("PE13.202612141200-ExperienceUpdate-jkm-lx2-pe13-personal.zip", Downloader.targetName(a))
        assertFalse(Downloader.targetName(a) == Downloader.targetName(b))
        assertEquals("a_b-x.zip", Downloader.targetName(a.copy(buildNumber = "a/b", url = "https://x/x.zip")))
    }

    @Test fun resumeRules() {
        assertEquals(0L, Downloader.resumeOffset(0, 100))
        assertEquals(40L, Downloader.resumeOffset(40, 100))
        assertEquals(0L, Downloader.resumeOffset(140, 100))
        assertTrue(Downloader.continuesAt(206, "bytes 40-99/100", 40))
        assertFalse(Downloader.continuesAt(206, "bytes 0-99/100", 40))
        assertFalse(Downloader.continuesAt(200, null, 40))
        assertTrue(Downloader.continuesAt(200, null, 0))
    }

    @Test fun baseNames() {
        assertEquals("Pixel Experience 12.1", DeviceInfo.baseName("", "", "PixelExperience_treble_arm64_bvN-12.1-20221117-0952-UNOFFICIAL", "twelve", "12"))
        assertEquals("Experience UI 2.0", DeviceInfo.baseName("Experience UI 2.0", "2.0.0", "PixelExperience_x-12.1-20221117-0952-UNOFFICIAL", "twelve", "12"))
        assertEquals("Android 14", DeviceInfo.baseName("", "", "", "", "14"))
    }
}
