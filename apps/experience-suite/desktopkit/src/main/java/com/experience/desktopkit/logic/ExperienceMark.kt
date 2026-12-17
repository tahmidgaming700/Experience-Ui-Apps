package com.experience.desktopkit.logic

import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.pow
import kotlin.math.sin

/**
 * Geometry of the Experience mark: four tonal shapes (circle, squircle, scalloped cookie, soft
 * flower) in a 2x2 cluster. Same shapes, colours and proportions as the repository's renderers
 * (scripts/twrp/skin.py draw_mark, scripts/rom/generate-assets.py MARK / shape_points), so the app
 * draws the mark in code and ships no image.
 *
 * Pure Kotlin: used by the Compose header (paths) and by [WallpaperRenderer] (per-pixel coverage).
 */
object ExperienceMark {
    enum class Shape { CIRCLE, SQUIRCLE, COOKIE, FLOWER }

    /** One shape of the cluster: its quadrant ([dx], [dy] = +-1) and ARGB colour (M3 tone 80). */
    data class Blob(val shape: Shape, val dx: Int, val dy: Int, val argb: Int)

    val BLOBS: List<Blob> = listOf(
        Blob(Shape.CIRCLE, -1, -1, Palette.INDIGO_80),
        Blob(Shape.SQUIRCLE, 1, -1, Palette.VIOLET_80),
        Blob(Shape.COOKIE, -1, 1, Palette.TEAL_80),
        Blob(Shape.FLOWER, 1, 1, Palette.CORAL_80),
    )

    /** Half-spacing of the 2x2 grid and the shape radius, as fractions of the mark's box. */
    const val CELL = 0.26
    const val RADIUS = 0.22

    /** Every shape is turned by this angle (radians), as in skin.py. */
    const val ROTATION = 0.2

    /**
     * Polar radius factor of [shape] at shape angle [t] (radians, before [ROTATION]); 1.0 is the
     * nominal radius. A point is inside when its distance from the centre is below r * factor.
     */
    fun radiusFactor(shape: Shape, t: Double): Double = when (shape) {
        Shape.CIRCLE -> 1.0
        Shape.COOKIE -> 1 + 0.08 * cos(9 * t) // 9-scallop cookie
        Shape.FLOWER -> 0.84 + 0.16 * cos(8 * t) // 8-petal soft flower
        Shape.SQUIRCLE -> { // superellipse |x|^4 + |y|^4 = 1
            val c = cos(t)
            val s = sin(t)
            1.0 / (abs(c).pow(4) + abs(s).pow(4)).pow(0.25)
        }
    }

    /** Largest [radiusFactor] of any shape (the squircle's corner): bounds for rasterising. */
    val MAX_FACTOR: Double = 2.0.pow(0.25)

    /**
     * Outline of [blob] for a mark of side [box] centred at ([cx], [cy]): [n] points as
     * x0, y0, x1, y1, ... in the same units.
     */
    fun outline(blob: Blob, cx: Double, cy: Double, box: Double, n: Int = 144): FloatArray {
        val bx = cx + blob.dx * CELL * box
        val by = cy + blob.dy * CELL * box
        val r = RADIUS * box
        val out = FloatArray(n * 2)
        for (i in 0 until n) {
            val t = 2 * Math.PI * i / n
            val rr = r * radiusFactor(blob.shape, t)
            val a = t + ROTATION
            out[2 * i] = (bx + rr * cos(a)).toFloat()
            out[2 * i + 1] = (by + rr * sin(a)).toFloat()
        }
        return out
    }
}
