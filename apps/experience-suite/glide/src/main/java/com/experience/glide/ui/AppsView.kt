package com.experience.glide.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Rect
import android.graphics.drawable.GradientDrawable
import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.view.Choreographer
import android.view.MotionEvent
import android.view.VelocityTracker
import android.view.View
import android.view.ViewConfiguration
import android.view.ViewGroup
import android.view.accessibility.AccessibilityNodeInfo
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.EditText
import android.widget.TextView
import com.experience.glide.R
import com.experience.glide.model.AppEntry
import com.experience.glide.model.AppList
import com.experience.glide.motion.ScrollPhysics
import kotlin.math.abs

/** Every app in a scrolling grid, with search on top. */
class AppsView(context: Context, private val iconSize: Int) : ViewGroup(context) {
    var onOpen: (String) -> Unit = {}
    var onMenu: (String) -> Unit = {}

    private val list = AppsList(context, iconSize, { onOpen(it) }, { onMenu(it) })
    private val search = EditText(context).apply {
        hint = context.getString(R.string.search_hint)
        setHintTextColor(context.getColor(R.color.sand_dim))
        setTextColor(context.getColor(R.color.sand))
        textSize = 17f
        isSingleLine = true
        inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
        imeOptions = EditorInfo.IME_ACTION_GO or EditorInfo.IME_FLAG_NO_EXTRACT_UI
        background = GradientDrawable().apply {
            setColor(context.getColor(R.color.ink_raised))
            cornerRadius = context.dp(26f)
        }
        setPadding(context.dpi(22f), 0, context.dpi(22f), 0)
    }
    private val empty = TextView(context).apply {
        text = context.getString(R.string.no_match)
        setTextColor(context.getColor(R.color.sand_dim))
        textSize = 16f
        visibility = GONE
    }
    private var apps: List<AppEntry> = emptyList()
    private var icons: (String) -> Bitmap? = { null }

    val atTop get() = list.atTop
    val moving get() = list.moving

    init {
        setBackgroundColor(context.getColor(R.color.ink))
        addView(list)
        addView(search)
        addView(empty)
        search.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = Unit
            override fun afterTextChanged(s: Editable) = show()
        })
        search.setOnEditorActionListener { _, _, _ ->
            AppList.search(apps, search.text.toString()).firstOrNull()?.let { onOpen(it.id) }
            true
        }
    }

    fun setApps(value: List<AppEntry>, icon: (String) -> Bitmap?) {
        apps = value
        icons = icon
        show()
    }

    fun setIcon(id: String, bitmap: Bitmap) = list.setIcon(id, bitmap)

    private fun show() {
        val shown = AppList.search(apps, search.text.toString())
        list.setApps(shown, icons)
        empty.visibility = if (shown.isEmpty() && apps.isNotEmpty()) VISIBLE else GONE
    }

    fun openSearch() {
        search.requestFocus()
        context.getSystemService(InputMethodManager::class.java).showSoftInput(search, 0)
    }

    /** Back to the whole list, scrolled to the top, keyboard closed. */
    fun reset() {
        hideKeyboard()
        if (search.text.isNotEmpty()) search.setText("")
        list.jumpToTop()
    }

    fun hideKeyboard() {
        search.clearFocus()
        context.getSystemService(InputMethodManager::class.java).hideSoftInputFromWindow(windowToken, 0)
    }

    override fun onMeasure(widthSpec: Int, heightSpec: Int) {
        val w = MeasureSpec.getSize(widthSpec)
        val h = MeasureSpec.getSize(heightSpec)
        search.measure(exactly(w - context.dpi(40f)), exactly(context.dpi(52f)))
        empty.measure(MeasureSpec.makeMeasureSpec(w, MeasureSpec.AT_MOST), MeasureSpec.makeMeasureSpec(h, MeasureSpec.AT_MOST))
        list.bottomInset = paddingBottom + context.dpi(24f)
        list.measure(exactly(w), exactly(h - listTop()))
        setMeasuredDimension(w, h)
    }

    private fun listTop() = paddingTop + context.dpi(12f + 52f + 8f)

    override fun onLayout(changed: Boolean, l: Int, t: Int, r: Int, b: Int) {
        val top = paddingTop + context.dpi(12f)
        search.layout(context.dpi(20f), top, context.dpi(20f) + search.measuredWidth, top + search.measuredHeight)
        list.layout(0, listTop(), width, height)
        val x = (width - empty.measuredWidth) / 2
        val y = listTop() + context.dpi(48f)
        empty.layout(x, y, x + empty.measuredWidth, y + empty.measuredHeight)
    }

    override fun onTouchEvent(event: MotionEvent) = true
}

