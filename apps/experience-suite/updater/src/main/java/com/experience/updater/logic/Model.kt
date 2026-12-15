package com.experience.updater.logic

/** The OS line the updater offers builds from. Persisted by [key]. */
enum class Source(val key: String, val title: String) {
    /** The owner's Pixel Experience line: pixel-experience-jkm-lx2.json (schema 2). */
    PixelExperience("pe", "Pixel Experience"),

    /** Experience UI for the JKM-LX2: experience-ui-<11|12>-jkm-lx2.json (schema 1). */
    ExperienceUi("eui", "Experience UI");

    companion object {
        /** The stored source, or [default] when none is stored (the app picks it from the running system). */
        fun of(key: String?, default: Source = PixelExperience): Source = entries.firstOrNull { it.key == key } ?: default
    }
}

/** What a build does to /data when it is installed. */
enum class DataPolicy(val key: String) {
    Keep("keep"),
    Erase("erase");

    companion object {
        fun of(key: String): DataPolicy? = entries.firstOrNull { it.key == key }
    }
}

/**
 * One installable OS build (a TWRP zip), from either manifest schema.
 *
 * [buildNumber] sorts lexically within a line (EXP2.0.0.<ts>.userdebug, PE13.<ts>, ...).
 */
data class OsBuild(
    val source: Source,
    val channel: String,
    /** Shown name, e.g. "Pixel Experience 13" or "Experience UI 2.0". */
    val label: String,
    val androidVersion: String,
    val sdk: Int,
    val buildNumber: String,
    val date: String,
    /** HTTPS URL of the TWRP zip. */
    val url: String,
    val size: Long,
    /** Lower-case hex SHA-256 of the zip. */
    val sha256: String,
    val changelog: String,
    val bootTested: Boolean,
    val data: DataPolicy,
    /** API levels this build may be installed from; null = no restriction (schema 1). */
    val fromSdk: List<Int>?,
    /** True for an Experience UI build (has the Experience apps and ro.experience.* props). */
    val experienceUi: Boolean,
    /** Extra recovery steps from the manifest ("extra_flash"), shown with the install steps. */
    val extraFlash: List<String> = emptyList(),
    /**
     * ro.system.build.date.utc of the system image this build installs (schema 2, optional).
     * Lets the updater recognise the installed build even without its own records.
     */
    val systemBuildDateUtc: Long? = null,
    /**
     * The zip erases the phone by itself (schema 2 "self_erasing", or the personal pure Pixel
     * Experience build of schema 1): the steps show no separate Factory data reset.
     */
    val selfErasing: Boolean = false,
    /** False when the build must not be offered to a phone running Experience UI (schema 2 "requires.experience_ui": false). */
    val allowFromExperienceUi: Boolean = true,
) {
    /** File name of the download (last URL path segment). */
    val fileName: String get() = url.substringBefore('?').substringAfterLast('/')
}

/** A parsed manifest of either schema, flattened to builds (each knows its channel). */
data class Manifest(val schema: Int, val source: Source, val product: String, val builds: List<OsBuild>) {
    fun channel(name: String): List<OsBuild> = builds.filter { it.channel == name }
}

class ManifestException(message: String) : Exception(message)

object Channels {
    const val STABLE = "stable"
    const val BETA = "beta"
    val ALL = listOf(STABLE, BETA)
    fun of(beta: Boolean): String = if (beta) BETA else STABLE
}

/** Hex encoding of a digest. */
fun ByteArray.toHex(): String = joinToString("") { "%02x".format(it) }
