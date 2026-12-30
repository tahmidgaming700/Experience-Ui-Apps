package com.experience.glide.data

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.LauncherActivityInfo
import android.content.pm.LauncherApps
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PorterDuff
import android.graphics.PorterDuffXfermode
import android.graphics.RectF
import android.graphics.drawable.AdaptiveIconDrawable
import android.graphics.drawable.Drawable
import android.net.Uri
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.os.Process
import android.os.UserHandle
import android.os.UserManager
import android.provider.MediaStore
import android.provider.Settings
import android.provider.Telephony
import android.telecom.TelecomManager
import com.experience.glide.model.AppEntry
import com.experience.glide.model.AppList
import com.experience.glide.model.Dial
import com.experience.glide.model.Favourites

/** Installed apps and their icons. Everything slow runs on one background thread. */
class AppRepository(private val context: Context, private val iconSize: Int) {
    private val launcherApps = context.getSystemService(LauncherApps::class.java)
    private val users = context.getSystemService(UserManager::class.java)
    private val prefs = context.getSharedPreferences("glide", Context.MODE_PRIVATE)
    private val main = Handler(Looper.getMainLooper())
    private val thread = HandlerThread("glide-apps", Process.THREAD_PRIORITY_BACKGROUND).apply { start() }
    private val worker = Handler(thread.looper)

    /** Main thread only. */
    private var infos: Map<String, LauncherActivityInfo> = emptyMap()
    private val icons = HashMap<String, Bitmap>()

    var onApps: (List<AppEntry>) -> Unit = {}
    var onIcon: (String, Bitmap) -> Unit = { _, _ -> }

    private val callback = object : LauncherApps.Callback() {
        override fun onPackageRemoved(packageName: String, user: UserHandle) = refresh(packageName)
        override fun onPackageAdded(packageName: String, user: UserHandle) = refresh(packageName)
        override fun onPackageChanged(packageName: String, user: UserHandle) = refresh(packageName)
        override fun onPackagesAvailable(names: Array<String>, user: UserHandle, replacing: Boolean) = refresh()
        override fun onPackagesUnavailable(names: Array<String>, user: UserHandle, replacing: Boolean) = refresh()
    }

    fun start() {
        launcherApps.registerCallback(callback, main)
        refresh()
    }

    fun stop() {
        launcherApps.unregisterCallback(callback)
        thread.quitSafely()
    }

    private fun refresh(changedPackage: String? = null) {
        if (changedPackage != null) icons.keys.removeAll { infos[it]?.componentName?.packageName == changedPackage }
        worker.post {
            val found = LinkedHashMap<String, LauncherActivityInfo>()
            for (user in launcherApps.profiles) {
                val serial = users.getSerialNumberForUser(user)
                for (info in launcherApps.getActivityList(null, user)) {
                    if (info.componentName.packageName == context.packageName) continue
                    found["${info.componentName.flattenToShortString()}/$serial"] = info
                }
            }
            val apps = AppList.sorted(found.map { (id, info) -> AppEntry(id, info.componentName.packageName, info.label.toString()) })
            main.post {
                infos = found
                icons.keys.retainAll(found.keys)
                onApps(apps)
            }
        }
    }

    fun cachedIcon(id: String): Bitmap? = icons[id]

    /** Loads the missing icons in the given order and reports each through [onIcon]. */
    fun loadIcons(ids: List<String>) {
        for (id in ids) {
            val info = infos[id] ?: continue
            if (id in icons) continue
            worker.post {
                val bitmap = runCatching { render(info.getBadgedIcon(0)) }.getOrNull() ?: return@post
                main.post {
                    if (infos[id] === info) {
                        icons[id] = bitmap
                        onIcon(id, bitmap)
                    }
                }
            }
        }
    }

    /** Frees every icon except [keep] when Android runs short of memory. */
    fun trimIcons(keep: Collection<String>) {
        icons.keys.retainAll(keep.toSet())
    }

