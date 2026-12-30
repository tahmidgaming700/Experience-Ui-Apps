package com.experience.glide.motion

import kotlin.math.abs
import kotlin.math.exp

/** Scroll position of a list: drag with resistance past the ends, fling with friction, spring back. */
class ScrollPhysics(private val friction: Float = 2.4f, private val stopSpeed: Float = 24f) {
    var offset = 0f
        private set
    var velocity = 0f
        private set
    var max = 0f
        private set
    private val edge = Spring(omega = 18f)
    private var bouncing = false

    val moving get() = bouncing || velocity != 0f
    val atTop get() = offset <= 0.5f

    fun setRange(newMax: Float) {
        max = newMax.coerceAtLeast(0f)
        if (!moving) offset = offset.coerceIn(0f, max)
    }

    fun jumpTo(position: Float) {
        stop()
        offset = position.coerceIn(0f, max)
    }

    fun stop() {
        velocity = 0f
        bouncing = false
    }

    fun dragBy(delta: Float) {
        stop()
        val outside = (offset < 0f && delta < 0f) || (offset > max && delta > 0f) || max == 0f
        offset += if (outside) delta * 0.35f else delta
    }

    fun release(speed: Float) {
        bouncing = false
        velocity = speed
        if (offset < 0f || offset > max) bounce()
    }

    /** Advances by [dt] seconds; returns true while still moving. */
    fun step(dt: Float): Boolean {
        if (bouncing) {
            bouncing = edge.step(dt)
            offset = edge.value
            velocity = if (bouncing) edge.velocity else 0f
        } else if (velocity != 0f) {
            val decay = exp(-friction * dt)
            offset += velocity * (1f - decay) / friction
            velocity *= decay
            if (offset < 0f || offset > max) bounce() else if (abs(velocity) < stopSpeed) velocity = 0f
        }
        return moving
    }

    private fun bounce() {
        edge.start(offset, offset.coerceIn(0f, max), velocity)
        bouncing = true
    }
}
