package com.experience.desktopkit.system

import android.annotation.SuppressLint
import android.app.WallpaperManager
import android.content.Context
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.provider.Settings
import android.view.WindowManager
import com.experience.desktopkit.logic.DeviceName
import com.experience.desktopkit.logic.ResetOutcome
import com.experience.desktopkit.logic.RootGrant
import com.experience.desktopkit.logic.SettingSlot
import com.experience.desktopkit.logic.Snapshot
import com.experience.desktopkit.logic.SnapshotStore
import com.experience.desktopkit.logic.ThemeOverlay
import com.experience.desktopkit.logic.TrackedSetting
import com.experience.desktopkit.logic.WallpaperRenderer
import com.experience.desktopkit.logic.WallpaperReset

/**
 * Everything Desktop Kit changes on the system, and nothing else: one Settings.Secure key (accent),
 * one Settings.Global key (device name) and the wallpaper. No system property, no identity value.
 */
class DesktopKit(context: Context, private val clock: () -> Long = System::currentTimeMillis) {
    private val app = context.applicationContext
    private val resolver = app.contentResolver
    private val prefs: SharedPreferences = app.getSharedPreferences("desktopkit", Context.MODE_PRIVATE)

    fun canWriteSecureSettings(): Boolean =
        app.checkSelfPermission(RootGrant.PERMISSION) == PackageManager.PERMISSION_GRANTED

    // ---- Accent ---------------------------------------------------------------------------

    private val themeSlot = object : SettingSlot {
        override fun read(): String? = Settings.Secure.getString(resolver, ThemeOverlay.SETTING)
        override fun write(value: String?) {
            check(Settings.Secure.putString(resolver, ThemeOverlay.SETTING, value)) { "The system did not save the accent." }
        }
    }

    val theme = TrackedSetting(themeSlot, PrefsSnapshotStore(prefs, "theme")) { current ->
        if (ThemeOverlay.carriesExperienceAccent(current)) ThemeOverlay.strip(current, clock()) else null
    }

    /** The preset accent seed currently set (ours or another), or null (wallpaper colours). */
    fun currentAccentSeed(): Int? = ThemeOverlay.presetSeed(runCatching { themeSlot.read() }.getOrNull())

    fun applyAccent(seed: Int) {
        theme.apply { current -> ThemeOverlay.applyPreset(current, seed, clock()) }
    }

    // ---- Device name ----------------------------------------------------------------------

    private val nameSlot = object : SettingSlot {
        override fun read(): String? = Settings.Global.getString(resolver, Settings.Global.DEVICE_NAME)
        override fun write(value: String?) {
            check(Settings.Global.putString(resolver, Settings.Global.DEVICE_NAME, value)) { "The system did not save the device name." }
        }
    }

    val deviceName = TrackedSetting(nameSlot, PrefsSnapshotStore(prefs, "device_name"))

    fun currentDeviceName(): String? = runCatching { nameSlot.read() }.getOrNull()

    fun applyDeviceName(valid: DeviceName.Result.Valid) {
        deviceName.apply { valid.name }
    }

    // ---- Wallpaper ------------------------------------------------------------------------

    /** The display's full size in pixels (WindowMetrics), as rendered: capped at 3840x2160. */
    fun wallpaperSize(): WallpaperRenderer.Size {
        val bounds = app.getSystemService(WindowManager::class.java).maximumWindowMetrics.bounds
        return WallpaperRenderer.targetSize(bounds.width().coerceAtLeast(1), bounds.height().coerceAtLeast(1))
    }

    fun renderWallpaper(size: WallpaperRenderer.Size): Bitmap =
        Bitmap.createBitmap(WallpaperRenderer.render(size.width, size.height), size.width, size.height, Bitmap.Config.ARGB_8888)

    private val wallpapers: WallpaperManager get() = WallpaperManager.getInstance(app)

    fun wallpaperAllowed(): Boolean = wallpapers.isWallpaperSupported && wallpapers.isSetWallpaperAllowed

    /** Sets [bitmap] as home and lock wallpaper (blocking). */
    fun applyWallpaper(bitmap: Bitmap) {
        val wm = wallpapers
        wm.setBitmap(bitmap, null, true, WallpaperManager.FLAG_SYSTEM or WallpaperManager.FLAG_LOCK)
        val ids = currentWallpaperIds() ?: WallpaperReset.Ids(-1, -1)
        prefs.edit().putInt(KEY_WP_SYSTEM, ids.system).putInt(KEY_WP_LOCK, ids.lock).putBoolean(KEY_WP_SET, true).apply()
    }

