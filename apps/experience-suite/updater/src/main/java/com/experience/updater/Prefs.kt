package com.experience.updater

import android.content.Context
import android.content.SharedPreferences
import com.experience.updater.logic.InstallRecords
import com.experience.updater.logic.Source
import com.experience.updater.system.DeviceInfo
import org.json.JSONObject

/** The updater's choices and records, in SharedPreferences "updater". */
class Prefs(context: Context) {
    private val p: SharedPreferences = context.applicationContext.getSharedPreferences("updater", Context.MODE_PRIVATE)

    /**
     * Update source. Until the user picks one: Experience UI on a phone running Experience UI
     * (its own updates), else Pixel Experience.
     */
    var source: Source
        get() = Source.of(p.getString(KEY_SOURCE, null), if (DeviceInfo.isExperienceUi) Source.ExperienceUi else Source.PixelExperience)
        set(v) { p.edit().putString(KEY_SOURCE, v.key).apply() }

    /** "Beta channel" switch: beta channel of the current source when on, stable when off. */
    var beta: Boolean
        get() = p.getBoolean(KEY_BETA, false)
        set(v) { p.edit().putBoolean(KEY_BETA, v).apply() }

    var records: InstallRecords.State
        get() = InstallRecords.State(
            pending = p.getString(KEY_PENDING, null)?.let { s ->
                runCatching { JSONObject(s).let { InstallRecords.Pending(it.getString("build"), it.getInt("sdk"), it.getLong("from_date")) } }.getOrNull()
            },
            confirmed = p.getString(KEY_CONFIRMED, null)?.let { s ->
                runCatching { JSONObject(s).let { InstallRecords.Confirmed(it.getString("build"), it.getInt("sdk"), it.getLong("date")) } }.getOrNull()
            },
        )
        set(v) {
            p.edit()
                .putString(KEY_PENDING, v.pending?.let { JSONObject().put("build", it.buildNumber).put("sdk", it.sdk).put("from_date", it.fromDateUtc).toString() })
                .putString(KEY_CONFIRMED, v.confirmed?.let { JSONObject().put("build", it.buildNumber).put("sdk", it.sdk).put("date", it.dateUtc).toString() })
                .commit()
        }

    /** The current (partial or verified) download, see [com.experience.updater.download.Downloader]. */
    var download: JSONObject?
        get() = p.getString(KEY_DOWNLOAD, null)?.let { runCatching { JSONObject(it) }.getOrNull() }
        set(v) { p.edit().putString(KEY_DOWNLOAD, v?.toString()).commit() }

    /** Experience Desktop OS: check for a newer Desktop OS once a day (on by default). */
    var desktopAutoCheck: Boolean
        get() = p.getBoolean(KEY_DESKTOP_AUTO, true)
        set(v) { p.edit().putBoolean(KEY_DESKTOP_AUTO, v).apply() }

    /** Experience Desktop OS: the newest version already announced in a notification. */
    var desktopNotified: String?
        get() = p.getString(KEY_DESKTOP_NOTIFIED, null)
        set(v) { p.edit().putString(KEY_DESKTOP_NOTIFIED, v).apply() }

    /** Experience Desktop OS: the current (partial or verified) image download, see DesktopDownloads. */
    var desktopDownload: JSONObject?
        get() = p.getString(KEY_DESKTOP_DOWNLOAD, null)?.let { runCatching { JSONObject(it) }.getOrNull() }
        set(v) { p.edit().putString(KEY_DESKTOP_DOWNLOAD, v?.toString()).commit() }

    private companion object {
        const val KEY_DESKTOP_AUTO = "desktop_auto_check"
        const val KEY_DESKTOP_NOTIFIED = "desktop_notified"
        const val KEY_DESKTOP_DOWNLOAD = "desktop_download"
        const val KEY_SOURCE = "source"
        const val KEY_BETA = "beta"
        const val KEY_PENDING = "pending_install"
        const val KEY_CONFIRMED = "installed_via_updater"
        const val KEY_DOWNLOAD = "download"
    }
}
