package com.experience.desktopos.model

/**
 * One task as the platform reports it (ActivityManager.RunningTaskInfo), reduced to what the
 * taskbar needs, so the mapping is testable without Android. The platform lists tasks most
 * recently used first.
 */
data class RawTask(
    val taskId: Int,
    /** Package and class of the task's root activity (baseActivity), when known. */
    val packageName: String?,
    val className: String?,
    /** TaskDescription label, if the app set one (else the app label is used). */
    val label: String? = null,
    val isRunning: Boolean = true,
    val isVisible: Boolean = true,
)

/** A window (task) on the taskbar. */
data class WindowTask(val taskId: Int, val packageName: String, val className: String?, val label: String?)

/**
 * A taskbar button: a pinned app, a running app, or both: a pinned app's button also stands
 * for its windows.
 */
data class TaskbarItem(
    /** Launch target (pinned app or the task's own launcher activity), if known. */
    val app: AppId?,
    val packageName: String,
    val label: String,
    /** Windows of this app, front-most first; empty = not running. */
    val taskIds: List<Int>,
    val pinned: Boolean,
    /** One of its windows is the focused (top) task. */
    val active: Boolean,
    /** The taskbar may offer "Force stop" for this app (see [TaskModel.canForceStop]). */
    val canForceStop: Boolean = false,
) {
    val running: Boolean get() = taskIds.isNotEmpty()
    val key: String get() = app?.encode() ?: "task:$packageName"
}

/** What a click on a taskbar button does. */
sealed interface TaskbarClick {
    data class Launch(val app: AppId) : TaskbarClick
    data class Focus(val taskId: Int) : TaskbarClick
    data object Nothing : TaskbarClick
}

object TaskModel {
    /**
     * Packages whose tasks are never shown as windows: the system UI and the base's other home
     * screens (Launcher3QuickStep stays installed as the recents provider), Settings' fallback
     * home, and the one-shot provisioning / calibration homes.
     */
    val HIDDEN_PACKAGES = setOf(
        "com.android.systemui",
        "com.android.launcher3",
        "com.android.provision",
        "org.zeroxlab.util.tscal",
    )

    /** Activities of otherwise visible packages that are not app windows. */
    val HIDDEN_ACTIVITIES = setOf(
        "com.android.settings.FallbackHome",
        "com.android.internal.app.ResolverActivity",
        "com.android.internal.app.ChooserActivity",
    )

    /**
     * The shell's own activities that are real windows (Experience Desktop settings); its desktop,
     * Start menu and key activities are not.
     */
    val OWN_WINDOW_CLASSES = setOf("com.experience.desktopos.ui.SettingsActivity")

    /**
     * The windows to show: tasks of real apps, without the shell's desktop and the home screens.
     * [homeActivities] are the HOME activities of other apps, flattened as "package/class": only a
     * task whose root is one of them is hidden, not every task of that package (Settings has a
     * fallback HOME activity, but its settings windows are normal windows).
     */
    fun windows(
        raw: List<RawTask>,
        ownPackage: String,
        homeActivities: Set<String> = emptySet(),
        ownWindowClasses: Set<String> = OWN_WINDOW_CLASSES,
    ): List<WindowTask> =
        raw.filter { t ->
            val pkg = t.packageName
            pkg != null && t.isRunning && pkg !in HIDDEN_PACKAGES && t.className !in HIDDEN_ACTIVITIES &&
                (pkg != ownPackage || t.className in ownWindowClasses) &&
                (t.className == null || "$pkg/${t.className}" !in homeActivities)
        }.distinctBy { it.taskId }
            .map { WindowTask(it.taskId, it.packageName!!, it.className, it.label?.takeIf { l -> l.isNotBlank() }) }

