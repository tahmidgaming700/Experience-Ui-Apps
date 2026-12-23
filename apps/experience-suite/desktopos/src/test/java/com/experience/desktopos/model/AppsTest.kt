package com.experience.desktopos.model

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class AppsTest {
    private fun app(label: String, pkg: String = "com.example." + label.lowercase().replace(" ", ""), cls: String = "Main", system: Boolean = false, work: Boolean = false) =
        AppInfo(AppId(pkg, "$pkg.$cls", if (work) 10 else 0), label, isSystem = system, isWork = work)

    @Test fun appIdRoundTrip() {
        val id = AppId("com.experience.files", "com.experience.files.MainActivity", 10)
        assertEquals("com.experience.files/com.experience.files.MainActivity#10", id.encode())
        assertEquals(id, AppId.decode(id.encode()))
        assertEquals(AppId("a.b", "a.b.C", 0), AppId.decode("a.b/a.b.C"))
    }

    @Test fun appIdRejectsGarbage() {
        for (bad in listOf("", "nopackage", "/cls", "pkg/", "pkg/cls#x", "p kg/cls")) assertNull(bad, AppId.decode(bad))
    }

    @Test fun pinnedListOperations() {
        val a = AppId("a", "a.A"); val b = AppId("b", "b.B"); val c = AppId("c", "c.C")
        var l = PinnedList.pin(emptyList(), a)
        l = PinnedList.pin(l, b)
        l = PinnedList.pin(l, c, index = 0)
        assertEquals(listOf(c, a, b), l)
        assertEquals("pinning twice keeps one", l, PinnedList.pin(l, a))
        assertEquals(listOf(a, b, c), PinnedList.move(l, c, 99))
        assertEquals(listOf(a, c, b), PinnedList.move(l, c, 1))
        assertEquals(listOf(c, b), PinnedList.unpin(l, a))
        assertEquals(l, PinnedList.move(l, AppId("x", "x.X"), 0))
        assertEquals(listOf(c, b), PinnedList.prune(l, setOf(b, c)))
        assertEquals("unknown installed set keeps everything", l, PinnedList.prune(l, emptySet()))
    }

    @Test fun pinnedListEncodeDecode() {
        val l = listOf(AppId("a", "a.A"), AppId("b", "b.B", 10))
        assertEquals(l, PinnedList.decode(PinnedList.encode(l)))
        assertEquals(l, PinnedList.decode(PinnedList.encode(l) + "\n\ngarbage\n" + l[0].encode()))
        assertTrue(PinnedList.decode(null).isEmpty())
    }

    @Test fun searchRanksExactPrefixWordInitialsContainsPackage() {
        val apps = listOf(
            app("Calculator"), app("Calendar"), app("Experience Calendar"), app("Recall"),
            app("Files"), app("Notes", pkg = "com.experience.notes"), app("Éclair"), app("Shared Calendar Sync"),
        )
        assertEquals(listOf("Calculator", "Calendar", "Experience Calendar", "Shared Calendar Sync", "Recall"), AppSearch.search(apps, "cal").map { it.label })
        assertEquals("exact first", "Calendar", AppSearch.search(apps, "calendar").first().label)
        assertEquals(listOf("Éclair"), AppSearch.search(apps, "ecl").map { it.label })
        assertEquals("initials", listOf("Experience Calendar"), AppSearch.search(apps, "ec").filter { it.label.startsWith("Exp") }.map { it.label })
        assertEquals("package", listOf("Notes"), AppSearch.search(apps, "experience.notes").map { it.label })
        assertTrue(AppSearch.search(apps, "zzz").isEmpty())
        assertEquals("blank lists all", apps.size, AppSearch.search(apps, "  ").size)
    }

    @Test fun indexSectionsAreAlphabeticalWithHashFirst() {
        val apps = listOf(app("Zoom"), app("alpha"), app("2048"), app("Éclair"), app("Beta"), app("Ägypten"))
        val s = AppIndex.sections(apps)
        assertEquals(listOf("#", "A", "B", "E", "Z"), s.map { it.letter })
        assertEquals(listOf("Ägypten", "alpha"), s[1].apps.map { it.label })
        assertEquals("E", AppIndex.letterOf("Éclair"))
        assertEquals("#", AppIndex.letterOf(""))
    }

    @Test fun defaultsPreferSuiteAppsAndSkipMissingOnes() {
        val apps = listOf(
            app("Files", pkg = "com.experience.files"), app("Files (system)", pkg = "com.android.documentsui"),
            app("Jellyfish", pkg = "org.eu.droid_ng.jellyfish"), app("Settings", pkg = "com.android.settings", system = true),
            app("Notes", pkg = "com.experience.notes"), app("Work files", pkg = "com.experience.files", work = true, cls = "Other"),
            app("Etar", pkg = "org.lineageos.etar"),
        )
        assertEquals(
            listOf("com.experience.files", "org.eu.droid_ng.jellyfish", "com.android.settings"),
            DefaultApps.taskbar(apps, browser = null).map { it.packageName },
        )
        assertEquals("owner profile only", 0L, DefaultApps.taskbar(apps, null).first().userSerial)
        assertEquals(
            listOf("com.experience.files", "org.eu.droid_ng.jellyfish", "com.experience.notes", "org.lineageos.etar", "com.android.settings"),
            DefaultApps.start(apps, browser = "org.eu.droid_ng.jellyfish").map { it.packageName },
        )
        assertTrue(DefaultApps.taskbar(emptyList(), null).isEmpty())
    }

    @Test fun experienceUpdaterIsOnTheDesktopAndInStart() {
        val apps = listOf(
            app("Files", pkg = "com.experience.files"), app("Experience Updater", pkg = "com.experience.updater"),
            app("Settings", pkg = "com.android.settings", system = true), app("Notes", pkg = "com.experience.notes"),
        )
        assertEquals(
            listOf("com.experience.files", "com.experience.notes", "com.experience.updater", "com.android.settings"),
            DefaultApps.desktop(apps, browser = null).map { it.packageName },
        )
        assertEquals("com.experience.updater", DefaultApps.start(apps, null).map { it.packageName }.dropLast(1).last())
        assertTrue(DefaultApps.taskbar(apps, null).none { it.packageName == "com.experience.updater" })
    }

    @Test fun updaterIsAddedOnceToAnOlderDesktop() {
        val files = app("Files", pkg = "com.experience.files")
        val updater = app("Experience Updater", pkg = "com.experience.updater")
        val workUpdater = app("Experience Updater", pkg = "com.experience.updater", work = true, cls = "Work")
        val apps = listOf(files, workUpdater, updater)
        // a 1.0 desktop, arranged by the user: the updater is appended, the order is kept
        assertEquals(listOf(files.id, updater.id), DefaultApps.withUpdater(listOf(files.id), apps))
        assertEquals(listOf(updater.id), DefaultApps.withUpdater(emptyList(), apps))
        // already there (a new installation): unchanged
        assertEquals(listOf(updater.id, files.id), DefaultApps.withUpdater(listOf(updater.id, files.id), apps))
        // not installed: unchanged
        assertEquals(listOf(files.id), DefaultApps.withUpdater(listOf(files.id), listOf(files)))
        assertEquals("owner profile only", 0L, DefaultApps.withUpdater(emptyList(), apps).single().userSerial)
    }

    @Test fun recentAppsNewestFirstCapped() {
        var r = emptyList<AppId>()
        for (i in 1..8) r = RecentApps.opened(r, AppId("p$i", "c"))
        r = RecentApps.opened(r, AppId("p5", "c"))
        assertEquals(RecentApps.MAX, r.size)
        assertEquals(listOf("p5", "p8", "p7", "p6", "p4", "p3"), r.map { it.packageName })
    }
}
