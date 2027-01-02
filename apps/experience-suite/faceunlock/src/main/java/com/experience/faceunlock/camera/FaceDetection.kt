package com.experience.faceunlock.camera

import com.experience.faceunlock.logic.FaceEmbedding
import com.google.mlkit.vision.face.Face
import com.google.mlkit.vision.face.FaceDetectorOptions
import com.google.mlkit.vision.face.FaceLandmark

/**
 * ML Kit glue: detector configuration and conversion from a detected [Face] to the pure-Kotlin
 * [FaceEmbedding.Geometry] used by the matcher. No recognition/attestation service is used; this is
 * local landmark + eye-open-probability detection only.
 */
object FaceDetection {

    /** A face's eye-open probabilities, for the best-effort liveness (require-eyes-open) gate. */
    data class Liveness(val leftEyeOpen: Float, val rightEyeOpen: Float) {
        fun bothOpen(threshold: Float = 0.4f) = leftEyeOpen >= threshold && rightEyeOpen >= threshold
    }

    fun options(): FaceDetectorOptions = FaceDetectorOptions.Builder()
        .setPerformanceMode(FaceDetectorOptions.PERFORMANCE_MODE_FAST)
        .setLandmarkMode(FaceDetectorOptions.LANDMARK_MODE_ALL)
        .setClassificationMode(FaceDetectorOptions.CLASSIFICATION_MODE_ALL)
        .setMinFaceSize(0.25f)
        .build()

    private fun point(face: Face, landmark: Int): FaceEmbedding.Point? =
        face.getLandmark(landmark)?.position?.let { FaceEmbedding.Point(it.x, it.y) }

    /** Converts a detected face to geometry, or null if the eyes were not located (no scale). */
    fun geometry(face: Face): FaceEmbedding.Geometry? {
        val left = point(face, FaceLandmark.LEFT_EYE) ?: return null
        val right = point(face, FaceLandmark.RIGHT_EYE) ?: return null
        return FaceEmbedding.Geometry(
            leftEye = left,
            rightEye = right,
            noseBase = point(face, FaceLandmark.NOSE_BASE),
            mouthLeft = point(face, FaceLandmark.MOUTH_LEFT),
            mouthRight = point(face, FaceLandmark.MOUTH_RIGHT),
            mouthBottom = point(face, FaceLandmark.MOUTH_BOTTOM),
            leftCheek = point(face, FaceLandmark.LEFT_CHEEK),
            rightCheek = point(face, FaceLandmark.RIGHT_CHEEK),
            leftEar = point(face, FaceLandmark.LEFT_EAR),
            eulerY = face.headEulerAngleY,
            eulerZ = face.headEulerAngleZ,
        )
    }

    fun liveness(face: Face): Liveness =
        Liveness(face.leftEyeOpenProbability ?: 0f, face.rightEyeOpenProbability ?: 0f)

    /** Geometry → embedding, gated on [requireEyesOpen]. Returns null when the frame is unusable. */
    fun embedding(face: Face, requireEyesOpen: Boolean): FloatArray? {
        if (requireEyesOpen && !liveness(face).bothOpen()) return null
        val geom = geometry(face) ?: return null
        return FaceEmbedding.embed(geom)
    }
}
