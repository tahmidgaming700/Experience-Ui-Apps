package com.experience.glide.model

import java.text.Collator
import java.text.Normalizer
import java.util.Locale

/** One launchable activity. [id] is stable across restarts: "component/user serial". */
data class AppEntry(val id: String, val packageName: String, val label: String)

object AppList {
    fun sorted(apps: List<AppEntry>, locale: Locale = Locale.getDefault()): List<AppEntry> {
        val collator = Collator.getInstance(locale)
        return apps.sortedWith { a, b -> collator.compare(a.label, b.label).takeIf { it != 0 } ?: a.id.compareTo(b.id) }
    }

    /** Apps whose name has a word starting with [query] come first, then names that contain it. */
    fun search(apps: List<AppEntry>, query: String): List<AppEntry> {
        val q = fold(query.trim())
        if (q.isEmpty()) return apps
        val (starts, rest) = apps.partition { app -> fold(app.label).split(' ', '-', '.').any { it.startsWith(q) } || fold(app.label).startsWith(q) }
        return starts + rest.filter { q in fold(it.label) }
    }

    private val marks = Regex("\\p{InCombiningDiacriticalMarks}+")
    private fun fold(s: String) = marks.replace(Normalizer.normalize(s, Normalizer.Form.NFD), "").lowercase(Locale.ROOT)
}

/** The ordered apps on the dial. Immutable. */
data class Favourites(val ids: List<String> = emptyList()) {
    val full get() = ids.size >= Dial.CAPACITY
    operator fun contains(id: String) = id in ids
    fun add(id: String) = if (id in ids || full) this else Favourites(ids + id)
    fun remove(id: String) = Favourites(ids - id)
    fun encode() = ids.joinToString("\n")

    companion object {
        fun decode(text: String) = Favourites(text.lines().filter { it.isNotBlank() }.distinct().take(Dial.CAPACITY))
    }
}
