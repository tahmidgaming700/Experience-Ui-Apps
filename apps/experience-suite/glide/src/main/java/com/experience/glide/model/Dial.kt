package com.experience.glide.model

import kotlin.math.cos
import kotlin.math.sin

/** Centre of one item on the dial, in pixels. */
data class DialPoint(val x: Float, val y: Float)

/** Places items on a quarter circle around a bottom corner, within reach of the thumb. */
object Dial {
    const val CAPACITY = 7

    /** [insetDegrees] keeps the first and last item off the screen edges. */
    fun place(count: Int, radius: Float, cornerX: Float, cornerY: Float, leftHand: Boolean, insetDegrees: Float = 3f): List<DialPoint> {
        if (count <= 0) return emptyList()
        val span = 90f - 2 * insetDegrees
        return List(count) { i ->
            val degrees = if (count == 1) 45f else insetDegrees + span * i / (count - 1)
            val a = Math.toRadians(degrees.toDouble())
            val dx = radius * cos(a).toFloat()
            DialPoint(if (leftHand) cornerX + dx else cornerX - dx, cornerY - radius * sin(a).toFloat())
        }
    }
}
