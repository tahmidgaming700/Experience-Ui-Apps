package com.experience.glide.ui

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Typeface
import android.text.TextPaint
import android.text.TextUtils
import android.text.format.DateFormat
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import com.experience.glide.R
import com.experience.glide.model.AppEntry
import com.experience.glide.model.Dial
import java.util.Date
import java.util.Locale

/** The home panel: the time, two facts about the phone, and the dial of favourites at the thumb. */
class HomeView(context: Context, private val iconSize: Int) : ViewGroup(context) {
    var onOpen: (String) -> Unit = {}
    var onMenu: (String) -> Unit = {}
    var onAllApps: () -> Unit = {}
    var onSearch: () -> Unit = {}
    var onControls: () -> Unit = {}

    var leftHand = false
        set(value) {
            field = value
            requestLayout()
            invalidate()
        }

    private val cells = LinkedHashMap<String, AppCell>()
    private val actions = listOf(
        GlyphButton(context, GlyphButton.Glyph.APPS, R.string.all_apps) { onAllApps() },
        GlyphButton(context, GlyphButton.Glyph.SEARCH, R.string.search) { onSearch() },
        GlyphButton(context, GlyphButton.Glyph.CONTROLS, R.string.controls) { onControls() },
    )

    private var time = ""
    private var date = ""
    private var facts = ""

    private val timePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = context.getColor(R.color.sand)
        textSize = context.dp(84f)
        typeface = Typeface.create("sans-serif-thin", Typeface.NORMAL)
        letterSpacing = -0.03f
    }
    private val datePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = context.getColor(R.color.copper)
        textSize = context.sp(18f)
        typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
    }
    private val factPaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        color = context.getColor(R.color.sand_dim)
        textSize = context.sp(14f)
    }
    private val track = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = context.getColor(R.color.ink_line)
        style = Paint.Style.STROKE
        strokeWidth = context.dp(1.5f)
    }

    init {
        setWillNotDraw(false)
        actions.forEach(::addView)
        updateClock()
    }

    fun updateClock() {
        val now = Date()
        time = DateFormat.getTimeFormat(context).format(now).substringBefore(' ').substringBefore('\u202f')
        date = DateFormat.format(DateFormat.getBestDateTimePattern(Locale.getDefault(), "EEEEdMMMM"), now).toString()
        contentDescription = "${DateFormat.getTimeFormat(context).format(now)}, $date"
        invalidate()
    }

    fun setFacts(value: String) {
        if (value != facts) {
            facts = value
            invalidate()
        }
    }

    fun setFavourites(apps: List<AppEntry>, icon: (String) -> android.graphics.Bitmap?) {
        cells.values.forEach(::removeView)
        cells.clear()
        for (app in apps) {
            val cell = AppCell(context, iconSize, showLabel = false)
            cell.setLabel(app.label)
            cell.icon = icon(app.id)
            cell.setOnClickListener { onOpen(app.id) }
            cell.setOnLongClickListener { onMenu(app.id); true }
            cells[app.id] = cell
            addView(cell)
        }
    }

    fun setIcon(id: String, bitmap: android.graphics.Bitmap) {
        cells[id]?.icon = bitmap
    }

    override fun onMeasure(widthSpec: Int, heightSpec: Int) {
        val size = MeasureSpec.makeMeasureSpec(touchSize, MeasureSpec.EXACTLY)
        for (i in 0 until childCount) getChildAt(i).measure(size, size)
        setMeasuredDimension(MeasureSpec.getSize(widthSpec), MeasureSpec.getSize(heightSpec))
    }

    private val touchSize = iconSize + context.dpi(6f)
    private val cornerX get() = if (leftHand) context.dp(38f) else width - context.dp(38f)
    private val cornerY get() = height - paddingBottom - context.dp(44f)
    private val outer get() = minOf(width - context.dp(76f), context.dp(320f), (height - paddingTop - paddingBottom) * 0.52f)
    private val inner get() = outer * 0.52f

    override fun onLayout(changed: Boolean, l: Int, t: Int, r: Int, b: Int) {
        place(cells.values.toList(), outer)
        place(actions, inner)
    }

    private fun place(views: List<View>, radius: Float) {
        Dial.place(views.size, radius, cornerX, cornerY, leftHand).forEachIndexed { i, point ->
            val left = (point.x - touchSize / 2f).toInt()
            val top = (point.y - touchSize / 2f).toInt()
            views[i].layout(left, top, left + touchSize, top + touchSize)
        }
    }

    override fun onDraw(canvas: Canvas) {
        val left = context.dp(28f)
        var y = paddingTop + context.dp(104f)
        canvas.drawText(time, left - context.dp(4f), y, timePaint)
        y += context.dp(36f)
        canvas.drawText(date, left, y, datePaint)
        y += context.dp(28f)
        canvas.drawText(TextUtils.ellipsize(facts, factPaint, width - 2 * left, TextUtils.TruncateAt.END).toString(), left, y, factPaint)

        val start = if (leftHand) 270f else 180f
        for (radius in floatArrayOf(inner, outer)) {
            canvas.drawArc(cornerX - radius, cornerY - radius, cornerX + radius, cornerY + radius, start, 90f, false, track)
        }
    }

    // Empty space still has to take the touch, so that a swipe can start there.
    override fun onTouchEvent(event: MotionEvent) = true
}