    /**
     * Whether the taskbar offers "Force stop" for [packageName]: never for the shell itself, and never
     * for apps whose force stop would silently break something the user relies on ([protectedPackages]:
     * clock and calendar apps and apps that schedule exact alarms; force stop cancels their alarms
     * and jobs until they are opened again).
     */
    fun canForceStop(packageName: String, ownPackage: String, protectedPackages: Set<String>): Boolean =
        packageName != ownPackage && packageName !in protectedPackages && packageName !in HIDDEN_PACKAGES

    /**
     * The focused window: the top task ([raw] is most recent first) when it is an app window. When
     * the shell (desktop, Start menu) or another home is on top, no window is active.
     */
    fun activeTaskId(raw: List<RawTask>, windows: List<WindowTask>): Int? {
        val top = raw.firstOrNull { it.isVisible } ?: return null
        return top.taskId.takeIf { id -> windows.any { it.taskId == id } }
    }

    /**
     * Keeps taskbar buttons from jumping around: windows seen before keep their position, new ones
     * are added at the end. [previous] is the last order (task ids).
     */
    fun stableOrder(previous: List<Int>, windows: List<WindowTask>): List<WindowTask> {
        val byId = windows.associateBy { it.taskId }
        val kept = previous.mapNotNull { byId[it] }
        val known = previous.toSet()
        // New windows: oldest first, so the newest ends up last (the platform lists newest first).
        val added = windows.filter { it.taskId !in known }.reversed()
        return kept + added
    }

    /**
     * Taskbar buttons: the pinned apps in pin order (with their windows), then running apps that are
     * not pinned, in [windows] order (see [stableOrder]). Windows of one app share one button.
     * [labelOf] gives the app label for a package; [appOf] the launch target of an unpinned window.
     */
    fun taskbarItems(
        pinned: List<AppId>,
        windows: List<WindowTask>,
        activeTaskId: Int?,
        labelOf: (AppId?, String) -> String,
        appOf: (WindowTask) -> AppId? = { w -> w.className?.let { AppId(w.packageName, it) } },
    ): List<TaskbarItem> {
        val byPackage = LinkedHashMap<String, MutableList<WindowTask>>()
        for (w in windows) byPackage.getOrPut(w.packageName) { mutableListOf() }.add(w)
        val out = ArrayList<TaskbarItem>()
        val claimed = HashSet<String>()
        for (pin in pinned) {
            // A package's windows go to its first pinned activity only.
            val tasks = if (claimed.add(pin.packageName)) byPackage[pin.packageName].orEmpty() else emptyList()
            out += TaskbarItem(
                app = pin, packageName = pin.packageName, label = labelOf(pin, pin.packageName),
                taskIds = frontFirst(tasks, activeTaskId), pinned = true,
                active = activeTaskId != null && tasks.any { it.taskId == activeTaskId },
            )
        }
        for ((pkg, tasks) in byPackage) {
            if (pkg in claimed) continue
            val app = appOf(tasks.first())
            out += TaskbarItem(
                app = app, packageName = pkg, label = tasks.first().label ?: labelOf(app, pkg),
                taskIds = frontFirst(tasks, activeTaskId), pinned = false,
                active = activeTaskId != null && tasks.any { it.taskId == activeTaskId },
            )
        }
        return out
    }

    private fun frontFirst(tasks: List<WindowTask>, active: Int?): List<Int> {
        val ids = tasks.map { it.taskId }
        return if (active != null && active in ids) listOf(active) + ids.filter { it != active } else ids
    }

    /**
     * Click on a button: not running -> launch; running but not focused -> bring its front window
     * forward; focused with several windows -> cycle to the next one; focused with one -> nothing
     * (Android 13 freeform windows cannot be minimised by another app).
     */
    fun click(item: TaskbarItem): TaskbarClick = when {
        !item.running -> item.app?.let { TaskbarClick.Launch(it) } ?: TaskbarClick.Nothing
        !item.active -> TaskbarClick.Focus(item.taskIds.first())
        item.taskIds.size > 1 -> TaskbarClick.Focus(item.taskIds[1])
        else -> TaskbarClick.Nothing
    }
}