private fun exactly(size: Int) = View.MeasureSpec.makeMeasureSpec(size.coerceAtLeast(0), View.MeasureSpec.EXACTLY)

/** Clips and scrolls the grid. Scrolling only moves [grid]; nothing is drawn again. */
@SuppressLint("ViewConstructor")
private class AppsList(context: Context, iconSize: Int, onOpen: (String) -> Unit, onMenu: (String) -> Unit) : ViewGroup(context) {
    private val grid = Grid(context, iconSize, onOpen, onMenu)
    private val physics = ScrollPhysics()
    private val slop = ViewConfiguration.get(context).scaledTouchSlop
    private val maxFling = ViewConfiguration.get(context).scaledMaximumFlingVelocity.toFloat()
    private var tracker: VelocityTracker? = null
    private var downX = 0f
    private var downY = 0f
    private var lastY = 0f
    private var lastFrame = 0L
    private var ticking = false
    var bottomInset = 0

    val atTop get() = physics.atTop
    val moving get() = physics.moving

    private val frame = Choreographer.FrameCallback { now -> tick(now) }

    init {
        clipChildren = true
        addView(grid)
    }

    fun setApps(apps: List<AppEntry>, icon: (String) -> Bitmap?) {
        grid.setApps(apps, icon)
        physics.jumpTo(0f)
        apply()
        requestLayout()
    }

    fun setIcon(id: String, bitmap: Bitmap) = grid.setIcon(id, bitmap)

    fun jumpToTop() {
        physics.jumpTo(0f)
        apply()
    }

    private fun apply() {
        grid.translationY = -physics.offset
    }

    override fun onMeasure(widthSpec: Int, heightSpec: Int) {
        grid.measure(widthSpec, MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED))
        setMeasuredDimension(MeasureSpec.getSize(widthSpec), MeasureSpec.getSize(heightSpec))
    }

    override fun onLayout(changed: Boolean, l: Int, t: Int, r: Int, b: Int) {
        grid.layout(0, 0, width, grid.measuredHeight)
        physics.setRange((grid.measuredHeight + bottomInset - height).toFloat())
        apply()
    }

    override fun onInterceptTouchEvent(event: MotionEvent): Boolean {
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                begin(event)
                if (physics.moving) {
                    // A finger on a moving list stops it, and must not open the app below it.
                    physics.stop()
                    return true
                }
            }
            MotionEvent.ACTION_MOVE -> {
                tracker?.addMovement(event)
                if (abs(event.y - downY) > slop && abs(event.y - downY) > abs(event.x - downX)) {
                    // Scroll by what this event brought too; on a stuttering phone it can be the whole swipe.
                    physics.dragBy(downY + (if (event.y > downY) slop else -slop) - event.y)
                    apply()
                    lastY = event.y
                    return true
                }
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> end()
        }
        return false
    }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(event: MotionEvent): Boolean {
        tracker?.addMovement(event)
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> if (tracker == null) begin(event)
            MotionEvent.ACTION_MOVE -> {
                physics.dragBy(lastY - event.y)
                lastY = event.y
                apply()
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                tracker?.computeCurrentVelocity(1000, maxFling)
                physics.release(if (event.actionMasked == MotionEvent.ACTION_UP) -(tracker?.yVelocity ?: 0f) else 0f)
                end()
                run()
            }
        }
        return true
    }

    private fun begin(event: MotionEvent) {
        end()
        tracker = VelocityTracker.obtain().apply { addMovement(event) }
        downX = event.x
        downY = event.y
        lastY = event.y
    }

    private fun end() {
        tracker?.recycle()
        tracker = null
    }

    private fun run() {
        if (ticking) return
        ticking = true
        lastFrame = 0L
        Choreographer.getInstance().postFrameCallback(frame)
    }

    private fun tick(now: Long) {
        val dt = if (lastFrame == 0L) 1f / 60 else ((now - lastFrame) / 1e9f).coerceIn(0f, 0.1f)
        lastFrame = now
        val more = physics.step(dt)
        apply()
        if (more && isAttachedToWindow) Choreographer.getInstance().postFrameCallback(frame) else ticking = false
    }

    // Keyboard focus and TalkBack ask for a cell to be brought into view.
    override fun requestChildRectangleOnScreen(child: View, rectangle: Rect, immediate: Boolean): Boolean {
        val target = when {
            rectangle.top < physics.offset -> rectangle.top.toFloat()
            rectangle.bottom + bottomInset > physics.offset + height -> (rectangle.bottom + bottomInset - height).toFloat()
            else -> return false
        }
        physics.jumpTo(target)
        apply()
        return true
    }

    override fun onInitializeAccessibilityNodeInfo(info: AccessibilityNodeInfo) {
        super.onInitializeAccessibilityNodeInfo(info)
        info.isScrollable = physics.max > 0f
        if (physics.offset < physics.max) info.addAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_SCROLL_FORWARD)
        if (physics.offset > 0f) info.addAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_SCROLL_BACKWARD)
    }

    override fun performAccessibilityAction(action: Int, arguments: android.os.Bundle?): Boolean {
        val page = height * 0.8f
        when (action) {
            AccessibilityNodeInfo.ACTION_SCROLL_FORWARD -> physics.jumpTo(physics.offset + page)
            AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD -> physics.jumpTo(physics.offset - page)
            else -> return super.performAccessibilityAction(action, arguments)
        }
        apply()
        return true
    }
}

