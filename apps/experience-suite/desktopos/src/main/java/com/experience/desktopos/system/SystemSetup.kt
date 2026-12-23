package com.experience.desktopos.system

import android.Manifest
import android.app.Activity
import android.app.WallpaperManager
import android.app.admin.DevicePolicyManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.provider.Settings
import android.util.Log
import android.view.WindowManager
import com.experience.desktopos.model.AppInfo
import com.experience.desktopos.model.DefaultApps
import com.experience.desktopos.model.FirstRun
import com.experience.desktopos.model.Grants
import com.experience.desktopos.model.SetupAction
import com.experience.desktopos.model.SetupState
import com.experience.desktopos.model.WallpaperRenderer
import com.experience.desktopos.ui.StartKeyActivity
import com.experience.design.theme.ExperienceThemeSettings
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Settings.Global [key] as a number (read as text: the platform stores every value as a string). */
fun globalInt(context: Context, key: String, default: Int = 0): Int =
    runCatching { Settings.Global.getString(context.contentResolver, key)?.trim()?.toIntOrNull() }.getOrNull() ?: default

/** Freeform windows are available: the device feature, or the development setting (WindowManagerService reads both). */
fun freeformEnabled(context: Context): Boolean =
    context.packageManager.hasSystemFeature(PackageManager.FEATURE_FREEFORM_WINDOW_MANAGEMENT) ||
        globalInt(context, "enable_freeform_support") != 0

/**
 * The display size in px: the largest window bounds, else the display metrics, else 1920x1080 (a
 * context without a display reports 0 x 0).
 */
fun displaySize(context: Context): Pair<Int, Int> {
    val b = runCatching { context.getSystemService(WindowManager::class.java)?.maximumWindowMetrics?.bounds }.getOrNull()
    if (b != null && b.width() > 0 && b.height() > 0) return b.width() to b.height()
    val m = context.resources.displayMetrics
    if (m.widthPixels > 0 && m.heightPixels > 0) return m.widthPixels to m.heightPixels
    return 1920 to 1080
}

/** Reads what the platform granted the shell. */
object GrantReader {
    private fun has(context: Context, perm: String) = context.checkSelfPermission(perm) == PackageManager.PERMISSION_GRANTED

    fun read(context: Context): Grants {
        val dpm = context.getSystemService(DevicePolicyManager::class.java)
        val nm = context.getSystemService(android.app.NotificationManager::class.java)
        return Grants(
            realGetTasks = has(context, "android.permission.REAL_GET_TASKS"),
            reorderTasks = has(context, Manifest.permission.REORDER_TASKS),
            writeSecureSettings = has(context, Manifest.permission.WRITE_SECURE_SETTINGS),
            reboot = has(context, Manifest.permission.REBOOT),
            shutdown = has(context, "android.permission.SHUTDOWN"),
            accessNotifications = has(context, "android.permission.ACCESS_NOTIFICATIONS"),
            forceStop = has(context, "android.permission.FORCE_STOP_PACKAGES"),
            systemApp = context.applicationInfo.flags and ApplicationInfo.FLAG_SYSTEM != 0,
            notificationListener = runCatching { nm?.isNotificationListenerAccessGranted(ComponentName(context, NotificationCountService::class.java)) == true }.getOrDefault(false),
            lockAdmin = runCatching { dpm?.isAdminActive(ComponentName(context, LockAdminReceiver::class.java)) == true }.getOrDefault(false),
            freeform = freeformEnabled(context),
        )
    }
}

/**
 * Performs [FirstRun.plan] on every desktop start. The freeform switches, the wallpaper and the
 * default pins happen once; the Meta key, provisioning and the accent are checked each time.
 */
