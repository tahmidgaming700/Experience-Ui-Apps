package com.experience.glide.ui

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.media.AudioManager
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.SeekBar
import android.widget.TextView
import com.experience.glide.R

/** Quick switches and shortcuts. Only shows what an ordinary app may really do or open. */
class ControlsView(context: Context) : ScrollView(context) {
    private val audio = context.getSystemService(AudioManager::class.java)
    private val column = LinearLayout(context).apply {
        orientation = LinearLayout.VERTICAL
        setPadding(context.dpi(20f), context.dpi(20f), context.dpi(20f), context.dpi(28f))
    }
    private val volume = SeekBar(context).apply {
        contentDescription = context.getString(R.string.media_volume)
        progressTintList = ColorStateList.valueOf(context.getColor(R.color.copper))
        thumbTintList = ColorStateList.valueOf(context.getColor(R.color.sand))
    }
    private val meterText = label("", 14f, R.color.sand_dim)

    val atBottom get() = !canScrollVertically(1)

    init {
        setBackgroundColor(context.getColor(R.color.ink))
        isFillViewport = true
        overScrollMode = OVER_SCROLL_NEVER
        addView(column)
        column.addView(label(context.getString(R.string.controls), 30f, R.color.sand))
    }

    /** One button of a row: [checked] is null for a plain shortcut. */
    class Tile(val label: Int, val checked: Boolean? = null, val action: () -> Unit)

    private val states = HashMap<Int, Button>()

    fun build(rows: List<List<Tile>>, footer: List<Tile>) {
        rows.forEach(::addRow)
        column.addView(label(context.getString(R.string.media_volume), 14f, R.color.sand_dim))
        column.addView(volume, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, context.dpi(48f)))
        volume.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(bar: SeekBar, value: Int, fromUser: Boolean) {
                // Do Not Disturb can forbid the change.
                if (fromUser) runCatching { audio.setStreamVolume(AudioManager.STREAM_MUSIC, value, 0) }
            }
            override fun onStartTrackingTouch(bar: SeekBar) = Unit
            override fun onStopTrackingTouch(bar: SeekBar) = Unit
        })
        footer.forEach { addRow(listOf(it)) }
        column.addView(meterText)
        refresh()
    }

    private fun addRow(tiles: List<Tile>) {
        // A divider rather than margins: it leaves no gap beside a hidden tile.
        val row = LinearLayout(context).apply {
            isBaselineAligned = false // one- and two-line tiles sit level
            showDividers = LinearLayout.SHOW_DIVIDER_MIDDLE
            dividerDrawable = GradientDrawable().apply { setSize(context.dpi(10f), 0) }
        }
        for (tile in tiles) {
            val button = Button(context, null, 0).apply {
                gravity = Gravity.CENTER
                textSize = 15f
                isAllCaps = false
                setOnClickListener { tile.action() }
            }
            states[tile.label] = button
            style(button, tile.label, tile.checked)
            row.addView(button, LinearLayout.LayoutParams(0, context.dpi(60f), 1f))
        }
        column.addView(row, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { topMargin = context.dpi(10f) })
    }

    fun setChecked(label: Int, on: Boolean) {
        states[label]?.let { style(it, label, on) }
    }

    fun hide(label: Int) {
        val tile = states[label] ?: return
        tile.visibility = View.GONE
        val row = tile.parent as LinearLayout
        if ((0 until row.childCount).all { row.getChildAt(it).visibility == View.GONE }) row.visibility = View.GONE
    }

    private fun style(button: Button, label: Int, checked: Boolean?) {
        val on = checked == true
        val name = context.getString(label)
        button.text = if (checked == null) name else "$name\n${context.getString(if (on) R.string.on else R.string.off)}"
        button.setTextColor(context.getColor(if (on) R.color.ink else R.color.sand))
        val shape = GradientDrawable().apply {
            setColor(context.getColor(if (on) R.color.mint else R.color.ink_raised))
            val r = context.dp(24f)
            val tight = context.dp(8f)
            cornerRadii = floatArrayOf(r, r, r, r, tight, tight, r, r)
        }
        button.background = RippleDrawable(ColorStateList.valueOf(context.getColor(R.color.ink_line)), shape, null)
    }

    fun setMeterText(text: String?) {
        meterText.text = text.orEmpty()
        meterText.visibility = if (text == null) GONE else VISIBLE
    }

    /** Reads the volume again; it may have changed with the phone's buttons. */
    fun refresh() {
        volume.max = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
        volume.progress = audio.getStreamVolume(AudioManager.STREAM_MUSIC)
    }

    private fun label(value: String, size: Float, color: Int) = TextView(context).apply {
        text = value
        textSize = size
        setTextColor(context.getColor(color))
        setPadding(context.dpi(4f), context.dpi(14f), context.dpi(4f), context.dpi(4f))
    }
}
