package com.experience.setupwizard.model

/** The Google Services Framework Android ID, as read from content://com.google.android.gsf.gservices. */
sealed interface GsfId {
    /** [decimal] is what Google's registration form asks for; [hex] is the same ID in hex. */
    data class Available(val decimal: String, val hex: String) : GsfId
    /** GSF hasn't checked in yet, isn't there, or refused the read. */
    data object Unavailable : GsfId
}

/**
 * A short, optional hint on the Google step for "This device isn't Play Protect certified":
 * shows the device's GSF Android ID (to register at google.com/android/uncertified) and
 * points to Settings > Play Protect certification. It never blocks or delays setup.
 */
object PlayProtectHint {
    const val GSF_PACKAGE = "com.google.android.gsf"
    const val GSERVICES_URI = "content://com.google.android.gsf.gservices"
    const val GSERVICES_KEY = "android_id"
    const val TITLE = "If Google says this device isn't Play Protect certified"
    /** Play Store can't be opened during setup, so this doesn't ask for that (unlike Settings). */
    const val NOT_AVAILABLE_YET =
        "Not available yet: Google assigns this ID after the device first goes online. " +
            "Retry in a minute, or find it later in Settings > Play Protect certification."
    const val SETTINGS_POINTER =
        "After setup, Settings > Play Protect certification walks you through registering this ID with Google. " +
            "Setup works the same either way."

    /** Shown only where Google apps are (a GApps build); never on Vanilla builds. */
    fun isVisible(services: GoogleServices): Boolean =
        services.playServicesInstalled && services.playServicesEnabled

    /**
     * Parses the provider's "android_id" value: a signed 64-bit decimal. "0", blank and
     * non-numbers mean GSF hasn't checked in yet. Hex is the unsigned 64-bit value.
     */
    fun parseAndroidId(raw: String?): GsfId {
        val text = raw?.trim().orEmpty()
        val id = text.toLongOrNull() ?: text.toULongOrNull()?.toLong()
        if (id == null || id == 0L) return GsfId.Unavailable
        return GsfId.Available(decimal = text.trimStart('+'), hex = java.lang.Long.toHexString(id))
    }
}
