package com.experience.updater.logic

/**
 * The updater's own record of what it installed, for pure Pixel Experience (which has no
 * build-number property). Pure; stored in SharedPreferences by the app.
 *
 * When a build has been downloaded and verified (or handed to TWRP), it becomes [Pending] with
 * the API level it installs and the ro.system.build.date.utc of the system it was downloaded on.
 * On a later start, once the system has changed (a different date) to that API level, the
 * pending build is [Confirmed] as installed. A confirmed record only counts on the exact system
 * it was confirmed on (same API level and date), so reflashing anything else drops it and the
 * updater never re-offers the build it just installed.
 */
object InstallRecords {
    data class Pending(val buildNumber: String, val sdk: Int, val fromDateUtc: Long)
    data class Confirmed(val buildNumber: String, val sdk: Int, val dateUtc: Long)
    data class State(val pending: Pending?, val confirmed: Confirmed?)

    fun reconcile(state: State, deviceSdk: Int, deviceDateUtc: Long): State {
        var pending = state.pending
        var confirmed = state.confirmed
        if (pending != null && deviceDateUtc > 0 && deviceDateUtc != pending.fromDateUtc) {
            // The system changed since the download: it is the pending build if the API level fits.
            confirmed = if (deviceSdk == pending.sdk) Confirmed(pending.buildNumber, deviceSdk, deviceDateUtc) else confirmed
            pending = null
        }
        if (confirmed != null && (confirmed.sdk != deviceSdk || confirmed.dateUtc != deviceDateUtc)) confirmed = null
        return State(pending, confirmed)
    }

    /**
     * The installed build number: ro.experience.build.number when the system has it (Experience
     * UI), else the confirmed record.
     */
    fun installedBuild(experienceBuildNumber: String, state: State): String? =
        experienceBuildNumber.trim().ifEmpty { null } ?: state.confirmed?.buildNumber
}
