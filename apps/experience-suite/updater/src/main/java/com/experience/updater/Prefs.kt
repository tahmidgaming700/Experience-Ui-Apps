package com.experience.updater

import android.content.Context
import android.content.SharedPreferences
import com.experience.updater.logic.AlturaEdition
import com.experience.updater.logic.InstallRecords
import com.experience.updater.logic.OsLane
import com.experience.updater.logic.Source
import com.experience.updater.system.DeviceInfo
import org.json.JSONObject

/** The updater's choices and records, in SharedPreferences "updater". */
class Prefs(context: Context) {
    private val p: SharedPreferences = context.applicationContext.getSharedPreferences("updater", Context.MODE_PRIVATE)

    /**
     * Update source. Until the user picks one: EarthOS on a phone running EarthOS
     * (its own updates), else Pixel Experience.
     */
    var source: Source
        get() = Source.of(p.getString(KEY_SOURCE, null), if (DeviceInfo.isExperienceUi) Source.ExperienceUi else Source.PixelExperience)
        set(v) { p.edit().putString(KEY_SOURCE, v.key).apply() }

    /** "Beta channel" switch: beta channel of the current source when on, stable when off. */
    var beta: Boolean
        get() = p.getBoolean(KEY_BETA, false)
        set(v) { p.edit().putBoolean(KEY_BETA, v).apply() }

    /** Which OS line the phone front end shows (EarthOS Android ROM, or Altura OS Mobile). */
    var osLane: OsLane
        get() = OsLane.of(p.getString(KEY_OS_LANE, null))
        set(v) { p.edit().putString(KEY_OS_LANE, v.key).apply() }

    /** The Altura Mobile shell the Altura lane shows (Phosh or Plasma Mobile). */
    var alturaEdition: AlturaEdition
        get() = AlturaEdition.of(p.getString(KEY_ALTURA_EDITION, null))
        set(v) { p.edit().putString(KEY_ALTURA_EDITION, v.key).apply() }

    /** Local beta enrolment (EarthOS has no server): the tester confirmed an ID on this phone. */
    var betaEnrolled: Boolean
        get() = p.getBoolean(KEY_BETA_ENROLLED, false)
        set(v) { p.edit().putBoolean(KEY_BETA_ENROLLED, v).apply() }

    /** The email the enrolment ID was generated from (kept on the phone only). */
    var betaEmail: String?
        get() = p.getString(KEY_BETA_EMAIL, null)
        set(v) { p.edit().putString(KEY_BETA_EMAIL, v).apply() }

    /** The generated enrolment ID the tester confirmed. */
    var betaId: String?
        get() = p.getString(KEY_BETA_ID, null)
        set(v) { p.edit().putString(KEY_BETA_ID, v).apply() }

    /** Admin mode unlocked on this phone (owner entered a matching admin key). Client-side only. */
    var adminUnlocked: Boolean
        get() = p.getBoolean(KEY_ADMIN_UNLOCKED, false)
        set(v) { p.edit().putBoolean(KEY_ADMIN_UNLOCKED, v).apply() }

    /** The email the admin key was validated against (kept on the phone only). */
    var adminEmail: String?
        get() = p.getString(KEY_ADMIN_EMAIL, null)
        set(v) { p.edit().putString(KEY_ADMIN_EMAIL, v).apply() }

    /**
     * An su/phh-su path the owner forces (Updater → Set su path), e.g. /data/local/tmp/phh-su,
     * or null/blank for auto-detection. Used as-is so the app tries exactly that binary.
     */
    var customSuPath: String?
        get() = p.getString(KEY_CUSTOM_SU, null)?.takeIf { it.isNotBlank() }
        set(v) { p.edit().putString(KEY_CUSTOM_SU, v?.takeIf { it.isNotBlank() }).apply() }

    /**
     * Which privileged mechanism the updater uses for installs / reboot-to-recovery:
     * "auto" (real su first, then Shizuku), "su" (only su/custom path), or "shizuku" (only Shizuku).
     */
    var privilegeMethod: String
        get() = p.getString(KEY_PRIV_METHOD, "auto") ?: "auto"
        set(v) { p.edit().putString(KEY_PRIV_METHOD, v).apply() }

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

    /** EarthOS S Desktop: check for a newer Desktop OS once a day (on by default). */
    var desktopAutoCheck: Boolean
        get() = p.getBoolean(KEY_DESKTOP_AUTO, true)
        set(v) { p.edit().putBoolean(KEY_DESKTOP_AUTO, v).apply() }

    /** EarthOS S Desktop: the newest version already announced in a notification. */
    var desktopNotified: String?
        get() = p.getString(KEY_DESKTOP_NOTIFIED, null)
        set(v) { p.edit().putString(KEY_DESKTOP_NOTIFIED, v).apply() }

    /** EarthOS S Desktop: the current (partial or verified) image download, see DesktopDownloads. */
    var desktopDownload: JSONObject?
        get() = p.getString(KEY_DESKTOP_DOWNLOAD, null)?.let { runCatching { JSONObject(it) }.getOrNull() }
        set(v) { p.edit().putString(KEY_DESKTOP_DOWNLOAD, v?.toString()).commit() }

    private companion object {
        const val KEY_DESKTOP_AUTO = "desktop_auto_check"
        const val KEY_DESKTOP_NOTIFIED = "desktop_notified"
        const val KEY_DESKTOP_DOWNLOAD = "desktop_download"
        const val KEY_SOURCE = "source"
        const val KEY_BETA = "beta"
        const val KEY_OS_LANE = "os_lane"
        const val KEY_ALTURA_EDITION = "altura_edition"
        const val KEY_BETA_ENROLLED = "beta_enrolled"
        const val KEY_BETA_EMAIL = "beta_email"
        const val KEY_BETA_ID = "beta_id"
        const val KEY_ADMIN_UNLOCKED = "admin_unlocked"
        const val KEY_ADMIN_EMAIL = "admin_email"
        const val KEY_CUSTOM_SU = "custom_su_path"
        const val KEY_PRIV_METHOD = "privilege_method"
        const val KEY_PENDING = "pending_install"
        const val KEY_CONFIRMED = "installed_via_updater"
        const val KEY_DOWNLOAD = "download"
    }
}
