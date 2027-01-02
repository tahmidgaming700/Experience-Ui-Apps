package com.experience.faceunlock

import android.content.Context
import android.content.SharedPreferences

/**
 * Non-sensitive user toggles for EarthOS Face Unlock (plain SharedPreferences; the face template
 * itself lives encrypted in [com.experience.faceunlock.store.SecureTemplateStore]).
 */
class FacePrefs(context: Context) {
    private val p: SharedPreferences =
        context.applicationContext.getSharedPreferences("faceunlock", Context.MODE_PRIVATE)

    /** Master switch: when off, the screen-on watcher never runs a scan. */
    var enabled: Boolean
        get() = p.getBoolean(KEY_ENABLED, false)
        set(v) { p.edit().putBoolean(KEY_ENABLED, v).apply() }

    /**
     * Best-effort liveness: require both eyes open (ML Kit eye-open probability) before accepting a
     * frame, so a closed-eye/sleeping face or a held-up photo of a closed-eye shot is less likely to
     * pass. Still NOT real anti-spoofing — a clear open-eyed photo can fool it.
     */
    var requireEyesOpen: Boolean
        get() = p.getBoolean(KEY_EYES_OPEN, true)
        set(v) { p.edit().putBoolean(KEY_EYES_OPEN, v).apply() }

    /**
     * Auto (scan as soon as the screen turns on at the lock screen) vs tap-to-scan (only scan when
     * the user taps the face button on the lock screen notification / tile).
     */
    var autoScan: Boolean
        get() = p.getBoolean(KEY_AUTO_SCAN, true)
        set(v) { p.edit().putBoolean(KEY_AUTO_SCAN, v).apply() }

    private companion object {
        const val KEY_ENABLED = "enabled"
        const val KEY_EYES_OPEN = "require_eyes_open"
        const val KEY_AUTO_SCAN = "auto_scan"
    }
}
