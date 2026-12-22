package com.experience.desktopos.system

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.LauncherActivityInfo
import android.content.pm.LauncherApps
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.drawable.BitmapDrawable
import android.graphics.drawable.Drawable
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.os.Process
import android.os.UserHandle
import android.os.UserManager
import android.provider.AlarmClock
import android.util.Log
import android.util.LruCache
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import com.experience.desktopos.model.AppId
import com.experience.desktopos.model.AppInfo
import com.experience.desktopos.ui.IconSource
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Launchable apps of every profile (LauncherApps), their labels and icons. Refreshed when packages
 * change. Never throws: a profile or icon that cannot be read is skipped.
 */
class AppRepository(private val context: Context, private val scope: CoroutineScope) : IconSource {
    private val launcherApps = context.getSystemService(LauncherApps::class.java)
    private val userManager = context.getSystemService(UserManager::class.java)
    private val pm = context.packageManager

    private val _apps = MutableStateFlow<List<AppInfo>>(emptyList())
    val apps: StateFlow<List<AppInfo>> = _apps.asStateFlow()

    private val infos = HashMap<AppId, LauncherActivityInfo>()
    private val icons = LruCache<String, ImageBitmap>(256)
    private val iconPx = (context.resources.displayMetrics.density * 96).toInt().coerceIn(96, 288)

    private val callback = object : LauncherApps.Callback() {
        override fun onPackageRemoved(packageName: String, user: UserHandle) = changed(packageName)
        override fun onPackageAdded(packageName: String, user: UserHandle) = changed(packageName)
        override fun onPackageChanged(packageName: String, user: UserHandle) = changed(packageName)
        override fun onPackagesAvailable(packageNames: Array<out String>, user: UserHandle, replacing: Boolean) = changed(null)
        override fun onPackagesUnavailable(packageNames: Array<out String>, user: UserHandle, replacing: Boolean) = changed(null)
    }

    init {
        runCatching { launcherApps?.registerCallback(callback, Handler(Looper.getMainLooper())) }
        refresh()
    }

    private fun changed(packageName: String?) {
        if (packageName != null) icons.snapshot().keys.filter { it.startsWith("$packageName/") }.forEach { icons.remove(it) }
        else icons.evictAll()
        refresh()
    }

    fun refresh() {
        scope.launch {
            val list = withContext(Dispatchers.IO) { load() }
            _apps.value = list
        }
    }

    private fun serialOf(user: UserHandle): Long = runCatching { userManager?.getSerialNumberForUser(user) ?: 0L }.getOrDefault(0L)

    private fun load(): List<AppInfo> {
        val la = launcherApps ?: return emptyList()
        val me = Process.myUserHandle()
        val profiles = runCatching { la.profiles }.getOrDefault(listOf(me))
        val out = ArrayList<AppInfo>()
        val found = HashMap<AppId, LauncherActivityInfo>()
        for (user in profiles) {
            val serial = serialOf(user)
            val list = try { la.getActivityList(null, user) } catch (e: Exception) { Log.w("ExperienceDesktop", "profile $user: $e"); emptyList() }
            for (info in list) {
                val cn = info.componentName
                if (cn.packageName == context.packageName) continue // the shell lists its settings separately
                val id = AppId(cn.packageName, cn.className, serial)
                found[id] = info
                val flags = info.applicationInfo.flags
                out += AppInfo(
                    id = id,
                    label = info.label?.toString()?.takeIf { it.isNotBlank() } ?: cn.packageName,
                    isSystem = flags and ApplicationInfo.FLAG_SYSTEM != 0,
                    isWork = user != me,
                )
            }
        }
        synchronized(infos) { infos.clear(); infos.putAll(found) }
        return out
    }

    fun info(id: AppId): LauncherActivityInfo? = synchronized(infos) { infos[id] }

    fun app(id: AppId): AppInfo? = _apps.value.firstOrNull { it.id == id }

    /** The user handle of [id]'s profile (the owner when unknown). */
    fun userOf(id: AppId): UserHandle = info(id)?.user ?: Process.myUserHandle()

