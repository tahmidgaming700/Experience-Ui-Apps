package com.experience.faceunlock.logic

import kotlin.math.sqrt

/**
 * A compact face "template": an L2-normalised feature vector derived on-device from ML Kit face
 * geometry (landmark offsets, inter-feature distances, head pose), averaged over a few enrolment
 * frames. It is NOT a photo and NOT a cryptographic identity — it is a convenience-grade descriptor
 * used only to decide "does the face in front of the camera look like the enrolled one?".
 *
 * This object is pure Kotlin (no Android, no org.json): it is unit-tested directly on the JVM with
 * synthetic vectors. Matching uses cosine similarity against a confidence threshold.
 */
object FaceTemplate {

    /** The current on-disk format tag. Bump if [EMBED_DIM] or the field layout changes. */
    const val VERSION = 1

    /** Dimensionality of the feature vector produced by [FaceEmbedding]. Templates must match. */
    const val EMBED_DIM = 22

    /**
     * Default cosine-similarity threshold for a match. Convenience-grade: high enough to reject a
     * different person in normal conditions, deliberately not a security-grade biometric margin.
     * A photo of the enrolled person may still pass — hence the PIN/pattern stays required.
     */
    const val DEFAULT_THRESHOLD = 0.92f

    /** A stored template: the enrolled vector and how many frames were averaged into it. */
    data class Template(val vector: FloatArray, val frames: Int) {
        init {
            require(vector.isNotEmpty()) { "empty template vector" }
        }

        override fun equals(other: Any?): Boolean =
            other is Template && frames == other.frames && vector.contentEquals(other.vector)

        override fun hashCode(): Int = 31 * frames + vector.contentHashCode()
    }

    /** Returns an L2-normalised copy of [v]. A zero vector is returned unchanged (norm 0). */
    fun normalize(v: FloatArray): FloatArray {
        var sum = 0.0
        for (x in v) sum += x.toDouble() * x
        val norm = sqrt(sum)
        if (norm == 0.0) return v.copyOf()
        return FloatArray(v.size) { (v[it] / norm).toFloat() }
    }

    /**
     * Cosine similarity of two equal-length vectors, in [-1, 1]. Assumes inputs are already
     * L2-normalised (as [normalize] / [average] produce); throws on a length mismatch.
     */
    fun cosine(a: FloatArray, b: FloatArray): Float {
        require(a.size == b.size) { "vector length mismatch: ${a.size} vs ${b.size}" }
        var dot = 0.0
        for (i in a.indices) dot += a[i].toDouble() * b[i]
        return dot.toFloat().coerceIn(-1f, 1f)
    }

    /**
     * Builds the enrolled template from several per-frame vectors: the element-wise mean, then
     * L2-normalised. Averaging several frames smooths expression/lighting jitter.
     */
    fun average(frames: List<FloatArray>): Template {
        require(frames.isNotEmpty()) { "no frames to average" }
        val dim = frames[0].size
        require(frames.all { it.size == dim }) { "frames have differing lengths" }
        val mean = FloatArray(dim)
        for (f in frames) for (i in 0 until dim) mean[i] += f[i]
        for (i in 0 until dim) mean[i] /= frames.size
        return Template(normalize(mean), frames.size)
    }

    /** True when [probe] matches [enrolled] at or above [threshold] cosine similarity. */
    fun matches(enrolled: Template, probe: FloatArray, threshold: Float = DEFAULT_THRESHOLD): Boolean =
        score(enrolled, probe) >= threshold

    /** The raw match score (cosine similarity) of a probe against an enrolled template. */
    fun score(enrolled: Template, probe: FloatArray): Float =
        cosine(enrolled.vector, normalize(probe))

    // --- Serialisation (plain text, java-only: keeps this object JVM-unit-testable) -------------

    /** Serialises a template to a single line: "v<VERSION>:<frames>:f0,f1,...". */
    fun serialize(t: Template): String =
        "v$VERSION:${t.frames}:" + t.vector.joinToString(",") { it.toString() }

    /** Parses [serialize] output. Returns null on any malformed/old/empty input. */
    fun deserialize(s: String?): Template? {
        if (s.isNullOrBlank()) return null
        val parts = s.split(":", limit = 3)
        if (parts.size != 3) return null
        if (parts[0] != "v$VERSION") return null
        val frames = parts[1].toIntOrNull() ?: return null
        val vec = parts[2].split(",").mapNotNull { it.toFloatOrNull() }
        if (vec.isEmpty() || vec.size != parts[2].split(",").size) return null
        return runCatching { Template(vec.toFloatArray(), frames) }.getOrNull()
    }
}