    private fun currentWallpaperIds(): WallpaperReset.Ids? = runCatching {
        WallpaperReset.Ids(wallpapers.getWallpaperId(WallpaperManager.FLAG_SYSTEM), wallpapers.getWallpaperId(WallpaperManager.FLAG_LOCK))
    }.getOrNull()

    private fun recordedWallpaperIds(): WallpaperReset.Ids? =
        if (prefs.getBoolean(KEY_WP_SET, false)) WallpaperReset.Ids(prefs.getInt(KEY_WP_SYSTEM, -1), prefs.getInt(KEY_WP_LOCK, -1)) else null

    fun wallpaperWasSet(): Boolean = prefs.getBoolean(KEY_WP_SET, false)

    /** Clears Desktop Kit's wallpaper (system default comes back); returns whether anything was cleared. */
    fun resetWallpaper(): Boolean {
        val recorded = recordedWallpaperIds()
        // Recorded ids of -1 (not readable when set): clear both as Reset promises. Otherwise
        // WallpaperReset.plan clears only what still shows our wallpaper (a lock screen sharing
        // it is cleared together with home in one call, see WallpaperReset).
        val plan = if (recorded != null && recorded.system < 0 && recorded.lock < 0) {
            WallpaperReset.Plan(clearSystem = true, clearLock = true)
        } else {
            WallpaperReset.plan(recorded, currentWallpaperIds())
        }
        val wm = wallpapers
        when {
            plan.clearSystem && plan.clearLock -> wm.clear(WallpaperManager.FLAG_SYSTEM or WallpaperManager.FLAG_LOCK)
            plan.clearSystem -> wm.clear(WallpaperManager.FLAG_SYSTEM)
            plan.clearLock -> wm.clear(WallpaperManager.FLAG_LOCK)
        }
        prefs.edit().remove(KEY_WP_SET).remove(KEY_WP_SYSTEM).remove(KEY_WP_LOCK).apply()
        return plan.any
    }

    // ---- Reset ----------------------------------------------------------------------------

    data class ResetReport(val theme: ResetOutcome?, val deviceName: ResetOutcome?, val wallpaperCleared: Boolean, val error: String?)

    /** Resets everything Desktop Kit changed. Settings need WRITE_SECURE_SETTINGS; the wallpaper does not. */
    fun resetAll(): ResetReport {
        var error: String? = null
        val canWrite = canWriteSecureSettings()
        val t = if (canWrite) runCatching { theme.reset() }.onFailure { error = it.message }.getOrNull() else null
        val n = if (canWrite) runCatching { deviceName.reset() }.onFailure { error = it.message }.getOrNull() else null
        val w = runCatching { resetWallpaper() }.onFailure { error = it.message }.getOrDefault(false)
        if (!canWrite && (theme.hasChangeSafe() || deviceName.hasChangeSafe())) {
            error = "Accent and device name need the WRITE_SECURE_SETTINGS permission to be reset."
        }
        return ResetReport(t, n, w, error)
    }

    private fun TrackedSetting.hasChangeSafe() = runCatching { hasChange() }.getOrDefault(false)

    private companion object {
        const val KEY_WP_SET = "wallpaper_set"
        const val KEY_WP_SYSTEM = "wallpaper_id_system"
        const val KEY_WP_LOCK = "wallpaper_id_lock"
    }
}

/** A [Snapshot] in SharedPreferences under "<name>_*" (previous may be null: the key was absent). */
class PrefsSnapshotStore(private val prefs: SharedPreferences, private val name: String) : SnapshotStore {
    override fun load(): Snapshot? {
        if (!prefs.getBoolean("${name}_saved", false)) return null
        val written = prefs.getString("${name}_written", null) ?: return null
        return Snapshot(prefs.getString("${name}_previous", null), written)
    }

    // commit(), not apply(): TrackedSetting saves the snapshot BEFORE it changes the setting, so
    // the saved value must be on disk first (this runs off the main thread), or a crash could lose
    // what Reset restores. A failed commit throws, so the setting is then not changed.
    @SuppressLint("ApplySharedPref")
    override fun save(snapshot: Snapshot?) {
        val e = prefs.edit()
        if (snapshot == null) {
            e.remove("${name}_saved").remove("${name}_previous").remove("${name}_written")
        } else {
            e.putBoolean("${name}_saved", true).putString("${name}_previous", snapshot.previous).putString("${name}_written", snapshot.written)
        }
        check(e.commit()) { "Could not save Desktop Kit's record of the previous value." }
    }
}
