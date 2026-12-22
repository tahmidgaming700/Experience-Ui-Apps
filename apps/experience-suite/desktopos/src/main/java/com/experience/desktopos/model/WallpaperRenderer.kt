package com.experience.desktopos.model

import kotlin.math.atan2
import kotlin.math.ceil
import kotlin.math.exp
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sqrt

/**
 * The Experience wallpaper, drawn in code (no bundled image; the same artwork as the Desktop Kit,
 * desktopkit/logic/WallpaperRenderer.kt): a calm diagonal gradient from the
 * Experience neutral to Indigo with soft teal / violet / coral light, and the Experience mark in
 * the centre. Pure Kotlin, deterministic (the same size always gives the same pixels): the result
 * is an ARGB_8888 pixel array for android.graphics.Bitmap.createBitmap.
 */
object WallpaperRenderer {
    /** Largest wallpaper rendered (either orientation): 4K UHD. */
    const val MAX_LONG = 3840
    const val MAX_SHORT = 2160

    data class Size(val width: Int, val height: Int)

    /**
     * The size to render for a display of [width] x [height] pixels: the display size, scaled down
     * (aspect ratio kept) to fit 3840x2160 in the display's orientation.
     */
    fun targetSize(width: Int, height: Int): Size {
        require(width > 0 && height > 0) { "display size $width x $height" }
        val landscape = width >= height
        val maxW = if (landscape) MAX_LONG else MAX_SHORT
        val maxH = if (landscape) MAX_SHORT else MAX_LONG
        val scale = min(1.0, min(maxW.toDouble() / width, maxH.toDouble() / height))
        if (scale >= 1.0) return Size(width, height)
        return Size(max(1, floor(width * scale).toInt()), max(1, floor(height * scale).toInt()))
    }

    private val STOPS = intArrayOf(0xFF0E0F1F.toInt(), 0xFF1A1C46.toInt(), Palette.INDIGO_30)

    /** Soft lights: centre x, y (fractions), radius (fraction of the long side), colour, strength. */
    private class Glow(val x: Double, val y: Double, val r: Double, val argb: Int, val k: Double)

    private val GLOWS = listOf(
        Glow(0.82, 0.16, 0.42, Palette.TEAL_80, 0.20),
        Glow(0.12, 0.88, 0.40, Palette.VIOLET_80, 0.18),
        Glow(0.94, 0.94, 0.30, Palette.CORAL_80, 0.10),
    )

    /** 4x4 ordered-dither offsets in (-0.5, 0.5): avoids gradient banding, deterministically. */
    private val BAYER = intArrayOf(0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5)

    /** Mark side as a fraction of the display's short side, and its centre. */
    const val MARK_BOX = 0.30
    const val MARK_X = 0.5
    const val MARK_Y = 0.5

    fun render(width: Int, height: Int): IntArray {
        require(width > 0 && height > 0) { "size $width x $height" }
        val out = IntArray(width * height)
        val rgb = DoubleArray(3)
        val long = max(width, height).toDouble()
        val glowCols = GLOWS.map { channels(it.argb) }
        // Background: gradient along the top-left -> bottom-right diagonal, then the glows.
        for (y in 0 until height) {
            val fy = if (height > 1) y.toDouble() / (height - 1) else 0.0
            for (x in 0 until width) {
                val fx = if (width > 1) x.toDouble() / (width - 1) else 0.0
                gradient(0.35 * fx + 0.65 * fy, rgb)
                for (i in GLOWS.indices) {
                    val g = GLOWS[i]
                    val dx = (x - g.x * width) / (g.r * long)
                    val dy = (y - g.y * height) / (g.r * long)
                    val w = g.k * exp(-(dx * dx + dy * dy) * 2.0)
                    if (w > 1e-4) {
                        val c = glowCols[i]
                        rgb[0] += (c[0] - rgb[0]) * w
                        rgb[1] += (c[1] - rgb[1]) * w
                        rgb[2] += (c[2] - rgb[2]) * w
                    }
                }
                out[y * width + x] = pack(rgb, BAYER[(y and 3) * 4 + (x and 3)] / 16.0 - 0.46875)
            }
        }
        drawMark(out, width, height)
        return out
    }

    private fun drawMark(out: IntArray, width: Int, height: Int) {
        val box = MARK_BOX * min(width, height)
        val cx = MARK_X * width
        val cy = MARK_Y * height
        val rgb = DoubleArray(3)
        for (blob in ExperienceMark.BLOBS) {
            val bx = cx + blob.dx * ExperienceMark.CELL * box
            val by = cy + blob.dy * ExperienceMark.CELL * box
            val r = ExperienceMark.RADIUS * box
            val reach = r * ExperienceMark.MAX_FACTOR + 1.0
            val col = channels(blob.argb)
            val x0 = max(0, floor(bx - reach).toInt())
            val x1 = min(width - 1, ceil(bx + reach).toInt())
            val y0 = max(0, floor(by - reach).toInt())
            val y1 = min(height - 1, ceil(by + reach).toInt())
            for (y in y0..y1) {
                for (x in x0..x1) {
                    val dx = x + 0.5 - bx
                    val dy = y + 0.5 - by
                    val d = sqrt(dx * dx + dy * dy)
                    val edge = r * ExperienceMark.radiusFactor(blob.shape, atan2(dy, dx) - ExperienceMark.ROTATION)
                    // Coverage of a one-pixel-wide edge: smooth anti-aliased outline.
                    val a = (edge - d + 0.5).coerceIn(0.0, 1.0)
                    if (a <= 0.0) continue
                    val i = y * width + x
                    val p = out[i]
                    rgb[0] = ((p shr 16) and 0xFF) + (col[0] - ((p shr 16) and 0xFF)) * a
                    rgb[1] = ((p shr 8) and 0xFF) + (col[1] - ((p shr 8) and 0xFF)) * a
                    rgb[2] = (p and 0xFF) + (col[2] - (p and 0xFF)) * a
                    out[i] = pack(rgb, 0.0)
                }
            }
        }
    }

    private fun gradient(t: Double, into: DoubleArray) {
        val f = t.coerceIn(0.0, 1.0) * (STOPS.size - 1)
        val i = min(f.toInt(), STOPS.size - 2)
        val u = f - i
        val a = STOPS[i]
        val b = STOPS[i + 1]
        for (c in 0..2) {
            val shift = 16 - 8 * c
            val ca = (a shr shift) and 0xFF
            val cb = (b shr shift) and 0xFF
            into[c] = ca + (cb - ca) * u
        }
    }

    private fun channels(argb: Int) = doubleArrayOf(
        ((argb shr 16) and 0xFF).toDouble(), ((argb shr 8) and 0xFF).toDouble(), (argb and 0xFF).toDouble(),
    )

    private fun pack(rgb: DoubleArray, dither: Double): Int {
        val r = (rgb[0] + dither).roundToInt().coerceIn(0, 255)
        val g = (rgb[1] + dither).roundToInt().coerceIn(0, 255)
        val b = (rgb[2] + dither).roundToInt().coerceIn(0, 255)
        return (0xFF shl 24) or (r shl 16) or (g shl 8) or b
    }
}
