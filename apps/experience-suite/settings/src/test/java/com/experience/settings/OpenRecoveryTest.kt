package com.experience.settings

import com.experience.settings.update.ManifestException
import com.experience.settings.update.OpenRecovery
import com.experience.settings.update.UpdateLogic
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

@RunWith(RobolectricTestRunner::class)
class OpenRecoveryTest {
    @Test fun mapsSharedStorageToTheRecoveryView() {
        assertEquals(
            "/data/media/0/Android/data/com.experience.settings/files/updates/a.zip",
            OpenRecovery.recoveryPath("/storage/emulated/0/Android/data/com.experience.settings/files/updates/a.zip"),
        )
        assertEquals("/data/media/0/Download/a.zip", OpenRecovery.recoveryPath("/sdcard/Download/a.zip"))
        assertEquals("/data/data/com.experience.settings/files/updates/a.zip", OpenRecovery.recoveryPath("/data/user/0/com.experience.settings/files/updates/a.zip"))
        assertEquals("/data/media/10/x.zip", OpenRecovery.recoveryPath("/storage/emulated/10/x.zip"))
    }

    @Test fun mapsTheMicroSdCardToExternalSd() {
        val sd = "/storage/6471-1425/Android/data/com.experience.settings/files/updates/a.zip"
        assertEquals("/external_sd/Android/data/com.experience.settings/files/updates/a.zip", OpenRecovery.recoveryPath(sd))
        assertEquals("/external_sd/ExperienceUI/a.zip", OpenRecovery.recoveryPath("/mnt/media_rw/6471-1425/ExperienceUI/a.zip"))
        assertNull(OpenRecovery.removableRelative("/storage/emulated/0/a.zip"))
        assertNull(OpenRecovery.removableRelative("/storage/self/primary/a.zip"))
        assertNull(OpenRecovery.removableRelative("/storage/6471-1425"))
        assertFalse(OpenRecovery.needsDataDecryption(sd))
        assertTrue(OpenRecovery.needsDataDecryption("/storage/emulated/0/a.zip"))
    }

    @Test fun rootScriptChecksTheZipAtItsAndroidPath() {
        val s = OpenRecovery.rootScript("/external_sd/u/a.zip", reboot = false, zipAndroidPath = "/storage/6471-1425/u/a.zip")
        assertTrue(s.contains("[ -f '/storage/6471-1425/u/a.zip' ]"))
        assertTrue(s.contains("install /external_sd/u/a.zip"))
    }

    @Test fun scriptOnlyInstalls() {
        assertEquals("install /data/media/0/a.zip\n", OpenRecovery.script("/data/media/0/a.zip"))
        try { OpenRecovery.script("/data/a.zip\nwipe data"); fail("newline accepted") } catch (_: IllegalArgumentException) {}
        try { OpenRecovery.script("relative.zip"); fail("relative path accepted") } catch (_: IllegalArgumentException) {}
    }

    @Test fun rootScriptWritesOrsAndReboots() {
        val s = OpenRecovery.rootScript("/data/media/0/it's.zip")
        assertTrue(s.contains("[ -f '/data/media/0/it'\\''s.zip' ]"))
        assertTrue(s.contains("/cache/recovery") && s.contains("/data/cache/recovery"))
        assertTrue(s.contains("openrecoveryscript"))
        assertTrue(s.contains("reboot recovery"))
        assertTrue(s.contains("chcon u:object_r:misc_block_device:s0"))
        assertTrue(s.indexOf("chcon") < s.indexOf("reboot recovery"))
        assertFalse(OpenRecovery.rootScript("/data/a.zip", reboot = false).contains("reboot"))
        assertFalse(s.contains("wipe"))
    }

    @Test fun siblingZipOfTheImage() {
        val base = "https://github.com/o/r/releases/download/t/ExperienceUI-1.0.2-arm64_bgS"
        assertEquals("$base.zip", UpdateLogic.siblingZipUrl("$base.img.xz"))
        assertEquals("$base.zip", UpdateLogic.siblingZipUrl("$base.img"))
        assertEquals("$base.zip", UpdateLogic.siblingZipUrl("$base.zip"))
        assertNull(UpdateLogic.siblingZipUrl("http://insecure/x.img.xz"))
        assertNull(UpdateLogic.siblingZipUrl(null))
    }

    @Test fun parsesSha256Files() {
        val h = "b6aa23bdb4519e36228f92a444b7eeb91f778b7bd7a7f8f512c406b8065a41ca"
        assertEquals(h, UpdateLogic.parseSha256File("$h  ExperienceUI-1.0.2-arm64_bgS.zip\n"))
        assertEquals(h, UpdateLogic.parseSha256File(h.uppercase()))
        assertNull(UpdateLogic.parseSha256File("not a hash"))
    }

    private fun manifestWithZip(zip: String) = """
        {"schema_version":1,"sdk":30,"channels":{"stable":{"version":"1.0.3","build_number":"B2",
         "url":"https://e.org/a.img.xz","sha256":"${"a".repeat(64)}","size":5,"recovery_zip":$zip}}}
    """.trimIndent()

    @Test fun parsesOptionalRecoveryZip() {
        val z = UpdateLogic.parse(manifestWithZip("""{"url":"https://e.org/a.zip","sha256":"${"B".repeat(64)}","size":7}"""))
            .channels.getValue("stable").recoveryZip!!
        assertEquals("https://e.org/a.zip", z.url)
        assertEquals("b".repeat(64), z.sha256)
        assertEquals(7L, z.size)
        assertTrue(z.isZip)
        try { UpdateLogic.parse(manifestWithZip("""{"url":"http://e.org/a.zip","sha256":"${"b".repeat(64)}"}""")); fail() } catch (_: ManifestException) {}
        try { UpdateLogic.parse(manifestWithZip("""{"url":"https://e.org/a.zip","sha256":"x"}""")); fail() } catch (_: ManifestException) {}
        assertNull(UpdateLogic.parse(manifestWithZip("null")).channels.getValue("stable").recoveryZip)
    }
}
