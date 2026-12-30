package com.experience.glide.motion

import kotlin.math.abs
import kotlin.math.exp

/**
 * A critically damped spring, solved exactly for each step. The path does not depend on the frame
 * rate, so a dropped frame makes the motion skip ahead instead of slowing down.
 */
class Spring(private val omega: Float = 22f, private val restDistance: Float = 0.5f) {
    var value = 0f
        private set
    var velocity = 0f
        private set
    var target = 0f
        private set

    val atRest get() = value == target && velocity == 0f

    fun snapTo(position: Float) {
        value = position
        target = position
        velocity = 0f
    }

    fun start(from: Float, to: Float, initialVelocity: Float) {
        value = from
        target = to
        velocity = initialVelocity
    }

    /** Advances by [dt] seconds; returns true while still moving. */
    fun step(dt: Float): Boolean {
        val offset = value - target
        val slope = velocity + omega * offset
        val decay = exp(-omega * dt)
        value = target + (offset + slope * dt) * decay
        velocity = (velocity - omega * slope * dt) * decay
        if (abs(value - target) < restDistance && abs(velocity) < restDistance * omega) snapTo(target)
        return !atRest
    }
}
