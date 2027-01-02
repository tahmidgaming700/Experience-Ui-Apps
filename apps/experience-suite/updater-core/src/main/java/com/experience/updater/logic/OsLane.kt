package com.experience.updater.logic

/**
 * Which operating-system line the phone front end is showing.
 *
 * [EarthOS] is the Android ROM update lane (the updater's normal behaviour: manifests,
 * TWRP zips, recovery install). [AlturaMobile] is a full Linux (Droidian/Debian) phone OS
 * that replaces Android; it is not an over-the-air update, so that lane downloads the signed
 * set to the card and shows an honest guide (the normal Harmony Recovery flashes it), never a
 * fake OTA offer.
 */
enum class OsLane(val key: String, val display: String) {
    EarthOS("earthos", "EarthOS"),
    AlturaMobile("altura", "Altura OS Mobile");

    /** The word that carries the blue underline accent in the hero wordmark. */
    val accent: String get() = if (this == EarthOS) "OS" else "Mobile"

    companion object {
        fun of(key: String?): OsLane = entries.firstOrNull { it.key == key } ?: EarthOS
    }
}
