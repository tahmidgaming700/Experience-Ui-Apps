package com.experience.glide.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.view.MotionEvent
import android.view.View
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.Button
import com.experience.glide.R
import kotlin.math.cos
import kotlin.math.sin

/** A round button of the inner dial, with a glyph drawn from lines and dots. */
@SuppressLint("ViewConstructor")
class GlyphButton(context: Context, private val glyph: Glyph, label: Int, action: () -> Unit) : View(context) {
    enum class Glyph { APPS, SEARCH, CONTROLS }

    private val disc = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = context.getColor(R.color.ink_raised) }
    private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = context.getColor(R.color.mint)
        style = Paint.Style.STROKE
        strokeWidth = context.dp(2.2f)
        strokeCap = Paint.Cap.ROUND
    }
    private val dot = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = context.getColor(R.color.mint) }

    init {
        contentDescription = context.getString(label)
        isFocusable = true
        setOnClickListener { action() }
    }

    override fun onDraw(canvas: Canvas) {
        val x = width / 2f
        val y = height / 2f
        val u = context.dp(1f)
        canvas.drawCircle(x, y, minOf(width, height) * 0.44f, disc)
        when (glyph) {
            // A ring of dots, like the dial itself.
            Glyph.APPS -> repeat(6) { i ->
                val a = Math.toRadians(i * 60.0 - 90)
                canvas.drawCircle(x + 8.5f * u * cos(a).toFloat(), y + 8.5f * u * sin(a).toFloat(), 2.4f * u, dot)
            }
            Glyph.SEARCH -> {
                canvas.drawCircle(x - 2 * u, y - 2 * u, 6.5f * u, line)
                canvas.drawLine(x + 3.5f * u, y + 3.5f * u, x + 8.5f * u, y + 8.5f * u, line)
            }
            Glyph.CONTROLS -> {
                canvas.drawLine(x - 9 * u, y - 5 * u, x + 9 * u, y - 5 * u, line)
                canvas.drawLine(x - 9 * u, y + 5 * u, x + 9 * u, y + 5 * u, line)
                canvas.drawCircle(x + 4 * u, y - 5 * u, 3.6f * u, dot)
                canvas.drawCircle(x - 4 * u, y + 5 * u, 3.6f * u, dot)
            }
        }
    }

    override fun onTouchEvent(event: MotionEvent): Boolean {
        pressFeedback(event)
        return super.onTouchEvent(event)
    }

    override fun onInitializeAccessibilityNodeInfo(info: AccessibilityNodeInfo) {
        super.onInitializeAccessibilityNodeInfo(info)
        info.className = Button::class.java.name
    }
}