    /** Draws an icon at its final size in Glide's leaf shape and moves it to GPU memory. */
    private fun render(icon: Drawable): Bitmap {
        val soft = Bitmap.createBitmap(iconSize, iconSize, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(soft)
        val size = iconSize.toFloat()
        if (icon is AdaptiveIconDrawable) {
            // The layers are 108 units wide and the visible part is the middle 72.
            val bleed = iconSize / 4
            for (layer in listOf(icon.background, icon.foreground)) {
                layer?.setBounds(-bleed, -bleed, iconSize + bleed, iconSize + bleed)
                layer?.draw(canvas)
            }
            val r = size * 0.42f
            val tight = size * 0.14f
            val leaf = Path().apply {
                addRoundRect(RectF(0f, 0f, size, size), floatArrayOf(r, r, r, r, tight, tight, r, r), Path.Direction.CW)
                fillType = Path.FillType.INVERSE_WINDING
            }
            canvas.drawPath(leaf, Paint(Paint.ANTI_ALIAS_FLAG).apply { xfermode = PorterDuffXfermode(PorterDuff.Mode.CLEAR) })
        } else {
            icon.setBounds(0, 0, iconSize, iconSize)
            icon.draw(canvas)
        }
        return soft.copy(Bitmap.Config.HARDWARE, false) ?: soft
    }

    fun launch(id: String): Boolean {
        val info = infos[id] ?: return false
        return runCatching { launcherApps.startMainActivity(info.componentName, info.user, null, null) }.isSuccess
    }

    fun showInfo(id: String) {
        val info = infos[id] ?: return
        runCatching { launcherApps.startAppDetailsActivity(info.componentName, info.user, null, null) }
    }

    fun uninstall(id: String) {
        val info = infos[id] ?: return
        val intent = Intent(Intent.ACTION_DELETE, Uri.fromParts("package", info.componentName.packageName, null))
            .putExtra(Intent.EXTRA_USER, info.user)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        runCatching { context.startActivity(intent) }
    }

    fun favourites(apps: List<AppEntry>): Favourites {
        val saved = prefs.getString(KEY_FAVOURITES, null)
        if (saved != null) return Favourites.decode(saved)
        if (apps.isEmpty()) return Favourites()
        return defaults(apps).also(::saveFavourites)
    }

    fun saveFavourites(value: Favourites) = prefs.edit().putString(KEY_FAVOURITES, value.encode()).apply()

    var leftHand: Boolean
        get() = prefs.getBoolean("left_hand", false)
        set(value) = prefs.edit().putBoolean("left_hand", value).apply()

    var meter: Boolean
        get() = prefs.getBoolean("meter", false)
        set(value) = prefs.edit().putBoolean("meter", value).apply()

    /** The phone's own dialer, messages, browser and so on. */
    private fun defaults(apps: List<AppEntry>): Favourites {
        val pm = context.packageManager
        fun handler(intent: Intent) = intent.resolveActivity(pm)?.let(ComponentName::getPackageName)
        val wanted = listOf(
            runCatching { context.getSystemService(TelecomManager::class.java)?.defaultDialerPackage }.getOrNull(),
            runCatching { Telephony.Sms.getDefaultSmsPackage(context) }.getOrNull(),
            handler(Intent(Intent.ACTION_VIEW, Uri.parse("https://example.com"))),
            handler(Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA)),
            handler(Intent(Intent.ACTION_VIEW).setType("image/*")),
            handler(Intent(Settings.ACTION_SETTINGS)),
        )
        val ids = wanted.mapNotNull { name -> apps.firstOrNull { it.packageName == name }?.id }.distinct()
        return Favourites(ids.ifEmpty { apps.map { it.id } }.take(Dial.CAPACITY))
    }

    private companion object {
        const val KEY_FAVOURITES = "favourites"
    }
}
