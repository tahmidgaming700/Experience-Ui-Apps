package com.experience.tvlauncher.data

import android.content.Context
import com.experience.tvlauncher.model.HomeCustomization
import com.experience.tvlauncher.model.HomeRow

/** Home customisation in SharedPreferences (favourites, hidden apps and rows, order). */
class HomePrefs(context: Context) {
    private val prefs = context.getSharedPreferences("tv_home", Context.MODE_PRIVATE)

    fun load(): HomeCustomization = HomeCustomization(
        favourites = list(KEY_FAVOURITES),
        hidden = list(KEY_HIDDEN).toSet(),
        hiddenRows = list(KEY_HIDDEN_ROWS).mapNotNull { id -> HomeRow.entries.firstOrNull { it.id == id } }.toSet(),
        order = HomeRow.entries.associateWith { list(KEY_ORDER + it.id) }.filterValues { it.isNotEmpty() },
    )

    fun save(c: HomeCustomization) {
        prefs.edit().apply {
            putString(KEY_FAVOURITES, c.favourites.joinToString(SEP))
            putString(KEY_HIDDEN, c.hidden.sorted().joinToString(SEP))
            putString(KEY_HIDDEN_ROWS, c.hiddenRows.joinToString(SEP) { it.id })
            HomeRow.entries.forEach { putString(KEY_ORDER + it.id, c.order[it].orEmpty().joinToString(SEP)) }
        }.apply()
    }

    private fun list(key: String): List<String> =
        prefs.getString(key, null).orEmpty().split(SEP).filter { it.isNotBlank() }

    private companion object {
        const val SEP = "\n"
        const val KEY_FAVOURITES = "favourites"
        const val KEY_HIDDEN = "hidden"
        const val KEY_HIDDEN_ROWS = "hidden_rows"
        const val KEY_ORDER = "order_"
    }
}
