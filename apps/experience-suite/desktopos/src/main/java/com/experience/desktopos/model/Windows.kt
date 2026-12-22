package com.experience.desktopos.model

import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/** Where the taskbar sits. */
enum class TaskbarPosition { BOTTOM, LEFT }

/** A rectangle in pixels (left/top inclusive, right/bottom exclusive), like android.graphics.Rect. */
data class Box(val left: Int, val top: Int, val right: Int, val bottom: Int) {
    val width: Int get() = right - left
    val height: Int get() = bottom - top
    val isEmpty: Boolean get() = width <= 0 || height <= 0
}

/** Freeform window placement for apps opened from the shell. */
object WindowGeometry {
    /** Thickness of the taskbar in dp (bottom: height; left: width). */
    const val TASKBAR_DP = 56

    /** Smallest window opened by the shell, in dp. */
    const val MIN_WIDTH_DP = 400
    const val MIN_HEIGHT_DP = 320

    /** Offset between successively opened windows, in dp. */
    const val CASCADE_DP = 32
    const val CASCADE_STEPS = 6

    /**
     * The desktop area windows may use: the display minus the system bars ([insets]: left, top,
     * right, bottom in px) and the taskbar.
     */
    fun workArea(displayWidth: Int, displayHeight: Int, insets: Box, density: Float, position: TaskbarPosition): Box {
        val bar = (TASKBAR_DP * density).roundToInt()
        var l = insets.left
        val t = insets.top
        val r = displayWidth - insets.right
        var b = displayHeight - insets.bottom
        when (position) {
            TaskbarPosition.BOTTOM -> b -= bar
            TaskbarPosition.LEFT -> l += bar
        }
        return Box(l, t, max(l + 1, r), max(t + 1, b))
    }

    /**
     * Launch bounds: the whole [work] area when [maximized]; otherwise a window of about 62% x 72%
     * of it (at least the minimum size, at most the work area), centred and shifted down-right by
     * [cascadeIndex] steps so new windows do not cover each other exactly.
     */
    fun launchBounds(work: Box, maximized: Boolean, cascadeIndex: Int, density: Float): Box {
        if (maximized) return work
        val minW = (MIN_WIDTH_DP * density).roundToInt()
        val minH = (MIN_HEIGHT_DP * density).roundToInt()
        val w = min(work.width, max(minW, (work.width * 0.62f).roundToInt()))
        val h = min(work.height, max(minH, (work.height * 0.72f).roundToInt()))
        val step = (CASCADE_DP * density).roundToInt()
        val n = Math.floorMod(cascadeIndex, CASCADE_STEPS) - CASCADE_STEPS / 2
        val left = (work.left + (work.width - w) / 2 + n * step).coerceIn(work.left, work.right - w)
        val top = (work.top + (work.height - h) / 2 + n * step).coerceIn(work.top, work.bottom - h)
        return Box(left, top, left + w, top + h)
    }
}
