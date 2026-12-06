package com.experience.tvlauncher.model

/** One launchable app as the TV home shows it. Pure data: no Android types. */
data class TvApp(
    /** Flattened component name of the launch activity ("pkg/.Activity"). */
    val key: String,
    val packageName: String,
    val label: String,
    /** True when the activity is in the LEANBACK_LAUNCHER category. */
    val leanback: Boolean,
    /** System apps cannot be uninstalled from the home screen. */
    val system: Boolean,
) {
    val experience: Boolean get() = packageName.startsWith(EXPERIENCE_PREFIX)

    companion object {
        const val EXPERIENCE_PREFIX = "com.experience."
    }
}

/** The rows of the home screen, top to bottom. */
enum class HomeRow(val id: String, val title: String) {
    FAVOURITES("favourites", "Favourites"),
    EXPERIENCE("experience", "Experience"),
    APPS("apps", "Apps"),
    MORE("more", "More apps"),
}

/** User customisation, persisted by HomePrefs. */
data class HomeCustomization(
    val favourites: List<String> = emptyList(),
    val hidden: Set<String> = emptySet(),
    val hiddenRows: Set<HomeRow> = emptySet(),
    /** Custom order per row (keys); apps not listed follow, alphabetically. */
    val order: Map<HomeRow, List<String>> = emptyMap(),
)

data class RowContent(val row: HomeRow, val apps: List<TvApp>)

/** Builds the rows of the TV home from the installed apps and the customisation. */
object HomeModel {
    /**
     * - Favourites: pinned apps in pin order, hidden when empty.
     * - Experience: com.experience.* apps (except this home).
     * - Apps: other LEANBACK_LAUNCHER apps (banner cards).
     * - More apps: apps with only a phone LAUNCHER activity (icon cards).
     * Hidden apps and hidden rows are left out; empty rows are omitted.
     */
    fun rows(apps: List<TvApp>, c: HomeCustomization, selfPackage: String = "com.experience.tvlauncher"): List<RowContent> {
        val visible = apps.filter { it.packageName != selfPackage && it.key !in c.hidden }
        val byKey = visible.associateBy { it.key }
        val result = mutableListOf<RowContent>()
        fun add(row: HomeRow, list: List<TvApp>) {
            if (row !in c.hiddenRows && list.isNotEmpty()) result += RowContent(row, list)
        }
        add(HomeRow.FAVOURITES, c.favourites.mapNotNull { byKey[it] })
        add(HomeRow.EXPERIENCE, ordered(visible.filter { it.experience }, c.order[HomeRow.EXPERIENCE]))
        add(HomeRow.APPS, ordered(visible.filter { !it.experience && it.leanback }, c.order[HomeRow.APPS]))
        add(HomeRow.MORE, ordered(visible.filter { !it.experience && !it.leanback }, c.order[HomeRow.MORE]))
        return result
    }

    /** [apps] in the [custom] order first, then the rest alphabetically. */
    fun ordered(apps: List<TvApp>, custom: List<String>?): List<TvApp> {
        val rank = custom.orEmpty().withIndex().associate { it.value to it.index }
        return apps.sortedWith(compareBy<TvApp>({ rank[it.key] ?: Int.MAX_VALUE }, { it.label.lowercase() }, { it.key }))
    }

    /**
     * Moves [key] by [delta] positions within [current] (the keys of a row as shown)
     * and returns the new order, or [current] when the move is out of range.
     */
    fun move(current: List<String>, key: String, delta: Int): List<String> {
        val from = current.indexOf(key)
        if (from < 0) return current
        val to = (from + delta).coerceIn(0, current.lastIndex)
        if (to == from) return current
        return current.toMutableList().apply { removeAt(from); add(to, key) }
    }

    /** Adds or removes [key] from the favourites (new favourites go last). */
    fun toggleFavourite(c: HomeCustomization, key: String): HomeCustomization =
        if (key in c.favourites) c.copy(favourites = c.favourites - key) else c.copy(favourites = c.favourites + key)

    /** Hides [key] everywhere (and unpins it). */
    fun hide(c: HomeCustomization, key: String): HomeCustomization =
        c.copy(hidden = c.hidden + key, favourites = c.favourites - key)

    /** Removes keys of uninstalled apps from the customisation. */
    fun prune(c: HomeCustomization, installed: Set<String>): HomeCustomization = c.copy(
        favourites = c.favourites.filter { it in installed },
        hidden = c.hidden.filterTo(mutableSetOf()) { it in installed },
        order = c.order.mapValues { (_, v) -> v.filter { it in installed } },
    )
}
