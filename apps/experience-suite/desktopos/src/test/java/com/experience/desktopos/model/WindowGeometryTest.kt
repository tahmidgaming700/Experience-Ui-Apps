package com.experience.desktopos.model

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class WindowGeometryTest {
    private val noInsets = Box(0, 0, 0, 0)

    @Test fun workAreaLeavesRoomForTaskbarAndBars() {
        // 1920x1080 at 1.5x: taskbar 84 px.
        assertEquals(Box(0, 36, 1920, 1080 - 84), WindowGeometry.workArea(1920, 1080, Box(0, 36, 0, 0), 1.5f, TaskbarPosition.BOTTOM))
        assertEquals(Box(84, 0, 1920, 1080), WindowGeometry.workArea(1920, 1080, noInsets, 1.5f, TaskbarPosition.LEFT))
    }

    @Test fun maximizedFillsTheWorkArea() {
        val work = WindowGeometry.workArea(1280, 720, noInsets, 1f, TaskbarPosition.BOTTOM)
        assertEquals(work, WindowGeometry.launchBounds(work, maximized = true, cascadeIndex = 3, density = 1f))
    }

    @Test fun windowsFitAndCascadeFrom720pTo4k() {
        for ((w, h, d) in listOf(Triple(1280, 720, 1f), Triple(1920, 1080, 1.5f), Triple(2560, 1440, 2f), Triple(3840, 2160, 2f), Triple(3840, 2160, 3f))) {
            val work = WindowGeometry.workArea(w, h, noInsets, d, TaskbarPosition.BOTTOM)
            val seen = HashSet<Box>()
            for (i in 0 until WindowGeometry.CASCADE_STEPS) {
                val b = WindowGeometry.launchBounds(work, maximized = false, cascadeIndex = i, density = d)
                assertTrue("$w x $h @$d #$i $b inside $work", b.left >= work.left && b.top >= work.top && b.right <= work.right && b.bottom <= work.bottom)
                assertTrue("not tiny", b.width >= (WindowGeometry.MIN_WIDTH_DP * d).toInt().coerceAtMost(work.width))
                assertTrue("smaller than the desktop", b.width < work.width && b.height < work.height)
                seen += b
            }
            assertEquals("each cascade step is a new position", WindowGeometry.CASCADE_STEPS, seen.size)
            assertEquals("cascade wraps", WindowGeometry.launchBounds(work, false, 0, d), WindowGeometry.launchBounds(work, false, WindowGeometry.CASCADE_STEPS, d))
        }
    }

    @Test fun tinyDisplaysClampToTheWorkArea() {
        val work = Box(0, 0, 300, 200)
        val b = WindowGeometry.launchBounds(work, maximized = false, cascadeIndex = 1, density = 1f)
        assertEquals(work, b)
        assertNotEquals(Box(0, 0, 0, 0), b)
    }
}
