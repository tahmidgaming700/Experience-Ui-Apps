package com.experience.desktopos.system

import android.Manifest
import android.app.Activity
import android.app.ActivityManager
import android.app.ActivityOptions
import android.content.ActivityNotFoundException
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.LauncherApps
import android.content.pm.PackageManager
import android.graphics.Rect
import android.os.Build
import android.provider.Settings
import android.util.Log
import android.view.WindowInsets
import android.view.WindowManager
import com.experience.desktopos.model.AppId
import com.experience.desktopos.model.Box
import com.experience.desktopos.model.RawTask
import com.experience.desktopos.model.WindowGeometry
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Running windows (tasks) of all apps. ActivityManager.getRunningTasks() returns every app's tasks
 * only to holders of REAL_GET_TASKS (signature|privileged); without it the platform returns the
 * shell's own tasks only, which the taskbar filters out, so the taskbar shows pinned apps only.
 *
 * Android 13 has no public task-change callback (TaskStackListener is hidden), so the list is
 * polled while the desktop is started (every [POLL_MS]); it costs one binder call.
 */
class TaskRepository(private val context: Context, private val scope: CoroutineScope) {
    private val am = context.getSystemService(ActivityManager::class.java)
    private val _tasks = MutableStateFlow<List<RawTask>>(emptyList())
    val tasks: StateFlow<List<RawTask>> = _tasks.asStateFlow()
    private var job: Job? = null
    private var users = 0

    fun start() {
        users++
        if (job?.isActive == true) return
        job = scope.launch {
            while (isActive) {
                refresh()
                delay(POLL_MS)
            }
        }
    }

    fun stop() {
        users = (users - 1).coerceAtLeast(0)
        if (users == 0) { job?.cancel(); job = null }
    }

    /** The task list is being polled (some screen of the shell is started). */
    val polling: Boolean get() = job?.isActive == true

    suspend fun refresh() {
        val list = withContext(Dispatchers.Default) { read() }
        if (list != _tasks.value) _tasks.value = list
    }

    @Suppress("DEPRECATION")
    private fun read(): List<RawTask> = try {
        am?.getRunningTasks(MAX_TASKS).orEmpty().map { t ->
            val cn = t.baseActivity ?: t.topActivity
            RawTask(
                taskId = t.taskId,
                packageName = cn?.packageName,
                className = cn?.className,
                label = t.taskDescription?.label,
                isRunning = t.isRunning,
                isVisible = if (Build.VERSION.SDK_INT >= 32) t.isVisible else true,
            )
        }
    } catch (e: Exception) {
        Log.w("ExperienceDesktop", "getRunningTasks: $e")
        emptyList()
    }

    /** Brings [taskId] to the front (REORDER_TASKS, a normal permission). */
    fun focus(taskId: Int): Boolean = try {
        am?.moveTaskToFront(taskId, 0)
        scope.launch { delay(150); refresh() }
        true
    } catch (e: Exception) {
        Log.w("ExperienceDesktop", "moveTaskToFront: $e")
        false
    }

    /**
     * Force-stops [packageName] (FORCE_STOP_PACKAGES): every window of the app closes at once, without
     * saving, and its alarms and jobs are cancelled until it is opened again. Android 13 gives a
     * privileged app no way to close a single window (REMOVE_TASKS is signature|recents|role), so the
     * taskbar names it "Force stop" and asks first. False when not permitted.
     */
    fun forceStop(packageName: String): Boolean {
        if (context.checkSelfPermission("android.permission.FORCE_STOP_PACKAGES") != PackageManager.PERMISSION_GRANTED) return false
        val ok = Hidden.forceStopPackage(context, packageName)
        scope.launch { delay(250); refresh() }
        return ok
    }

    companion object {
        const val POLL_MS = 1000L
        const val MAX_TASKS = 64
    }
}

/**
 * Opens apps as freeform windows. Freeform needs: the platform switch (Settings.Global
 * enable_freeform_support, or the freeform device feature), launch bounds
 * (ActivityOptions.setLaunchBounds, public) and - on a display that is not itself in freeform mode
 * (a PC-mode display is) - the freeform launch windowing mode (ActivityOptions
 * .setLaunchWindowingMode, hidden, by reflection). See TaskLaunchParamsModifier in android13-release.
 * Any failure falls back to a plain launch (full screen).
 */
class WindowLauncher(private val context: Context, private val store: DesktopStore, private val apps: AppRepository) {
    private val launcherApps = context.getSystemService(LauncherApps::class.java)

    fun freeformEnabled(): Boolean = freeformEnabled(context)

    /** Display size and system-bar insets of the shell's display, in px. */
    private fun displayFrame(): Pair<Rect, Box> {
        val (w, h) = displaySize(context)
        val ins = runCatching {
            context.getSystemService(WindowManager::class.java).maximumWindowMetrics.windowInsets
                .getInsetsIgnoringVisibility(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
        }.getOrNull()
        return Rect(0, 0, w, h) to Box(ins?.left ?: 0, ins?.top ?: 0, ins?.right ?: 0, ins?.bottom ?: 0)
    }

    /** Launch options for a new window, or null to launch normally. */
    fun options(maximized: Boolean = store.settings.value.openMaximized): ActivityOptions? {
        if (!freeformEnabled()) return null
        return try {
            val (bounds, insets) = displayFrame()
            val density = context.resources.displayMetrics.density
            val work = WindowGeometry.workArea(bounds.width(), bounds.height(), insets, density, store.settings.value.taskbarPosition)
            val b = WindowGeometry.launchBounds(work, maximized, store.nextCascade(), density)
            ActivityOptions.makeBasic().apply {
                setLaunchBounds(Rect(b.left, b.top, b.right, b.bottom))
                Hidden.setLaunchWindowingMode(this, Hidden.WINDOWING_MODE_FREEFORM)
            }
        } catch (e: Exception) {
            Log.w("ExperienceDesktop", "freeform options: $e")
            null
        }
    }

    /** Opens [id]. Returns false (and logs) when it cannot be started. */
    fun launch(source: Activity?, id: AppId, sourceBounds: Rect? = null): Boolean {
        val cn = ComponentName(id.packageName, id.className)
        val opts = options()
        val user = apps.info(id)?.user
        return try {
            if (user != null && launcherApps != null) {
                launcherApps.startMainActivity(cn, user, sourceBounds, opts?.toBundle())
            } else {
                val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER).setComponent(cn)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED)
                (source ?: context).startActivity(intent, opts?.toBundle())
            }
            store.opened(id)
            true
        } catch (e: Exception) {
            Log.w("ExperienceDesktop", "launch $cn: $e")
            if (opts != null) runCatching { // retry without window options
                context.startActivity(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER).setComponent(cn).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                store.opened(id)
                return true
            }
            false
        }
    }

    /** Opens an arbitrary intent (system settings pages, the files app) as a window. */
    fun open(source: Activity?, intent: Intent): Boolean {
        val i = Intent(intent).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        val opts = options()
        return try {
            (source ?: context).startActivity(i, opts?.toBundle())
            true
        } catch (e: ActivityNotFoundException) {
            false
        } catch (e: Exception) {
            Log.w("ExperienceDesktop", "open $intent: $e")
            runCatching { context.startActivity(i); true }.getOrDefault(false)
        }
    }
}
