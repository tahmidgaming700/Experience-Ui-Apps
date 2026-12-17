package com.experience.desktopkit

import com.experience.desktopkit.logic.ExperienceMark
import com.experience.desktopkit.logic.RootGrant
import com.experience.desktopkit.logic.WallpaperRenderer
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.util.concurrent.TimeUnit

/** Plain JUnit: the root grant command and its outcomes, and the wallpaper renderer. */
class RootAndRendererTest {
    private class FakeProcess(private val exit: Int, output: String, private val hangs: Boolean = false) : Process() {
        private val stdout = ByteArrayInputStream(output.toByteArray())
        var destroyed = false
        override fun getOutputStream(): OutputStream = ByteArrayOutputStream()
        override fun getInputStream(): InputStream = stdout
        override fun getErrorStream(): InputStream = ByteArrayInputStream(ByteArray(0))
        override fun waitFor(): Int = exit
        override fun waitFor(timeout: Long, unit: TimeUnit): Boolean = !hangs
        override fun exitValue(): Int = exit
        override fun destroy() { destroyed = true }
    }

    @Test fun theOnlyRootCommandIsThePermissionGrant() {
        assertEquals("pm grant com.experience.desktopkit android.permission.WRITE_SECURE_SETTINGS", RootGrant.GRANT_COMMAND)
        assertEquals("adb shell pm grant com.experience.desktopkit android.permission.WRITE_SECURE_SETTINGS", RootGrant.ADB_COMMAND)
        assertEquals(listOf("su", "-c", "pm grant com.experience.desktopkit android.permission.WRITE_SECURE_SETTINGS"), RootGrant.SU_COMMAND)
        assertEquals(BuildConfig.APPLICATION_ID, RootGrant.PACKAGE)
    }

    @Test fun grantedWhenSuSucceedsAndThePermissionIsThere() {
        var argv: List<String>? = null
        val r = RootGrant.run(isGranted = { true }) { argv = it; FakeProcess(0, "") }
        assertEquals(RootGrant.Outcome.Granted, r)
        assertEquals(RootGrant.SU_COMMAND, argv)
    }

    @Test fun missingSu() {
        val r = RootGrant.run(isGranted = { false }) { throw IOException("Cannot run program \"su\": error=2, No such file or directory") }
        assertTrue(r is RootGrant.Outcome.NoSu)
        assertTrue(r.message, r.message.contains("KernelSU"))
        assertTrue(r.message, r.message.contains("No such file or directory"))
    }

    @Test fun deniedBySu() {
        val r = RootGrant.run(isGranted = { false }) { FakeProcess(1, "Permission denied") }
        assertEquals(RootGrant.Outcome.Denied(1, "Permission denied"), r)
        assertTrue(r.message.contains("Permission denied"))
    }

    @Test fun exitZeroButNotGranted() {
        val r = RootGrant.run(isGranted = { false }) { FakeProcess(0, "Unknown permission") }
        assertEquals(RootGrant.Outcome.NotGranted("Unknown permission"), r)
    }

    @Test fun timeoutDestroysTheProcess() {
        val p = FakeProcess(0, "", hangs = true)
        val r = RootGrant.run(isGranted = { true }, timeoutSeconds = 1) { p }
        assertEquals(RootGrant.Outcome.TimedOut, r)
        assertTrue(p.destroyed)
    }

    // ---- wallpaper ----

    @Test fun rendersTheRequestedSize() {
        listOf(1 to 1, 2 to 3, 320 to 180, 180 to 320, 97 to 61).forEach { (w, h) ->
            val px = WallpaperRenderer.render(w, h)
            assertEquals(w * h, px.size)
            assertTrue(px.all { (it ushr 24) == 0xFF })
        }
    }

    @Test fun renderingIsDeterministic() {
        assertArrayEquals(WallpaperRenderer.render(640, 360), WallpaperRenderer.render(640, 360))
        assertArrayEquals(WallpaperRenderer.render(144, 256), WallpaperRenderer.render(144, 256))
        assertFalse(WallpaperRenderer.render(640, 360).contentEquals(WallpaperRenderer.render(360, 640)))
    }

    @Test fun theMarkIsInTheMiddle() {
        val w = 800
        val h = 450
        val px = WallpaperRenderer.render(w, h)
        val box = WallpaperRenderer.MARK_BOX * h
        ExperienceMark.BLOBS.forEach { b ->
            val x = (w / 2.0 + b.dx * ExperienceMark.CELL * box).toInt()
            val y = (h / 2.0 + b.dy * ExperienceMark.CELL * box).toInt()
            assertEquals(b.shape.name, b.argb, px[y * w + x])
        }
        // The corners are background (dark), not mark.
        assertTrue(((px[0] shr 16) and 0xFF) < 0x40)
    }

    @Test fun targetSizeIsTheDisplayCappedAt4k() {
        assertEquals(WallpaperRenderer.Size(1920, 1080), WallpaperRenderer.targetSize(1920, 1080))
        assertEquals(WallpaperRenderer.Size(2880, 1800), WallpaperRenderer.targetSize(2880, 1800))
        assertEquals(WallpaperRenderer.Size(3840, 2160), WallpaperRenderer.targetSize(3840, 2160))
        assertEquals(WallpaperRenderer.Size(3840, 2160), WallpaperRenderer.targetSize(7680, 4320))
        assertEquals(WallpaperRenderer.Size(2160, 3840), WallpaperRenderer.targetSize(4320, 7680))
        // 16:10 5K: limited by height, aspect kept.
        assertEquals(WallpaperRenderer.Size(3456, 2160), WallpaperRenderer.targetSize(5120, 3200))
        // Ultra-wide: limited by width.
        assertEquals(WallpaperRenderer.Size(3840, 1080), WallpaperRenderer.targetSize(5120, 1440))
    }
}
