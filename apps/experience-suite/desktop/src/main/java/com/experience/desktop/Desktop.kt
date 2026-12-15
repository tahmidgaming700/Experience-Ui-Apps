package com.experience.desktop

import android.app.ActivityOptions
import android.app.Presentation
import android.content.Context
import android.content.Intent
import android.graphics.drawable.Drawable
import android.os.Bundle
import android.os.SystemClock
import android.util.DisplayMetrics
import android.view.Display
import android.view.InputDevice
import android.view.MotionEvent
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.platform.ComposeView
import androidx.lifecycle.setViewTreeLifecycleOwner
import androidx.lifecycle.setViewTreeViewModelStoreOwner
import androidx.savedstate.setViewTreeSavedStateRegistryOwner
import com.experience.desktop.ui.DesktopScreen
import com.experience.design.theme.ExperienceTheme

/**
 * Shared, observable desktop state. One desktop is active at a time (either the on-phone
 * preview or the external-display presentation), so a single holder is enough. The windows
 * list, the pointer and the surface size all live here so the phone trackpad can drive the
 * desktop that is rendered on the TV/PC.
 */
object DesktopController {
    var surfaceW by mutableFloatStateOf(1920f)
    var surfaceH by mutableFloatStateOf(1080f)
    var cursor by mutableStateOf(Offset(960f, 540f))
    var showCursor by mutableStateOf(false)
    var rootView: View? = null                     // receives synthetic pointer events from the trackpad

    val windows = mutableStateListOf<DeskWindow>()
    var zTop by mutableIntStateOf(1)
    var launchpadOpen by mutableStateOf(false)

    fun setSurface(w: Float, h: Float) {
        surfaceW = w; surfaceH = h
        cursor = Offset(w / 2, h / 2)
    }

    fun focus(win: DeskWindow) { zTop += 1; win.z = zTop }

    fun open(type: PanelType) {
        if (type == PanelType.LAUNCHPAD) { launchpadOpen = true; return }
        val existing = windows.firstOrNull { it.type == type }
        if (existing != null) { existing.minimized = false; focus(existing) ; return }
        val i = windows.size
        val win = DeskWindow(
            type = type,
            x = (120 + i * 36).toFloat(),
            y = (90 + i * 30).toFloat(),
            w = if (type == PanelType.BROWSER) 760f else 520f,
            h = if (type == PanelType.BROWSER) 520f else 400f,
        )
        zTop += 1; win.z = zTop
        windows.add(win)
    }

    fun close(win: DeskWindow) { windows.remove(win) }

    fun reset() { windows.clear(); launchpadOpen = false; zTop = 1 }

    // --- synthetic pointer events: the phone trackpad drives the pointer on the other screen ---
    fun moveBy(dx: Float, dy: Float, speed: Float = 1.7f) {
        cursor = Offset(
            (cursor.x + dx * speed).coerceIn(0f, surfaceW),
            (cursor.y + dy * speed).coerceIn(0f, surfaceH),
        )
    }

    private fun ev(action: Int, downTime: Long): MotionEvent =
        MotionEvent.obtain(downTime, SystemClock.uptimeMillis(), action, cursor.x, cursor.y, 0).apply {
            source = InputDevice.SOURCE_TOUCHSCREEN
        }

    fun click() {
        val v = rootView ?: return
        val t = SystemClock.uptimeMillis()
        v.dispatchTouchEvent(ev(MotionEvent.ACTION_DOWN, t))
        v.dispatchTouchEvent(ev(MotionEvent.ACTION_UP, t))
    }

    private var dragDown = 0L
    fun dragStart() { dragDown = SystemClock.uptimeMillis(); rootView?.dispatchTouchEvent(ev(MotionEvent.ACTION_DOWN, dragDown)) }
    fun dragMove() { rootView?.dispatchTouchEvent(ev(MotionEvent.ACTION_MOVE, dragDown)) }
    fun dragEnd() { rootView?.dispatchTouchEvent(ev(MotionEvent.ACTION_UP, dragDown)) }
}

/** A launchable app on the device, for the Launchpad. */
data class AppEntry(val label: String, val pkg: String, val activity: String, val icon: Drawable?)

object AppRepo {
    fun launchable(context: Context): List<AppEntry> {
        val pm = context.packageManager
        val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        return runCatching { pm.queryIntentActivities(intent, 0) }.getOrNull().orEmpty()
            .mapNotNull { ri ->
                val ai = ri.activityInfo ?: return@mapNotNull null
                if (ai.packageName == context.packageName) return@mapNotNull null
                AppEntry(ri.loadLabel(pm).toString(), ai.packageName, ai.name,
                    runCatching { ri.loadIcon(pm) }.getOrNull())
            }
            .distinctBy { it.pkg }
            .sortedBy { it.label.lowercase() }
    }

    /** Launch an app on the desktop's display. Returns false if the platform blocks it
     *  (unprivileged apps can't always place activities on a secondary display). */
    fun launchOnDisplay(context: Context, entry: AppEntry, displayId: Int): Boolean = try {
        val i = Intent().setClassName(entry.pkg, entry.activity)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_MULTIPLE_TASK)
        val opts = ActivityOptions.makeBasic()
        if (displayId >= 0) opts.launchDisplayId = displayId
        context.startActivity(i, opts.toBundle())
        true
    } catch (e: Exception) {
        false
    }
}

/**
 * The desktop rendered on an external display (HDMI / wireless display / cast). Compose in a
 * Presentation (a Dialog) needs the ViewTree owners wired from the hosting Activity.
 */
class DesktopPresentation(
    private val host: ComponentActivity,
    display: Display,
) : Presentation(host, display) {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val metrics = DisplayMetrics().also { @Suppress("DEPRECATION") display.getRealMetrics(it) }
        DesktopController.setSurface(metrics.widthPixels.toFloat(), metrics.heightPixels.toFloat())
        val view = ComposeView(context).apply {
            setViewTreeLifecycleOwner(host)
            setViewTreeViewModelStoreOwner(host)
            setViewTreeSavedStateRegistryOwner(host)
            setContent {
                ExperienceTheme { DesktopScreen(displayId = display.displayId, external = true) }
            }
        }
        setContentView(view)
        DesktopController.rootView = view
    }

    override fun onStop() {
        if (DesktopController.rootView != null) DesktopController.rootView = null
        super.onStop()
    }
}
