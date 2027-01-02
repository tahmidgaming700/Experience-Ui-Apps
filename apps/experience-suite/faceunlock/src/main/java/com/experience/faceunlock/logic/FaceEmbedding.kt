package com.experience.faceunlock.logic

import kotlin.math.abs
import kotlin.math.hypot

/**
 * Turns a detected face's geometry into the fixed-length feature vector used by [FaceTemplate].
 *
 * Pure Kotlin so it is unit-testable on the JVM: the Android/ML Kit adapter (camera/MlKitFaces.kt)
 * extracts the landmark points and head angles from an ML Kit `Face` and calls [embed] here.
 *
 * The descriptor is scale- and translation-invariant: landmark offsets are taken relative to the
 * eye midpoint and divided by the inter-ocular distance, so it does not depend on how close the
 * face is to the camera or where it sits in the frame. This is a geometric, convenience-grade
 * descriptor, not a deep-learning identity embedding.
 */
object FaceEmbedding {

    data class Point(val x: Float, val y: Float)

    /**
     * A detected face. Landmarks are in image pixels (any consistent unit). Missing landmarks are
     * null; [leftEye] and [rightEye] are required to establish scale and orientation.
     */
    data class Geometry(
        val leftEye: Point,
        val rightEye: Point,
        val noseBase: Point? = null,
        val mouthLeft: Point? = null,
        val mouthRight: Point? = null,
        val mouthBottom: Point? = null,
        val leftCheek: Point? = null,
        val rightCheek: Point? = null,
        val leftEar: Point? = null,
        val eulerY: Float = 0f,
        val eulerZ: Float = 0f,
    )

    /**
     * Produces a [FaceTemplate.EMBED_DIM]-length vector. Returns null if the eyes coincide (no usable
     * scale), which the caller treats as "no usable face this frame".
     */
    fun embed(g: Geometry): FloatArray? {
        val cx = (g.leftEye.x + g.rightEye.x) / 2f
        val cy = (g.leftEye.y + g.rightEye.y) / 2f
        val iod = hypot((g.rightEye.x - g.leftEye.x).toDouble(), (g.rightEye.y - g.leftEye.y).toDouble()).toFloat()
        if (iod <= 0.0001f) return null

        fun off(p: Point?): Pair<Float, Float> =
            if (p == null) 0f to 0f else ((p.x - cx) / iod) to ((p.y - cy) / iod)

        val v = ArrayList<Float>(FaceTemplate.EMBED_DIM)
        for (p in listOf(g.leftEye, g.rightEye, g.noseBase, g.mouthLeft, g.mouthRight, g.mouthBottom, g.leftCheek, g.rightCheek, g.leftEar)) {
            val (ox, oy) = off(p)
            v.add(ox); v.add(oy)
        }
        // Head pose, scaled to roughly [-1, 1].
        v.add((g.eulerY / 90f).coerceIn(-1f, 1f))
        v.add((g.eulerZ / 90f).coerceIn(-1f, 1f))
        // Two shape ratios (mouth width and face height relative to the eye distance).
        val mouthWidth = if (g.mouthLeft != null && g.mouthRight != null)
            hypot((g.mouthRight.x - g.mouthLeft.x).toDouble(), (g.mouthRight.y - g.mouthLeft.y).toDouble()).toFloat() / iod else 0f
        val faceHeight = if (g.mouthBottom != null) abs(g.mouthBottom.y - cy) / iod else 0f
        v.add(mouthWidth)
        v.add(faceHeight)

        val arr = v.toFloatArray()
        check(arr.size == FaceTemplate.EMBED_DIM) { "embedding size ${arr.size} != ${FaceTemplate.EMBED_DIM}" }
        return FaceTemplate.normalize(arr)
    }
}
