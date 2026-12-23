package com.experience.desktopos.model

import java.text.Normalizer
import java.util.Locale

/**
 * A launchable app (one launcher activity of one user profile). [userSerial] is the
 * UserManager serial number of the profile (0 for the owner on a PC), so pins survive reboots.
 */
data class AppId(val packageName: String, val className: String, val userSerial: Long = 0L) {
    /** Stable text form "package/class#serial", used in preferences. */
    fun encode(): String = "$packageName/$className#$userSerial"

    companion object {
        fun decode(text: String): AppId? {
            val slash = text.indexOf('/')
            if (slash <= 0) return null
            val hash = text.lastIndexOf('#')
            val end = if (hash > slash) hash else text.length
            val pkg = text.substring(0, slash)
            val cls = text.substring(slash + 1, end)
            if (cls.isEmpty() || pkg.any { it.isWhitespace() } || cls.any { it.isWhitespace() }) return null
            val serial = if (hash > slash) text.substring(hash + 1).toLongOrNull() ?: return null else 0L
            return AppId(pkg, cls, serial)
        }
    }
}

/** An app as the shell shows it. */
data class AppInfo(
    val id: AppId,
    val label: String,
    val isSystem: Boolean = false,
    val isWork: Boolean = false,
)

/** Text folding for search and sorting: lower case, accents removed, trimmed. */
internal fun fold(text: String): String =
    Normalizer.normalize(text, Normalizer.Form.NFD)
        .replace(Regex("\\p{M}+"), "")
        .lowercase(Locale.ROOT)
        .trim()

/** Ordered, duplicate-free lists of apps: taskbar pins, Start pins, desktop icons. */
object PinnedList {
    /** Adds [id] at [index] (end by default). Already pinned: unchanged. */
    fun pin(list: List<AppId>, id: AppId, index: Int = list.size): List<AppId> {
        if (id in list) return list
        val out = list.toMutableList()
        out.add(index.coerceIn(0, out.size), id)
        return out
    }

    fun unpin(list: List<AppId>, id: AppId): List<AppId> = list.filter { it != id }

    /** Moves [id] to [index] (clamped); not in the list: unchanged. */
    fun move(list: List<AppId>, id: AppId, index: Int): List<AppId> {
        if (id !in list) return list
        val out = list.filter { it != id }.toMutableList()
        out.add(index.coerceIn(0, out.size), id)
        return out
    }

    /** Drops apps that are no longer installed (when the installed set is known). */
    fun prune(list: List<AppId>, installed: Set<AppId>): List<AppId> =
        if (installed.isEmpty()) list else list.filter { it in installed }

    fun encode(list: List<AppId>): String = list.joinToString("\n") { it.encode() }

    /** Decodes [encode]'s text; unreadable lines and duplicates are dropped. */
    fun decode(text: String?): List<AppId> =
        text.orEmpty().lineSequence().mapNotNull { AppId.decode(it.trim()) }.distinct().toList()
}

/** Start menu search: ranks apps by how well their name (or package) matches the query. */
object AppSearch {
    private const val EXACT = 1000
    private const val PREFIX = 800
    private const val WORD_PREFIX = 600
    private const val INITIALS = 400
    private const val CONTAINS = 300
    private const val PACKAGE = 100

    /** Score of [app] for [query]; 0 = no match. A blank query matches everything with 1. */
    fun score(app: AppInfo, query: String): Int {
        val q = fold(query)
        if (q.isEmpty()) return 1
        val label = fold(app.label)
        val words = label.split(Regex("[^\\p{L}\\p{N}]+")).filter { it.isNotEmpty() }
        return when {
            label == q -> EXACT
            label.startsWith(q) -> PREFIX
            words.any { it.startsWith(q) } -> WORD_PREFIX
            q.length >= 2 && words.size >= q.length && words.joinToString("") { it.take(1) }.startsWith(q) -> INITIALS
            label.contains(q) -> CONTAINS
            fold(app.id.packageName).contains(q) -> PACKAGE
            else -> 0
        }
    }

    /** Matching apps, best first, then alphabetically. */
    fun search(apps: List<AppInfo>, query: String): List<AppInfo> =
        apps.map { it to score(it, query) }
            .filter { it.second > 0 }
            .sortedWith(compareByDescending<Pair<AppInfo, Int>> { it.second }.thenBy { fold(it.first.label) }.thenBy { it.first.id.encode() })
            .map { it.first }
}