    /** Label for a package: its launcher entry, else the application label, else the package name. */
    fun labelOf(id: AppId?, packageName: String): String {
        id?.let { app(it) }?.let { return it.label }
        _apps.value.firstOrNull { it.id.packageName == packageName }?.let { return it.label }
        return runCatching { pm.getApplicationLabel(pm.getApplicationInfo(packageName, 0)).toString() }.getOrDefault(packageName)
    }

    /** The launcher activity of [packageName] in the owner profile, if any. */
    fun launcherFor(packageName: String): AppId? =
        _apps.value.filter { it.id.packageName == packageName && !it.isWork }.minByOrNull { it.id.className }?.id

    /**
     * HOME activities of other apps (other desktops; their tasks are not app windows), flattened as
     * "package/class" (an alias is listed under both its own and its target's name).
     */
    fun homeActivities(): Set<String> = runCatching {
        pm.queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME), PackageManager.MATCH_ALL)
            .flatMap { r ->
                val a = r.activityInfo
                listOfNotNull("${a.packageName}/${a.name}", a.targetActivity?.let { "${a.packageName}/$it" })
            }
            .filterNot { it.startsWith("${context.packageName}/") }
            .toSet()
    }.getOrDefault(emptySet())

    /**
     * Apps the taskbar never force-stops: force stop cancels an app's alarms and jobs and keeps it
     * from receiving broadcasts until it is opened again. These are the clock apps (they handle
     * ACTION_SET_ALARM / ACTION_SHOW_ALARMS), the calendar apps (CATEGORY_APP_CALENDAR) and every app
     * that holds SCHEDULE_EXACT_ALARM or USE_EXACT_ALARM. Call off the main thread.
     */
    fun protectedPackages(): Set<String> {
        val out = HashSet<String>()
        fun activities(intent: Intent) = runCatching {
            pm.queryIntentActivities(intent, PackageManager.MATCH_ALL).map { it.activityInfo.packageName }
        }.getOrDefault(emptyList())
        out += activities(Intent(AlarmClock.ACTION_SET_ALARM))
        out += activities(Intent(AlarmClock.ACTION_SHOW_ALARMS))
        out += activities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_APP_CALENDAR))
        out += runCatching {
            pm.getPackagesHoldingPermissions(arrayOf(PERM_SCHEDULE_EXACT_ALARM, PERM_USE_EXACT_ALARM), 0).map { it.packageName }
        }.getOrDefault(emptyList())
        return out
    }

    /** The package that opens https links (the default browser), if any. */
    fun browserPackage(): String? = runCatching {
        pm.resolveActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://example.org")), PackageManager.MATCH_DEFAULT_ONLY)
            ?.activityInfo?.packageName?.takeIf { it != "android" }
    }.getOrNull()

    // --- icons -----------------------------------------------------------------------------

    private fun key(id: AppId?, packageName: String) = "$packageName/${id?.className ?: ""}#${id?.userSerial ?: 0}"

    override fun peek(id: AppId?, packageName: String): ImageBitmap? = icons.get(key(id, packageName))

    override suspend fun load(id: AppId?, packageName: String): ImageBitmap? {
        val k = key(id, packageName)
        icons.get(k)?.let { return it }
        val bmp = withContext(Dispatchers.IO) {
            val drawable: Drawable? = runCatching {
                id?.let { info(it) }?.getBadgedIcon(0)
                    ?: id?.let { pm.getActivityIcon(ComponentName(it.packageName, it.className)) }
                    ?: pm.getApplicationIcon(packageName)
            }.getOrNull()
            drawable?.let { toBitmap(it) }
        } ?: return null
        val image = bmp.asImageBitmap()
        icons.put(k, image)
        return image
    }

    private fun toBitmap(d: Drawable): Bitmap {
        if (d is BitmapDrawable && d.bitmap != null && d.bitmap.width >= iconPx) return d.bitmap
        val b = Bitmap.createBitmap(iconPx, iconPx, Bitmap.Config.ARGB_8888)
        val c = Canvas(b)
        d.setBounds(0, 0, iconPx, iconPx)
        d.draw(c)
        return b
    }

    private companion object {
        const val PERM_SCHEDULE_EXACT_ALARM = "android.permission.SCHEDULE_EXACT_ALARM"
        const val PERM_USE_EXACT_ALARM = "android.permission.USE_EXACT_ALARM"
    }
}