@SuppressLint("ViewConstructor")
private class Grid(context: Context, private val iconSize: Int, private val onOpen: (String) -> Unit, private val onMenu: (String) -> Unit) : ViewGroup(context) {
    private val cells = HashMap<String, AppCell>()
    private var order: List<AppCell> = emptyList()
    private val rowHeight = iconSize + context.dpi(44f)
    private val side = context.dpi(10f)
    private var columns = 4

    /** Keeps the cells of apps that stay, so that typing in search does not rebuild the grid. */
    fun setApps(apps: List<AppEntry>, icon: (String) -> Bitmap?) {
        val shown = apps.mapTo(HashSet()) { it.id }
        for ((id, cell) in cells) cell.visibility = if (id in shown) VISIBLE else GONE
        order = apps.map { app ->
            cells.getOrPut(app.id) {
                AppCell(context, iconSize, showLabel = true).also { cell ->
                    cell.setOnClickListener { onOpen(app.id) }
                    cell.setOnLongClickListener { onMenu(app.id); true }
                    addView(cell)
                }
            }.also { cell ->
                if (cell.contentDescription != app.label) cell.setLabel(app.label)
                cell.icon = icon(app.id)
            }
        }
        requestLayout()
    }

    fun setIcon(id: String, bitmap: Bitmap) {
        cells[id]?.icon = bitmap
    }

    override fun onMeasure(widthSpec: Int, heightSpec: Int) {
        val w = MeasureSpec.getSize(widthSpec)
        columns = ((w - 2 * side) / (iconSize + context.dpi(30f))).coerceIn(3, 8)
        val cell = MeasureSpec.makeMeasureSpec((w - 2 * side) / columns, MeasureSpec.EXACTLY)
        val row = MeasureSpec.makeMeasureSpec(rowHeight, MeasureSpec.EXACTLY)
        order.forEach { it.measure(cell, row) }
        setMeasuredDimension(w, (order.size + columns - 1) / columns * rowHeight)
    }

    override fun onLayout(changed: Boolean, l: Int, t: Int, r: Int, b: Int) {
        order.forEachIndexed { i, cell ->
            val x = side + i % columns * cell.measuredWidth
            val y = i / columns * rowHeight
            cell.layout(x, y, x + cell.measuredWidth, y + rowHeight)
        }
    }
}
