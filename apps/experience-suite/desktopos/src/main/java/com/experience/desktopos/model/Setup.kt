package com.experience.desktopos.model

/**
 * First-run (and every-start) setup decisions. Pure: [FirstRun.plan] turns the observed state into
 * the actions to perform, so the rules are unit-tested; system/SystemSetup.kt performs them.
 */
data class SetupState(
    /** The shell holds WRITE_SECURE_SETTINGS (privileged system app on the OS image). */
    val canWriteSecure: Boolean,
    /** Settings.Global values ("1" = on; null = unset). */
    val freeformSupport: String?,
    val forceResizable: String?,
    val nonResizableMultiWindow: String?,
    /** The Experience wallpaper was already set once by the shell. */
    val wallpaperDone: Boolean,
    /** Default pins (taskbar, desktop, Start) were already chosen once. */
    val defaultsDone: Boolean,
    /** Settings.Secure.ASSISTANT (the assist component; null/empty = none). */
    val assistant: String?,
    /** User setting: the Meta (logo) key opens Start. */
    val metaKeyOpensStart: Boolean,
    /** Settings.Global.DEVICE_PROVISIONED == 1. */
    val deviceProvisioned: Boolean,
    /** The base's Provision app (com.android.provision/.DefaultActivity) is installed and enabled. */
    val provisionAvailable: Boolean,
    /** Our own assist component, flattened ("com.experience.desktopos/.ui.StartKeyActivity"). */
    val ownAssistComponent: String,
    /**
     * The freeform switches were turned on once already. They are not written again, so a user who
     * turns them off in Developer options keeps that choice (Experience Desktop settings can turn
     * them back on).
     */
    val windowSetupDone: Boolean = false,
)

enum class SetupAction {
    /** Settings.Global enable_freeform_support = 1 (live: WindowManagerService observes it). */
    ENABLE_FREEFORM,
    /** Settings.Global force_resizable_activities = 1: every app can be a resizable window. */
    ENABLE_FORCE_RESIZABLE,
    /** Settings.Global enable_non_resizable_multi_window = 1 (Android 12+): non-resizable apps too. */
    ENABLE_NON_RESIZABLE_MULTI_WINDOW,
    /** Set the Experience wallpaper (WallpaperManager; SET_WALLPAPER is a normal permission). */
    SET_WALLPAPER,
    /** Pin the default apps (taskbar, desktop icons, Start). */
    PIN_DEFAULTS,
    /** Settings.Secure.ASSISTANT = the shell's Start menu, so a lone Meta key press opens Start. */
    CLAIM_META_KEY,
    /** Give the Meta key back (setting turned off and the shell is still the assist component). */
    RELEASE_META_KEY,
    /** Start the base's Provision activity (it marks the device provisioned and disables itself). */
    RUN_PROVISION,
    /** No Provision app: mark the device provisioned as Provision would (DEVICE_PROVISIONED, USER_SETUP_COMPLETE). */
    MARK_PROVISIONED,
}

object FirstRun {
    fun plan(s: SetupState): List<SetupAction> {
        val out = ArrayList<SetupAction>()
        if (!s.deviceProvisioned) {
            when {
                s.provisionAvailable -> out += SetupAction.RUN_PROVISION
                s.canWriteSecure -> out += SetupAction.MARK_PROVISIONED
            }
        }
        if (s.canWriteSecure) {
            if (!s.windowSetupDone) {
                if (s.freeformSupport != "1") out += SetupAction.ENABLE_FREEFORM
                if (s.forceResizable != "1") out += SetupAction.ENABLE_FORCE_RESIZABLE
                if (s.nonResizableMultiWindow != "1") out += SetupAction.ENABLE_NON_RESIZABLE_MULTI_WINDOW
            }
            val ownsAssist = s.assistant == s.ownAssistComponent
            // Only take the Meta key when no assistant is configured: never replace the user's.
            if (s.metaKeyOpensStart && s.assistant.isNullOrEmpty()) out += SetupAction.CLAIM_META_KEY
            if (!s.metaKeyOpensStart && ownsAssist) out += SetupAction.RELEASE_META_KEY
        }
        if (!s.wallpaperDone) out += SetupAction.SET_WALLPAPER
        if (!s.defaultsDone) out += SetupAction.PIN_DEFAULTS
        return out
    }
}

/** What the platform granted the shell (PackageManager.checkPermission and friends). */
data class Grants(
    val realGetTasks: Boolean = false,
    val reorderTasks: Boolean = false,
    val writeSecureSettings: Boolean = false,
    val reboot: Boolean = false,
    val shutdown: Boolean = false,
    val accessNotifications: Boolean = false,
    val forceStop: Boolean = false,
    /** Installed on the system image (FLAG_SYSTEM). */
    val systemApp: Boolean = false,
    /** Notification access granted to NotificationCountService (by the user). */
    val notificationListener: Boolean = false,
    /** LockAdminReceiver is an active device admin. */
    val lockAdmin: Boolean = false,
    /** Freeform windows are on (Settings.Global enable_freeform_support, or the device feature). */
    val freeform: Boolean = false,
)

/** A feature that is limited without some grant, with the message the shell shows. */
data class Limitation(val feature: String, val message: String)

/** Which features work with the current grants, and why the others do not. */
object Capabilities {
    fun canListWindows(g: Grants) = g.realGetTasks
    fun canFocusWindows(g: Grants) = g.reorderTasks
    fun canCountNotifications(g: Grants) = g.notificationListener || g.accessNotifications
    fun canRestart(g: Grants) = g.reboot || g.shutdown
    fun canShutDown(g: Grants) = g.shutdown
    fun canForceStop(g: Grants) = g.forceStop

    private const val SYSTEM_HINT = "It is granted when Experience Desktop is installed as a privileged system app (/system/priv-app), as in Experience Desktop OS."

    fun limitations(g: Grants): List<Limitation> = buildList {
        if (!g.realGetTasks) add(Limitation("Taskbar windows", "Other apps' open windows cannot be listed on the taskbar (needs REAL_GET_TASKS). $SYSTEM_HINT"))
        if (!g.reorderTasks) add(Limitation("Switch windows", "Taskbar buttons cannot bring windows to the front (needs REORDER_TASKS)."))
        if (!g.writeSecureSettings) add(Limitation("Window setup and Meta key", "Freeform windows and the Meta key cannot be set up (needs WRITE_SECURE_SETTINGS). $SYSTEM_HINT"))
        if (!g.freeform) add(Limitation("Freeform windows", "Freeform windows are off, so apps open full screen."))
        if (!canCountNotifications(g)) add(Limitation("Notification count", "The tray cannot count notifications. Allow notification access for Experience Desktop, or install it as a privileged system app."))
        if (!g.shutdown) add(Limitation("Shut down", "Shut down and Restart need the SHUTDOWN / REBOOT permissions. $SYSTEM_HINT"))
        if (!g.forceStop) add(Limitation("Force stop", "Apps cannot be force-stopped from the taskbar (needs FORCE_STOP_PACKAGES). $SYSTEM_HINT"))
    }
}