class SystemSetup(
    private val context: Context,
    private val store: DesktopStore,
    private val apps: AppRepository,
) {
    private val resolver = context.contentResolver
    private val ownAssist = ComponentName(context, StartKeyActivity::class.java).flattenToShortString()

    private fun global(key: String): String? = runCatching { Settings.Global.getString(resolver, key) }.getOrNull()
    private fun secure(key: String): String? = runCatching { Settings.Secure.getString(resolver, key) }.getOrNull()

    private fun putGlobal(key: String, value: String) = try {
        Settings.Global.putString(resolver, key, value)
    } catch (e: SecurityException) {
        Log.w(TAG, "Settings.Global $key: $e"); false
    }

    private fun putSecure(key: String, value: String?) = try {
        Settings.Secure.putString(resolver, key, value)
    } catch (e: SecurityException) {
        Log.w(TAG, "Settings.Secure $key: $e"); false
    }

    private fun provisionComponent(): ComponentName? {
        val cn = ComponentName("com.android.provision", "com.android.provision.DefaultActivity")
        return runCatching {
            val ai = context.packageManager.getActivityInfo(cn, PackageManager.MATCH_DISABLED_COMPONENTS)
            val state = context.packageManager.getComponentEnabledSetting(cn)
            val enabled = when (state) {
                PackageManager.COMPONENT_ENABLED_STATE_ENABLED -> true
                PackageManager.COMPONENT_ENABLED_STATE_DEFAULT -> ai.enabled && ai.applicationInfo.enabled
                else -> false
            }
            cn.takeIf { enabled }
        }.getOrNull()
    }

    fun state(grants: Grants): SetupState = SetupState(
        canWriteSecure = grants.writeSecureSettings,
        freeformSupport = global("enable_freeform_support"),
        forceResizable = global("force_resizable_activities"),
        nonResizableMultiWindow = global("enable_non_resizable_multi_window"),
        wallpaperDone = store.wallpaperDone,
        defaultsDone = store.defaultsDone,
        assistant = secure("assistant"),
        metaKeyOpensStart = store.settings.value.metaKeyOpensStart,
        deviceProvisioned = global(Settings.Global.DEVICE_PROVISIONED) == "1",
        provisionAvailable = provisionComponent() != null,
        ownAssistComponent = ownAssist,
        windowSetupDone = store.windowSetupDone,
    )

    /** Runs the plan. [activity] starts Provision when needed. Returns the actions performed. */
    suspend fun run(activity: Activity?, grants: Grants): List<SetupAction> {
        val plan = FirstRun.plan(state(grants))
        val done = ArrayList<SetupAction>()
        val windowActions = setOf(SetupAction.ENABLE_FREEFORM, SetupAction.ENABLE_FORCE_RESIZABLE, SetupAction.ENABLE_NON_RESIZABLE_MULTI_WINDOW)
        for (action in plan) {
            val ok = when (action) {
                SetupAction.ENABLE_FREEFORM -> putGlobal("enable_freeform_support", "1")
                SetupAction.ENABLE_FORCE_RESIZABLE -> putGlobal("force_resizable_activities", "1")
                SetupAction.ENABLE_NON_RESIZABLE_MULTI_WINDOW -> putGlobal("enable_non_resizable_multi_window", "1")
                SetupAction.CLAIM_META_KEY -> putSecure("assistant", ownAssist)
                SetupAction.RELEASE_META_KEY -> putSecure("assistant", "")
                SetupAction.RUN_PROVISION -> runCatching {
                    val cn = provisionComponent() ?: return@runCatching false
                    (activity ?: context).startActivity(Intent(Intent.ACTION_MAIN).setComponent(cn).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    true
                }.getOrDefault(false)
                SetupAction.MARK_PROVISIONED ->
                    putGlobal(Settings.Global.DEVICE_PROVISIONED, "1") && putSecure("user_setup_complete", "1")
                SetupAction.SET_WALLPAPER -> setExperienceWallpaper().also { if (it) store.wallpaperDone = true }
                SetupAction.PIN_DEFAULTS -> pinDefaults()
            }
            if (ok) done += action
        }
        // Once every freeform switch is on (written now or already set), never write them again.
        if (grants.writeSecureSettings && !store.windowSetupDone && plan.filter { it in windowActions }.all { it in done }) {
            store.windowSetupDone = true
        }
        applyAccent(grants)
        return done
    }

    /**
     * Pins the default apps once the app list has loaded (retried when it loads, see DesktopServices),
     * then adds Experience Updater once to a desktop that the 1.0 shell set up (see [addUpdaterOnce]).
     */
    fun pinDefaults(): Boolean {
        val list: List<AppInfo> = apps.apps.value
        if (list.isEmpty()) return store.defaultsDone
        if (!store.defaultsDone) {
            val browser = apps.browserPackage()
            if (store.taskbarPins.value.isEmpty()) store.setTaskbarPins(DefaultApps.taskbar(list, browser))
            if (store.desktopIcons.value.isEmpty()) store.setDesktopIcons(DefaultApps.desktop(list, browser))
            if (store.startPins.value.isEmpty()) store.setStartPins(DefaultApps.start(list, browser))
            store.defaultsDone = true
        }
        addUpdaterOnce(list)
        return true
    }

    /**
     * Shell 1.0.1: an upgrade from Experience Desktop OS 1.0 keeps the 1.0 desktop, whose pins were
     * set before Experience Updater was preinstalled. Once (own flag), it is appended to the desktop
     * icons and the Start pins if it is not there; a new installation already has it from the defaults.
     * If the user removes it later, it stays removed.
     */
    private fun addUpdaterOnce(list: List<AppInfo>) {
        if (store.updaterPinDone) return
        val desktop = DefaultApps.withUpdater(store.desktopIcons.value, list)
        if (desktop != store.desktopIcons.value) store.setDesktopIcons(desktop)
        val start = DefaultApps.withUpdater(store.startPins.value, list)
        if (start != store.startPins.value) store.setStartPins(start)
        store.updaterPinDone = true
    }

    /**
     * Shares the chosen accent with the Experience apps (core-design reads Settings.Secure
     * experience_theme_seed); a no-op without WRITE_SECURE_SETTINGS.
     */
    fun applyAccent(grants: Grants) {
        if (!grants.writeSecureSettings) return
        val want = store.settings.value.accentSeed?.toLong()?.and(0xFFFFFFFFL)?.toString()
        if (secure(ExperienceThemeSettings.KEY_SEED) != want) putSecure(ExperienceThemeSettings.KEY_SEED, want)
    }

    /** Draws the Experience wallpaper at the display size (max 4K) and sets it (system + lock). */
    suspend fun setExperienceWallpaper(): Boolean = withContext(Dispatchers.Default) {
        try {
            val (w, h) = displaySize(context)
            val size = WallpaperRenderer.targetSize(w, h)
            val px = WallpaperRenderer.render(size.width, size.height)
            val bmp = Bitmap.createBitmap(px, size.width, size.height, Bitmap.Config.ARGB_8888)
            val wpm = WallpaperManager.getInstance(context)
            if (!wpm.isWallpaperSupported || !wpm.isSetWallpaperAllowed) return@withContext false
            wpm.setBitmap(bmp, null, true, WallpaperManager.FLAG_SYSTEM or WallpaperManager.FLAG_LOCK)
            true
        } catch (e: Exception) {
            Log.w(TAG, "wallpaper: $e")
            false
        }
    }

    private companion object { const val TAG = "ExperienceDesktop" }
}
