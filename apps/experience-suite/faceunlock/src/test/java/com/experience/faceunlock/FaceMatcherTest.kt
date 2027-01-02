package com.experience.faceunlock

import com.experience.faceunlock.logic.FaceMatcher
import com.experience.faceunlock.logic.FaceTemplate
import com.experience.faceunlock.logic.InMemoryTemplateStore
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Tests the unlock decision (FaceMatcher) and the enrolled-store wrapper with synthetic vectors and
 * an in-memory store. Crucially verifies that a non-match yields NoMatch (so the caller leaves the
 * PIN/pattern lock intact) and that an empty store yields NotEnrolled.
 */
class FaceMatcherTest {

    private fun enrolledStore(vararg v: Float): InMemoryTemplateStore {
        val store = InMemoryTemplateStore()
        store.save(FaceTemplate.average(listOf(floatArrayOf(*v))))
        return store
    }

    @Test fun not_enrolled_when_store_empty() {
        val m = FaceMatcher(InMemoryTemplateStore())
        assertTrue(m.evaluate(floatArrayOf(1f, 0f, 0f)) is FaceMatcher.Decision.NotEnrolled)
    }

    @Test fun matches_same_face() {
        val m = FaceMatcher(enrolledStore(1f, 0.2f, 0.1f, 0.05f))
        val d = m.evaluate(floatArrayOf(1f, 0.2f, 0.1f, 0.05f))
        assertTrue("expected Match, got $d", d is FaceMatcher.Decision.Match)
        assertTrue((d as FaceMatcher.Decision.Match).score > 0.99f)
    }

    @Test fun does_not_match_different_face_and_keeps_fallback() {
        val m = FaceMatcher(enrolledStore(1f, 0.1f, 0.0f, 0.0f))
        val d = m.evaluate(floatArrayOf(-0.6f, 0.8f, -0.9f, 0.5f))
        assertTrue("a different face must NOT match (PIN/pattern stays)", d is FaceMatcher.Decision.NoMatch)
    }

    @Test fun best_frame_wins_in_a_batch() {
        val m = FaceMatcher(enrolledStore(1f, 0.1f, 0.05f, 0.0f))
        val d = m.evaluate(
            listOf(
                floatArrayOf(-1f, 0.9f, -0.2f, 0.7f), // bad frame
                floatArrayOf(1f, 0.1f, 0.05f, 0.0f),  // good frame
            ),
        )
        assertTrue(d is FaceMatcher.Decision.Match)
    }

    @Test fun mismatched_length_probe_is_ignored() {
        val m = FaceMatcher(enrolledStore(1f, 0.1f, 0.05f, 0.0f))
        // only a wrong-length probe -> no usable score -> NoMatch, never a crash
        val d = m.evaluate(floatArrayOf(1f, 0.1f))
        assertTrue(d is FaceMatcher.Decision.NoMatch)
    }

    @Test fun custom_threshold_is_honoured() {
        val strict = FaceMatcher(enrolledStore(1f, 0.0f, 0.0f), threshold = 0.999f)
        // a slightly-off probe clears 0.92 but not 0.999
        val probe = floatArrayOf(0.9f, 0.2f, 0.1f)
        assertTrue(strict.evaluate(probe) is FaceMatcher.Decision.NoMatch)
        val lenient = FaceMatcher(enrolledStore(1f, 0.0f, 0.0f), threshold = 0.90f)
        assertTrue(lenient.evaluate(probe) is FaceMatcher.Decision.Match)
    }

    @Test fun store_save_load_clear_round_trip() {
        val store = InMemoryTemplateStore()
        assertNull(store.load())
        assertEquals(false, store.isEnrolled())
        val t = FaceTemplate.average(listOf(floatArrayOf(0.3f, 0.4f, 0.5f)))
        store.save(t)
        assertTrue(store.isEnrolled())
        assertTrue(store.load()!!.vector.contentEquals(t.vector))
        store.clear()
        assertNull(store.load())
    }
}
