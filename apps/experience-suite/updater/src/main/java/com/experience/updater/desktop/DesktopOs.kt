package com.experience.updater.desktop

/**
 * Experience Desktop OS mode. The image (scripts/desktopos/remaster.sh) appends
 * ro.experience.desktop.version (e.g. "1.0.1") and ro.experience.desktop.base (the base's label) to
 * /system/build.prop. When the version property is set the updater runs in Desktop OS mode: it
 * checks GitHub releases experience-desktop-os-<version> instead of the phone manifests, never
 * offers phone images or recovery steps, and never changes the running system. Pure; unit-tested.
 */
object DesktopOs {
    const val VERSION_PROP = "ro.experience.desktop.version"
    const val BASE_PROP = "ro.experience.desktop.base"
    const val PRODUCT = "Experience Desktop OS"

    /**
     * The running Desktop OS, or null on anything else (a phone). [prop] reads a system property
     * and returns "" when it is unset or unreadable (as SystemInfo.prop does).
     */
    fun detect(prop: (String) -> String): DesktopSystem? {
        val raw = runCatching { prop(VERSION_PROP) }.getOrDefault("").trim()
        if (raw.isEmpty()) return null
        val base = runCatching { prop(BASE_PROP) }.getOrDefault("").trim()
        return DesktopSystem(raw, DesktopVersion.parse(raw), base)
    }
}

/** [versionText] as the property says it; [version] is null when it is not a plain dotted number. */
data class DesktopSystem(val versionText: String, val version: DesktopVersion?, val base: String)

/**
 * A Desktop OS version: dotted numbers, compared numerically, so 1.0 < 1.0.1 < 1.1 < 2.0 < 10.0.
 * Missing parts count as 0 (1.0 equals 1.0.0). At most four parts of at most six digits each.
 */
class DesktopVersion private constructor(val parts: List<Int>, private val text: String) : Comparable<DesktopVersion> {
    override fun compareTo(other: DesktopVersion): Int {
        for (i in 0 until maxOf(parts.size, other.parts.size)) {
            val c = parts.getOrElse(i) { 0 }.compareTo(other.parts.getOrElse(i) { 0 })
            if (c != 0) return c
        }
        return 0
    }

    override fun equals(other: Any?): Boolean = other is DesktopVersion && compareTo(other) == 0
    override fun hashCode(): Int = parts.dropLastWhile { it == 0 }.hashCode()
    override fun toString(): String = text

    companion object {
        private val PATTERN = Regex("^\\d{1,6}(\\.\\d{1,6}){0,3}$")

        fun parse(s: String?): DesktopVersion? {
            val t = s?.trim() ?: return null
            if (!PATTERN.matches(t)) return null
            return DesktopVersion(t.split('.').map { it.toInt() }, t)
        }
    }
}
