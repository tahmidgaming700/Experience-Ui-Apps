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

    /** The owner's JKM-LX2 on the PE GSI (1.1): no JKM name anywhere, only the Kirin 710. */
    private val kirinOnlyGsi = mapOf(
        "ro.product.model" to "mainline", "ro.product.device" to "phhgsi_arm64_ab", "ro.product.name" to "treble_arm64_bvN",
        "ro.build.product" to "phhgsi_arm64_ab",
        "ro.hardware" to "kirin710", "ro.board.platform" to "kirin710",
    )

    @Test fun kirin710OnlyIsAcceptedWithANotice() {
        val r = DeviceGate.evaluate(kirinOnlyGsi, "kirin710")
        assertTrue(r.message, r.supported)
        // kirin710 is the code name of the Bangladeshi / global JKM-LX2.
        assertEquals("Huawei Y9 2019 (JKM-LX2, Kirin 710)", r.message)
        assertEquals(DeviceGate.KIRIN_TITLE, r.noticeTitle)
        val n = r.notice!!
        assertTrue(n.contains("reports Kirin 710"))
        assertTrue(n.contains("JKM is the Chinese variant"))
        assertTrue(n.contains("only for the Huawei Y9 2019 (JKM-LX2)"))
        for (phone in listOf("Honor 8X", "P30 lite", "Mate 20 lite", "nova 3i")) assertTrue(phone, n.contains(phone))
        assertTrue(n.contains("check the phone's partitions and vendor before they write anything"))
        assertTrue(n.contains("not been tried on any phone"))
        assertTrue(r.evidence.contains("soc=kirin710"))
        // Build.HARDWARE alone is enough.
        assertTrue(DeviceGate.evaluate(emptyMap(), "kirin710").supported)
        assertTrue(DeviceGate.evaluate(mapOf("ro.board.platform" to "hi6260"), "").supported)
    }

    @Test fun identityPropertiesThatAreLiterallyKirin710() {
        // What the owner's phone reports: the vendor/board identity is the chip's name.
        val props = kirinOnlyGsi + mapOf(
            "ro.product.vendor.device" to "kirin710", "ro.product.vendor.name" to "kirin710",
            "ro.product.vendor.model" to "kirin710", "ro.product.board" to "kirin710", "ro.product.odm.device" to "kirin710",
        )
        val r = DeviceGate.evaluate(props, "kirin710")
        assertTrue(r.message, r.supported)
        assertEquals(DeviceGate.KIRIN_LABEL, r.message)
        assertTrue(r.evidence.contains("ro.product.vendor.device=kirin710"))
        assertTrue(r.evidence.contains("ro.product.board=kirin710"))
        // Identity says kirin710 even when the SoC properties are missing (no Build.HARDWARE).
        assertTrue(DeviceGate.evaluate(mapOf("ro.product.board" to "Kirin710"), "").supported)
        // ... but not when the SoC is something else.
        assertFalse(DeviceGate.evaluate(mapOf("ro.product.board" to "kirin710", "ro.hardware" to "qcom"), "qcom").supported)
    }

    @Test fun kirin710WithAnotherProductIsRefused() {
        // Other Kirin 710 phones that name themselves.
        for ((k, v) in listOf(
            "ro.product.vendor.model" to "MAR-LX1A", "ro.product.odm.model" to "JSN-L21", "ro.product.model" to "SNE-LX1",
            "ro.product.vendor.device" to "HWINE", "ro.product.vendor.device" to "HWPOT-H",
            // Lower-case and multi-letter variant suffixes (nova 3i, Honor 10 Lite, Honor 8X China).
            "ro.product.model" to "INE-LX1r", "ro.product.vendor.model" to "HRY-LX1MEB", "ro.product.vendor.model" to "JSN-AL00a",
            "ro.product.odm.model" to "HRY-AL00Ta",
            // A device code through ro.product.board or an odm key (vendor side).
            "ro.product.board" to "HWMAR", "ro.product.odm.device" to "HWJSN-H",
        )) {
            val r = DeviceGate.evaluate(kirinOnlyGsi + (k to v), "kirin710")
            assertFalse("$k=$v", r.supported)
            assertTrue(r.message, r.message.contains(v))
            assertTrue(r.evidence.contains("$k=$v"))
        }
        // GSI names and spoofed Pixels are not "another product".
        for (v in listOf("AOSP-ARM64", "Pixel 7 Pro", "GA02099", "generic", "phhgsi_arm64_ab", "aosp-arm64", "gsi-ab12", "ABC-DE12abcd")) {
            assertTrue(v, DeviceGate.evaluate(kirinOnlyGsi + ("ro.product.model" to v), "kirin710").supported)
        }
        // A bare device code is only trusted from the vendor side.
        assertTrue(DeviceGate.evaluate(kirinOnlyGsi + ("ro.product.device" to "HWMAR"), "kirin710").supported)
    }

    @Test fun deviceTreeEvidence() {
        // A JKM product in the device tree: a JKM identity, no notice.
        val dtJkm = DeviceGate.evaluate(kirinOnlyGsi + ("dt:hisi,product_name" to "JKM-LX2"), "kirin710")
        assertTrue(dtJkm.supported)
        assertEquals(DeviceGate.LABEL, dtJkm.message)
        assertNull(dtJkm.notice)
        assertTrue(dtJkm.evidence.contains("dt:hisi,product_name=JKM-LX2"))
        assertTrue(DeviceGate.evaluate(kirinOnlyGsi + ("dt:hisi,boardname" to "Jackman_LX2_VN1"), "kirin710").let { it.supported && it.notice == null })
        // Another JKM model in the device tree: the usual other-JKM notice.
        val dtLx1 = DeviceGate.evaluate(kirinOnlyGsi + ("dt:hisi,product_name" to "JKM-LX1"), "kirin710")
        assertTrue(dtLx1.supported)
        assertEquals(DeviceGate.OTHER_JKM_TITLE, dtLx1.noticeTitle)
        // Another product in the device tree: never a refusal (what the owner's kernel writes there
        // is unknown), only a notice and evidence, with or without JKM properties.
        val dtMar = DeviceGate.evaluate(kirinOnlyGsi + ("dt:hisi,product_name" to "MAR-LX1A"), "kirin710")
        assertTrue(dtMar.supported)
        assertEquals(DeviceGate.KIRIN_LABEL, dtMar.message)
        assertEquals(DeviceGate.DT_OTHER_TITLE, dtMar.noticeTitle)
        assertTrue(dtMar.notice!!.contains("names MAR-LX1A"))
        assertTrue(dtMar.notice!!.contains("reports Kirin 710"))
        assertTrue(dtMar.evidence.contains("dt:hisi,product_name=MAR-LX1A"))
        for ((k, v) in listOf("dt:hisi,boardname" to "JSN_L21_VN1", "dt:model" to "HRY-LX1MEB", "dt:hisi,product_name" to "INE-LX1r")) {
            val r = DeviceGate.evaluate(jkmGsi + (k to v), "kirin710")
            assertTrue("$k=$v", r.supported)
            assertEquals(DeviceGate.LABEL, r.message)
            assertEquals(DeviceGate.DT_OTHER_TITLE, r.noticeTitle)
            assertTrue(r.notice!!.contains(v))
            assertTrue(r.evidence.contains("$k=$v"))
        }
        // ... but it does not make an otherwise refused phone acceptable either.
        assertFalse(DeviceGate.evaluate(mapOf("dt:hisi,product_name" to "MAR-LX1A", "ro.hardware" to "qcom"), "qcom").supported)
        assertFalse(DeviceGate.evaluate(kirinOnlyGsi + ("ro.product.vendor.model" to "MAR-LX1A") + ("dt:model" to "JSN-L21"), "kirin710").supported)
        // Neutral device-tree values change nothing; they are shown as evidence.
        val dtChip = DeviceGate.evaluate(kirinOnlyGsi + ("dt:model" to "hi6260"), "kirin710")
        assertTrue(dtChip.supported)
        assertEquals(DeviceGate.KIRIN_LABEL, dtChip.message)
        val dtOther = DeviceGate.evaluate(kirinOnlyGsi + ("dt:model" to "Huawei Technologies, Inc."), "kirin710")
        assertTrue(dtOther.supported)
        assertTrue(dtOther.evidence.contains("dt:model=Huawei Technologies, Inc."))
        // The device tree alone does not make another SoC acceptable.
        assertFalse(DeviceGate.evaluate(mapOf("dt:hisi,product_name" to "JKM-LX2", "ro.hardware" to "qcom"), "qcom").supported)
    }

    @Test fun deviceTreeFilesAreReadBestEffort() {
        val root = java.nio.file.Files.createTempDirectory("dt").toFile()
        try {
            val a = java.io.File(root, "a").apply { mkdirs() }
            val b = java.io.File(root, "b").apply { mkdirs() }
            java.io.File(a, "hisi,product_name").writeBytes("JKM-LX2\u0000".toByteArray())
            java.io.File(a, "model").writeBytes("\u0000hi6260 \u0000rest".toByteArray())
            java.io.File(a, "binary").writeBytes(byteArrayOf(0x01, 0x02, 0x41, 0x00))
            java.io.File(a, "big").writeBytes(ByteArray(300) { 0x41 })
            java.io.File(b, "hisi,boardname").writeBytes("Jackman_LX2_VN1\u0000".toByteArray())
            java.io.File(a, "dir").mkdirs()
            val dirs = listOf(a, b)
            assertEquals("JKM-LX2", DeviceInfo.deviceTree("hisi,product_name", dirs))
            assertEquals("hi6260", DeviceInfo.deviceTree("model", dirs))
            assertEquals("Jackman_LX2_VN1", DeviceInfo.deviceTree("hisi,boardname", dirs))   // second directory
            assertNull(DeviceInfo.deviceTree("binary", dirs))
            assertNull(DeviceInfo.deviceTree("big", dirs))
            assertNull(DeviceInfo.deviceTree("dir", dirs))
            assertNull(DeviceInfo.deviceTree("missing", dirs))
            assertNull(DeviceInfo.deviceTree("hisi,product_name", listOf(java.io.File(root, "nowhere"))))
        } finally {
            root.deleteRecursively()
        }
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
        // EarthOS's own property wins.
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
        assertEquals("EarthOS 2.0", DeviceInfo.baseName("EarthOS 2.0", "2.0.0", "PixelExperience_x-12.1-20221117-0952-UNOFFICIAL", "twelve", "12"))
        assertEquals("Android 14", DeviceInfo.baseName("", "", "", "", "14"))
    }

    // ── Harmony Recovery root path (EarthOS drives Harmony, not TWRP) ──────

    @Test fun harmonyCommandWritesUpdatePackage() {
        assertEquals("--update_package=/external_sd/Download/EarthOS.zip\n",
            RecoveryPaths.harmonyCommand("/external_sd/Download/EarthOS.zip"))
        assertEquals("--update_package=/external_sd/a.zip\n--wipe_cache\n",
            RecoveryPaths.harmonyCommand("/external_sd/a.zip", wipeCache = true))
    }

    @Test fun harmonyRootScriptQueuesCommandAndReboots() {
        val s = RecoveryPaths.harmonyRootScript("/external_sd/a.zip", "/storage/6471-1425/a.zip")
        assertTrue(s.contains("/cache/recovery")); assertTrue(s.contains("\"\$d/command\""))
        assertTrue(s.contains("--update_package=/external_sd/a.zip"))
        assertTrue(s.contains("HR_OK"))
        assertTrue(s.contains("reboot recovery"))
        assertFalse(s.contains("openrecoveryscript"))  // not TWRP
    }

    @Test fun harmonyRootScriptNoRebootStopsBeforeReboot() {
        val s = RecoveryPaths.harmonyRootScript("/external_sd/a.zip", "/x/a.zip", reboot = false)
        assertTrue(s.contains("HR_OK")); assertFalse(s.contains("reboot recovery"))
    }

    @Test fun harmonyCancelRemovesBothCommandFiles() {
        val s = RecoveryPaths.harmonyCancelScript()
        assertTrue(s.contains("/cache/recovery/command"))
        assertTrue(s.contains("/data/cache/recovery/command"))
        assertTrue(s.contains("HR_CANCELLED"))
    }

    @Test fun kindDispatcherPicksRightScriptAndMarkers() {
        val h = RecoveryPaths.rootScriptFor(RecoveryPaths.Kind.HARMONY, "/external_sd/a.zip", "/x/a.zip")
        val t = RecoveryPaths.rootScriptFor(RecoveryPaths.Kind.TWRP, "/external_sd/a.zip", "/x/a.zip")
        assertTrue(h.contains("command") && !h.contains("openrecoveryscript"))
        assertTrue(t.contains("openrecoveryscript"))
        assertEquals("HR_OK", RecoveryPaths.okMarker(RecoveryPaths.Kind.HARMONY))
        assertEquals("ORS_OK", RecoveryPaths.okMarker(RecoveryPaths.Kind.TWRP))
        assertEquals("HR_CANCELLED", RecoveryPaths.cancelledMarker(RecoveryPaths.Kind.HARMONY))
        assertEquals("ORS_CANCELLED", RecoveryPaths.cancelledMarker(RecoveryPaths.Kind.TWRP))
    }

    // ── Multi-zip install (the Altura set, flashed by the normal recovery) ──────

    @Test fun multiZipOrsInstallsEachInOrder() {
        assertEquals(
            "install /external_sd/a.zip\ninstall /external_sd/b.zip\n",
            RecoveryPaths.scriptMulti(listOf("/external_sd/a.zip", "/external_sd/b.zip")),
        )
        assertEquals(
            "--update_package=/external_sd/a.zip\n--update_package=/external_sd/b.zip\n",
            RecoveryPaths.harmonyCommandMulti(listOf("/external_sd/a.zip", "/external_sd/b.zip")),
        )
        // A bad path (newline) is still rejected per-zip.
        try { RecoveryPaths.scriptMulti(listOf("/external_sd/a.zip\nwipe data")); fail() } catch (_: IllegalArgumentException) {}
        try { RecoveryPaths.scriptMulti(emptyList()); fail() } catch (_: IllegalArgumentException) {}
    }

    @Test fun multiRootScriptChecksEveryZipAndReboots() {
        val twrp = RecoveryPaths.rootScriptMultiFor(
            RecoveryPaths.Kind.TWRP,
            listOf("/external_sd/a.zip", "/external_sd/b.zip"),
            listOf("/storage/6471-1425/a.zip", "/storage/6471-1425/b.zip"),
        )
        assertTrue(twrp.contains("[ -f '/storage/6471-1425/a.zip' ]"))
        assertTrue(twrp.contains("[ -f '/storage/6471-1425/b.zip' ]"))
        assertTrue(twrp.contains("install /external_sd/a.zip") && twrp.contains("install /external_sd/b.zip"))
        assertTrue(twrp.contains("openrecoveryscript"))
        assertTrue(twrp.contains("ORS_OK"))
        assertTrue(twrp.contains("reboot recovery"))
        assertFalse(twrp.contains("wipe"))
        // Harmony kind writes the command file with one --update_package per zip, HR markers.
        val harmony = RecoveryPaths.rootScriptMultiFor(
            RecoveryPaths.Kind.HARMONY,
            listOf("/external_sd/a.zip", "/external_sd/b.zip"),
            listOf("/storage/x/a.zip", "/storage/x/b.zip"),
        )
        assertTrue(harmony.contains("--update_package=/external_sd/a.zip"))
        assertTrue(harmony.contains("--update_package=/external_sd/b.zip"))
        assertTrue(harmony.contains("\"\$d/command\""))
        assertTrue(harmony.contains("HR_OK"))
        assertFalse(harmony.contains("openrecoveryscript"))
        // reboot = false stops before the reboot; mismatched lists are rejected.
        assertFalse(RecoveryPaths.rootScriptMultiFor(RecoveryPaths.Kind.TWRP, listOf("/external_sd/a.zip"), listOf("/x/a.zip"), reboot = false).contains("reboot recovery"))
        try { RecoveryPaths.rootScriptMultiFor(RecoveryPaths.Kind.TWRP, listOf("/external_sd/a.zip"), listOf("/x/a.zip", "/x/b.zip")); fail() } catch (_: IllegalArgumentException) {}
        // The single-zip cancel clears the same queue files (no new cancel needed).
        assertTrue(RecoveryPaths.cancelScriptFor(RecoveryPaths.Kind.TWRP).contains("openrecoveryscript"))
        assertTrue(RecoveryPaths.cancelScriptFor(RecoveryPaths.Kind.HARMONY).contains("/cache/recovery/command"))
    }

    @Test fun artifactFileNamesComeFromTheUrl() {
        assertEquals("AlturaOS-Mobile-Y9-1.1-rootfs-part1.zip", Downloader.artifactFileName("https://x/y/AlturaOS-Mobile-Y9-1.1-rootfs-part1.zip"))
        assertEquals("k.img", Downloader.artifactFileName("https://x/k.img?token=abc"))
        assertEquals("a_b.zip", Downloader.artifactFileName("https://x/a b.zip"))
        assertEquals("altura-part", Downloader.artifactFileName("https://x/"))
    }

    @Test fun recoveryKindDetectsHarmonyOnEarthos() {
        assertEquals(RecoveryPaths.Kind.HARMONY, DeviceInfo.recoveryKindFor("Harmony", ""))
        assertEquals(RecoveryPaths.Kind.HARMONY, DeviceInfo.recoveryKindFor("", "1"))
        assertEquals(RecoveryPaths.Kind.TWRP, DeviceInfo.recoveryKindFor("", ""))
        assertEquals(RecoveryPaths.Kind.TWRP, DeviceInfo.recoveryKindFor("Huawei", "0"))
    }
}
