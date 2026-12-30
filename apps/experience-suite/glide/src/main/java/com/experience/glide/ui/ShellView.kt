package com.experience.glide.ui

import android.annotation.SuppressLint
import android.content.Context
import android.view.Choreographer
import android.view.MotionEvent
import android.view.VelocityTracker
import android.view.View
import android.view.ViewConfiguration
import android.widget.FrameLayout
import com.experience.glide.motion.Spring
import kotlin.math.abs

/**
 * Holds the three panels on one vertical line: controls above, home, all apps below. [position] is
 * 0 at home, 1 with all apps open and -1 with controls open. Moving only sets translations; a panel
 * that is fully covered is not drawn at all.
 */
@SuppressLint("ViewConstructor")
class ShellView(context: Context, private val home: View, private val apps: AppsView, private val controls: ControlsView) : FrameLayout(context) {
    var onSettled: (Int) -> Unit = {}

    var position = 0f
        private set
    val target get() = Math.round(spring.target / span())

    private val spring = Spring()
    private val slop = ViewConfiguration.get(context).scaledTouchSlop
    private val flingSpeed = context.dp(420f)
    private var tracker: VelocityTracker? = null
    private var downX = 0f
    private var downY = 0f
    private var lastY = 0f
    private var dragging = false
    private var startPanel = 0
    private var ticking = false
    private var lastFrame = 0L
    private val frame = Choreographer.FrameCallback { now -> tick(now) }

    init {
        addView(home)
        addView(apps)
        addView(controls)
        apply(0f)
    }

    private fun span() = height.coerceAtLeast(1).toFloat()

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
        super.onSizeChanged(w, h, oldw, oldh)
        val panel = Math.round(position).toFloat()
        spring.snapTo(panel * h)
        apply(panel)
    }

    private fun apply(value: Float) {
        position = value.coerceIn(-1f, 1f)
        val h = span()
        apps.translationY = (1f - position.coerceAtLeast(0f)) * h
        controls.translationY = (-1f - position.coerceAtMost(0f)) * h
        home.translationY = -position * h * 0.18f
        apps.visibility = if (position > 0f) VISIBLE else INVISIBLE
        controls.visibility = if (position < 0f) VISIBLE else INVISIBLE
        home.visibility = if (abs(position) < 1f) VISIBLE else INVISIBLE
    }

    fun goTo(panel: Int, animate: Boolean = true, velocity: Float = 0f) {
        val h = span()
        if (!animate) {
            stopTicking()
            spring.snapTo(panel * h)
            apply(panel.toFloat())
            onSettled(panel)
            return
        }
        spring.start(position * h, panel * h, velocity)
        if (!ticking) {
            ticking = true
            lastFrame = 0L
            Choreographer.getInstance().postFrameCallback(frame)
        }
    }

    private fun tick(now: Long) {
        val dt = if (lastFrame == 0L) 1f / 60 else ((now - lastFrame) / 1e9f).coerceIn(0f, 0.1f)
        lastFrame = now
        val more = spring.step(dt)
        apply(spring.value / span())
        if (more) {
            Choreographer.getInstance().postFrameCallback(frame)
        } else {
            ticking = false
            onSettled(target)
        }
    }

    private fun stopTicking() {
        ticking = false
        Choreographer.getInstance().removeFrameCallback(frame)
    }

    /** True when the current panel leaves a vertical drag of [dy] pixels to the shell. */
    private fun wants(dy: Float) = when {
        position > 0f -> dy > 0 && apps.atTop && !apps.moving
        position < 0f -> dy < 0 && controls.atBottom
        else -> true
    }

    override fun onInterceptTouchEvent(event: MotionEvent): Boolean {
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                begin(event)
                if (ticking) {
                    // Catch a panel in flight.
                    stopTicking()
                    startDrag(event)
                    return true
                }
            }
            MotionEvent.ACTION_MOVE -> {
                tracker?.addMovement(event)
                val dy = event.y - downY
                if (abs(dy) > slop && abs(dy) > abs(event.x - downX) && wants(dy)) {
                    startDrag(event)
                    // Also moves by what this event brought: a stuttering phone sends a swipe in one piece.
                    dragTo(event.y, downY + if (dy > 0) slop else -slop)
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
            MotionEvent.ACTION_MOVE -> if (dragging) dragTo(event.y, lastY)
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> if (dragging) {
                if (event.actionMasked == MotionEvent.ACTION_UP) dragTo(event.y, lastY)
                tracker?.computeCurrentVelocity(1000)
                val speed = -(tracker?.yVelocity ?: 0f)
                end()
                goTo(settle(speed), velocity = speed)
            }
        }
        return true
    }

    private fun dragTo(y: Float, from: Float) {
        lastY = y
        // One gesture moves one panel: it never runs from the apps through home to the controls.
        apply((position - (y - from) / span()).coerceIn(if (startPanel > 0) 0f else -1f, if (startPanel < 0) 0f else 1f))
    }

    /** The panel a released drag goes to: the way it was thrown, else the next one after a quarter of the way. */
    private fun settle(speed: Float): Int = when {
        speed > flingSpeed -> if (position < 0f) 0 else 1
        speed < -flingSpeed -> if (position > 0f) 0 else -1
        position - startPanel > 0.25f -> startPanel + 1
        position - startPanel < -0.25f -> startPanel - 1
        else -> startPanel
    }.coerceIn(if (startPanel > 0) 0 else -1, if (startPanel < 0) 0 else 1)

    private fun startDrag(event: MotionEvent) {
        dragging = true
        startPanel = if (position > 0f) 1 else if (position < 0f) -1 else 0
        lastY = event.y
    }

    private fun begin(event: MotionEvent) {
        end()
        tracker = VelocityTracker.obtain().apply { addMovement(event) }
        downX = event.x
        downY = event.y
        lastY = event.y
    }

    private fun end() {
        dragging = false
        tracker?.recycle()
        tracker = null
    }

    override fun onDetachedFromWindow() {
        super.onDetachedFromWindow()
        stopTicking()
        end()
    }
}
