package com.experience.faceunlock.logic

/**
 * The unlock decision: compare probe frames from the front camera against the enrolled template.
 *
 * Pure logic (no Android): it takes a [TemplateStore] and a threshold, so the whole accept/reject
 * behaviour is unit-tested with synthetic vectors and an [InMemoryTemplateStore]. On NO match it
 * returns [Decision.NoMatch] and the caller leaves the normal lock screen (PIN/pattern) untouched —
 * face unlock never weakens that fallback.
 */
class FaceMatcher(
    private val store: TemplateStore,
    private val threshold: Float = FaceTemplate.DEFAULT_THRESHOLD,
) {
    sealed interface Decision {
        /** No face enrolled: caller must do nothing and leave the PIN/pattern lock as-is. */
        data object NotEnrolled : Decision

        /** A confident match: caller may ask the system to dismiss the keyguard. */
        data class Match(val score: Float) : Decision

        /** Seen a face but below threshold, or no usable face: keep the lock screen. */
        data class NoMatch(val bestScore: Float) : Decision
    }

    /**
     * Feeds a batch of probe vectors (usually a handful of frames from one short scan) and returns
     * the best decision. A match on ANY frame counts, since the frames are the same face moments
     * apart; the best score is reported either way.
     */
    fun evaluate(probes: List<FloatArray>): Decision {
        val enrolled = store.load() ?: return Decision.NotEnrolled
        var best = -1f
        for (p in probes) {
            if (p.size != enrolled.vector.size) continue
            val s = FaceTemplate.score(enrolled, p)
            if (s > best) best = s
        }
        return if (best >= threshold) Decision.Match(best) else Decision.NoMatch(best)
    }

    /** Convenience for a single probe frame. */
    fun evaluate(probe: FloatArray): Decision = evaluate(listOf(probe))
}
