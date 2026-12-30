package com.experience.glide.motion

/** Counts drawn frames. A frame is late when it took longer than the time it was given. */
class FrameStats {
    var frames = 0
        private set
    var late = 0
        private set
    var slowestMs = 0
        private set

    fun reset() {
        frames = 0
        late = 0
        slowestMs = 0
    }

    fun add(durationNanos: Long, deadlineNanos: Long) {
        frames++
        if (durationNanos > deadlineNanos) late++
        slowestMs = maxOf(slowestMs, (durationNanos / 1_000_000).toInt())
    }
}
