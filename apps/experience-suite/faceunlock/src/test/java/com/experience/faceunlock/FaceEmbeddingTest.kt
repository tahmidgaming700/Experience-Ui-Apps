package com.experience.faceunlock

import com.experience.faceunlock.logic.FaceEmbedding
import com.experience.faceunlock.logic.FaceTemplate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Tests the geometric embedding: fixed dimensionality, degenerate-input handling, and that the
 * descriptor is scale- and translation-invariant (moving/resizing the same face in frame yields an
 * almost identical vector), which is what makes distance-to-camera robust.
 */
class FaceEmbeddingTest {

    private fun p(x: Float, y: Float) = FaceEmbedding.Point(x, y)

    private fun sampleFace(scale: Float, dx: Float, dy: Float) = FaceEmbedding.Geometry(
        leftEye = p(40f * scale + dx, 50f * scale + dy),
        rightEye = p(80f * scale + dx, 50f * scale + dy),
        noseBase = p(60f * scale + dx, 70f * scale + dy),
        mouthLeft = p(45f * scale + dx, 90f * scale + dy),
        mouthRight = p(75f * scale + dx, 90f * scale + dy),
        mouthBottom = p(60f * scale + dx, 100f * scale + dy),
        leftCheek = p(35f * scale + dx, 72f * scale + dy),
        rightCheek = p(85f * scale + dx, 72f * scale + dy),
        leftEar = p(28f * scale + dx, 55f * scale + dy),
        eulerY = 3f,
        eulerZ = -2f,
    )

    @Test fun embedding_has_fixed_dimension() {
        val v = FaceEmbedding.embed(sampleFace(1f, 0f, 0f))
        assertNotNull(v)
        assertEquals(FaceTemplate.EMBED_DIM, v!!.size)
    }

    @Test fun embedding_is_scale_and_translation_invariant() {
        val base = FaceEmbedding.embed(sampleFace(1f, 0f, 0f))!!
        val moved = FaceEmbedding.embed(sampleFace(2.5f, 120f, -60f))!!
        // Same face geometry, different size/position in frame -> near-identical descriptor.
        assertTrue("cosine=${FaceTemplate.cosine(base, moved)}", FaceTemplate.cosine(base, moved) > 0.999f)
    }

    @Test fun different_geometry_gives_lower_similarity() {
        val a = FaceEmbedding.embed(sampleFace(1f, 0f, 0f))!!
        // A face with a much wider mouth and different nose -> should differ measurably.
        val other = FaceEmbedding.embed(
            sampleFace(1f, 0f, 0f).copy(
                mouthLeft = p(20f, 95f), mouthRight = p(100f, 95f), noseBase = p(60f, 60f),
            ),
        )!!
        assertTrue(FaceTemplate.cosine(a, other) < 0.999f)
    }

    @Test fun coincident_eyes_return_null() {
        val g = FaceEmbedding.Geometry(leftEye = p(50f, 50f), rightEye = p(50f, 50f))
        assertNull(FaceEmbedding.embed(g))
    }
}