/** The alphabetical "All apps" list: sections A-Z, with "#" for names that start otherwise. */
object AppIndex {
    data class Section(val letter: String, val apps: List<AppInfo>)

    fun letterOf(label: String): String {
        val c = fold(label).firstOrNull() ?: return "#"
        return if (c in 'a'..'z') c.uppercaseChar().toString() else "#"
    }

    fun sorted(apps: List<AppInfo>): List<AppInfo> =
        apps.sortedWith(compareBy<AppInfo> { fold(it.label) }.thenBy { it.id.encode() })

    /** Sections in order: "#" first, then A to Z; each sorted by name. */
    fun sections(apps: List<AppInfo>): List<Section> =
        sorted(apps).groupBy { letterOf(it.label) }
            .toSortedMap(compareBy { if (it == "#") "" else it })
            .map { (letter, list) -> Section(letter, list) }
}

/**
 * First-run pins, picked from what is installed. The suite's own apps come first, then the base's
 * equivalents, so the defaults work whichever apps the image ships.
 */
object DefaultApps {
    /** Candidate packages per role, most preferred first. */
    val FILES = listOf("com.experience.files", "com.android.documentsui")
    val BROWSER_FALLBACK = listOf("org.eu.droid_ng.jellyfish", "org.lineageos.jelly", "org.mozilla.fennec_fdroid")
    val SETTINGS = listOf("com.android.settings")
    val NOTES = listOf("com.experience.notes")
    val CALCULATOR = listOf("com.experience.calculator", "yetzio.yetcalc", "com.android.calculator2")
    val CALENDAR = listOf("com.experience.calendar", "org.lineageos.etar", "com.android.calendar")
    val CLOCK = listOf("com.experience.clock", "com.android.deskclock")
    val GALLERY = listOf("com.experience.gallery", "com.android.gallery3d")
    val CONVERTER = listOf("com.experience.converter")

    /** Experience Updater (Desktop OS updates), on the desktop of a new installation. */
    val UPDATER = listOf("com.experience.updater")
    val MUSIC = listOf("player.phonograph.plus", "com.android.music", "org.lineageos.eleven")
    val STORE = listOf("com.machiav3lli.fdroid", "org.fdroid.fdroid")
    val CAMERA = listOf("org.lineageos.aperture", "com.android.camera2")

    private fun first(candidates: List<String>, apps: List<AppInfo>): AppInfo? =
        candidates.firstNotNullOfOrNull { pkg -> apps.filter { it.id.packageName == pkg && !it.isWork }.minByOrNull { it.id.className } }

    private fun pick(roles: List<List<String>>, apps: List<AppInfo>): List<AppId> =
        roles.mapNotNull { first(it, apps)?.id }.distinct()

    /** [browser] is the package that handles https links (the system default browser), if any. */
    private fun browserRole(browser: String?) = listOfNotNull(browser) + BROWSER_FALLBACK

    fun taskbar(apps: List<AppInfo>, browser: String?): List<AppId> =
        pick(listOf(FILES, browserRole(browser), SETTINGS), apps)

    fun desktop(apps: List<AppInfo>, browser: String?): List<AppId> =
        pick(listOf(FILES, browserRole(browser), NOTES, UPDATER, STORE, SETTINGS), apps)

    fun start(apps: List<AppInfo>, browser: String?): List<AppId> =
        pick(listOf(FILES, browserRole(browser), NOTES, CALCULATOR, CALENDAR, CLOCK, GALLERY, CONVERTER, MUSIC, STORE, UPDATER, SETTINGS), apps)

    /**
     * The one-time addition for a desktop set up by the 1.0 shell (kept by an upgrade): [pins] with
     * Experience Updater appended, unless it is already there or not installed.
     */
    fun withUpdater(pins: List<AppId>, apps: List<AppInfo>): List<AppId> =
        first(UPDATER, apps)?.id?.let { PinnedList.pin(pins, it) } ?: pins
}

/** Recently opened apps for the Start menu, newest first, at most [MAX]. */
object RecentApps {
    const val MAX = 6

    fun opened(list: List<AppId>, id: AppId): List<AppId> = (listOf(id) + list.filter { it != id }).take(MAX)
}
