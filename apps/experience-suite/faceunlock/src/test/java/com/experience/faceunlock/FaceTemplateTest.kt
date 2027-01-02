package com.experience.faceunlock

import com.experience.faceunlock.logic.FaceTemplate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.sqrt

/**
 * Pure-JVM unit tests for the template maths: normalisation, cosine similarity, frame averaging,
 * the match/threshold decision and (de)serialisation. No Android, no camera, no device.
 */
class FaceTemplateTest {

    private fun norm(v: FloatArray): Double {
        var s = 0.0; for (x in v) s += x.toDouble() * x; return sqrt(s)
    }

    @Test fun normalize_produces_unit_vector() {
        val n = FaceTemplate.normalize(floatArrayOf(3f, 4f))
        assertEquals(1.0, norm(n), 1e-5)
        assertEquals(0.6f, n[0], 1e-5f)
        assertEquals(0.8f, n[1], 1e-5f)
    }

    @Test fun normalize_zero_vector_is_unchanged() {
        val z = floatArrayOf(0f, 0f, 0f)
        assertEquals(0.0, norm(FaceTemplate.normalize(z)), 1e-9)
    }

    @Test fun cosine_identical_is_one_orthogonal_is_zero() {
        val a = FaceTemplate.normalize(floatArrayOf(1f, 2f, 3f))
        assertEquals(1f, FaceTemplate.cosine(a, a), 1e-5f)
        val x = FaceTemplate.normalize(floatArrayOf(1f, 0f))
        val y = FaceTemplate.normalize(floatArrayOf(0f, 1f))
        assertEquals(0f, FaceTemplate.cosine(x, y), 1e-5f)
    }

    @Test fun average_of_frames_is_normalised_mean() {
        val t = FaceTemplate.average(listOf(floatArrayOf(1f, 0f), floatArrayOf(0f, 1f)))
        assertEquals(2, t.frames)
        assertEquals(1.0, norm(t.vector), 1e-5)
        // mean (0.5,0.5) normalised -> (0.707,0.707)
        assertEquals(t.vector[0], t.vector[1], 1e-6f)
    }

    @Test fun matches_respects_threshold() {
        val enrolled = FaceTemplate.average(listOf(floatArrayOf(1f, 0.05f, 0.02f)))
        // near-identical probe should match
        assertTrue(FaceTemplate.matches(enrolled, floatArrayOf(1f, 0.05f, 0.02f), 0.92f))
        // a very different probe should not
        assertFalse(FaceTemplate.matches(enrolled, floatArrayOf(-1f, 0.9f, -0.4f), 0.92f))
    }

    @Test fun serialize_round_trips() {
        val t = FaceTemplate.average(listOf(floatArrayOf(0.1f, -0.2f, 0.33f, 0.44f)))
        val back = FaceTemplate.deserialize(FaceTemplate.serialize(t))!!
        assertEquals(t.frames, back.frames)
        assertTrue(t.vector.contentEquals(back.vector))
    }

    @Test fun deserialize_rejects_bad_input() {
        assertNull(FaceTemplate.deserialize(null))
        assertNull(FaceTemplate.deserialize(""))
        assertNull(FaceTemplate.deserialize("garbage"))
        assertNull(FaceTemplate.deserialize("v999:1:0.1,0.2")) // wrong version
        assertNull(FaceTemplate.deserialize("v${FaceTemplate.VERSION}:x:0.1")) // bad frame count
        assertNull(FaceTemplate.deserialize("v${FaceTemplate.VERSION}:1:0.1,abc,0.3")) // non-float
    }
}
