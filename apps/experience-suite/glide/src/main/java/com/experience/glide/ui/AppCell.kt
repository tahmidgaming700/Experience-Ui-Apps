package com.experience.glide.ui

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.text.TextPaint
import android.text.TextUtils
import android.view.MotionEvent
import android.view.View
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.Button
import com.experience.glide.R

/** An app icon, with its name below it unless [showLabel] is false. */
class AppCell(context: Context, private val iconSize: Int, private val showLabel: Boolean) : View(context) {
    private val placeholder = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = context.getColor(R.color.ink_raised) }
    private val text = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        color = context.getColor(R.color.sand)
        textSize = context.sp(12.5f)
        textAlign = Paint.Align.CENTER
    }
    private var label = ""
    private var shownLabel = ""

    var icon: Bitmap? = null
        set(value) {
            if (field !== value) {
                field = value
                invalidate()
            }
        }

    init {
        isClickable = true
        isLongClickable = true
        isFocusable = true
    }

    fun setLabel(value: String) {
        label = value
        contentDescription = value
        fitLabel()
        invalidate()
    }

    private fun fitLabel() {
        shownLabel = if (width > 0) TextUtils.ellipsize(label, text, width - context.dp(8f), TextUtils.TruncateAt.END).toString() else label
    }

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) = fitLabel()

    override fun onDraw(canvas: Canvas) {
        val left = (width - iconSize) / 2f
        val top = if (showLabel) context.dp(8f) else (height - iconSize) / 2f
        val bitmap = icon
        if (bitmap != null) canvas.drawBitmap(bitmap, left, top, null)
        else canvas.drawCircle(width / 2f, top + iconSize / 2f, iconSize * 0.42f, placeholder)
        if (showLabel) canvas.drawText(shownLabel, width / 2f, top + iconSize + context.dp(18f), text)
    }

    override fun onTouchEvent(event: MotionEvent): Boolean {
        pressFeedback(event)
        return super.onTouchEvent(event)
    }

    override fun onInitializeAccessibilityNodeInfo(info: AccessibilityNodeInfo) {
        super.onInitializeAccessibilityNodeInfo(info)
        info.className = Button::class.java.name
    }

    // Icon and name never overlap, so fading needs no off-screen buffer.
    override fun hasOverlappingRendering() = false
}

/** Shrinks a pressed view a little. Scale is applied by the render thread without redrawing. */
fun View.pressFeedback(event: MotionEvent) {
    when (event.actionMasked) {
        MotionEvent.ACTION_DOWN -> animate().scaleX(0.9f).scaleY(0.9f).setDuration(70)
        MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> animate().scaleX(1f).scaleY(1f).setDuration(140)
    }
}

fun Context.dp(value: Float) = value * resources.displayMetrics.density
fun Context.dpi(value: Float) = Math.round(dp(value))
fun Context.sp(value: Float) = android.util.TypedValue.applyDimension(android.util.TypedValue.COMPLEX_UNIT_SP, value, resources.displayMetrics)
