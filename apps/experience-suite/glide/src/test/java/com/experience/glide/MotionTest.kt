package com.experience.glide

import com.experience.glide.motion.FrameStats
import com.experience.glide.motion.ScrollPhysics
import com.experience.glide.motion.Spring
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MotionTest {
    private fun springAfter(seconds: Float, fps: Int): Float {
        val spring = Spring().apply { start(0f, 1000f, 0f) }
        repeat((seconds * fps).toInt()) { spring.step(1f / fps) }
        return spring.value
    }

    @Test fun `spring follows the same path at 30 and 60 fps`() {
        assertEquals(springAfter(0.1f, 60), springAfter(0.1f, 30), 0.5f)
    }

    @Test fun `spring arrives without passing its target`() {
        val spring = Spring().apply { start(0f, 1000f, 0f) }
        var frames = 0
        while (spring.step(1f / 60)) {
            assertTrue(spring.value <= 1000f)
            frames++
        }
        assertEquals(1000f, spring.value, 0f)
        assertTrue("took $frames frames", frames in 10..45)
    }

    @Test fun `fling slows down and stops inside the list`() {
        val list = ScrollPhysics().apply { setRange(100_000f); release(3000f) }
        var last = list.offset
        repeat(600) {
            list.step(1f / 60)
            assertTrue(list.offset >= last)
            last = list.offset
        }
        assertFalse(list.moving)
        assertEquals(3000f / 2.4f, list.offset, 20f)
    }

    @Test fun `fling past the end springs back to the end`() {
        val list = ScrollPhysics().apply { setRange(500f); release(8000f) }
        var furthest = 0f
        repeat(600) { list.step(1f / 60); furthest = maxOf(furthest, list.offset) }
        assertTrue(furthest > 500f)
        assertEquals(500f, list.offset, 0f)
        assertFalse(list.moving)
    }

    @Test fun `dragging past the top resists and returns`() {
        val list = ScrollPhysics().apply { setRange(500f) }
        list.dragBy(-10f)
        list.dragBy(-100f)
        assertEquals(-45f, list.offset, 0.01f)
        list.release(0f)
        repeat(200) { list.step(1f / 60) }
        assertEquals(0f, list.offset, 0f)
    }

    @Test fun `frame stats count late frames`() {
        val stats = FrameStats()
        listOf(8L, 12L, 40L).forEach { stats.add(it * 1_000_000, 16_666_667) }
        assertEquals(listOf(3, 1, 40), listOf(stats.frames, stats.late, stats.slowestMs))
    }
}
