package com.experience.tvlauncher

import com.experience.tvlauncher.model.HomeCustomization
import com.experience.tvlauncher.model.HomeModel
import com.experience.tvlauncher.model.HomeRow
import com.experience.tvlauncher.model.TvApp
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class HomeModelTest {
    private fun app(pkg: String, label: String, leanback: Boolean = true) = TvApp("$pkg/.Main", pkg, label, leanback, system = true)

    private val apps = listOf(
        app("com.experience.notes", "Notes"),
        app("com.experience.files", "Files"),
        app("com.experience.tvlauncher", "TV Home"),
        app("com.google.android.youtube.tv", "YouTube"),
        app("com.android.tv", "Live Channels"),
        app("org.example.phone", "Phone app", leanback = false),
    )

    @Test
    fun rowsSplitByKindAndSkipSelf() {
        val rows = HomeModel.rows(apps, HomeCustomization())
        assertEquals(listOf(HomeRow.EXPERIENCE, HomeRow.APPS, HomeRow.MORE), rows.map { it.row })
        assertEquals(listOf("Files", "Notes"), rows[0].apps.map { it.label })
        assertEquals(listOf("Live Channels", "YouTube"), rows[1].apps.map { it.label })
        assertEquals(listOf("Phone app"), rows[2].apps.map { it.label })
        assertTrue(rows.none { r -> r.apps.any { it.packageName == "com.experience.tvlauncher" } })
    }

    @Test
    fun favouritesFirstInPinOrderAndHiddenAppsLeftOut() {
        var c = HomeCustomization()
        c = HomeModel.toggleFavourite(c, "com.android.tv/.Main")
        c = HomeModel.toggleFavourite(c, "com.experience.notes/.Main")
        c = HomeModel.hide(c, "com.google.android.youtube.tv/.Main")
        val rows = HomeModel.rows(apps, c)
        assertEquals(HomeRow.FAVOURITES, rows[0].row)
        assertEquals(listOf("Live Channels", "Notes"), rows[0].apps.map { it.label })
        assertTrue(rows.flatMap { it.apps }.none { it.label == "YouTube" })
        // hiding a favourite unpins it
        c = HomeModel.hide(c, "com.android.tv/.Main")
        assertEquals(listOf("com.experience.notes/.Main"), c.favourites)
    }

    @Test
    fun moveAndCustomOrder() {
        val keys = listOf("a", "b", "c")
        assertEquals(listOf("b", "a", "c"), HomeModel.move(keys, "a", 1))
        assertEquals(keys, HomeModel.move(keys, "a", -1))
        assertEquals(listOf("a", "c", "b"), HomeModel.move(keys, "c", -1))
        val c = HomeCustomization(order = mapOf(HomeRow.EXPERIENCE to listOf("com.experience.notes/.Main")))
        assertEquals(listOf("Notes", "Files"), HomeModel.rows(apps, c)[0].apps.map { it.label })
    }

    @Test
    fun hiddenRowsAndPrune() {
        val c = HomeCustomization(hiddenRows = setOf(HomeRow.MORE), favourites = listOf("gone/.Main"), hidden = setOf("gone/.Main"))
        assertEquals(listOf(HomeRow.EXPERIENCE, HomeRow.APPS), HomeModel.rows(apps, c).map { it.row })
        val pruned = HomeModel.prune(c, apps.map { it.key }.toSet())
        assertTrue(pruned.favourites.isEmpty() && pruned.hidden.isEmpty())
    }
}
