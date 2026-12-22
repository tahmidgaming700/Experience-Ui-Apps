package com.experience.desktopos.model

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TaskModelTest {
    private val own = "com.experience.desktopos"
    private fun t(id: Int, pkg: String?, cls: String? = pkg?.let { "$it.Main" }, label: String? = null, running: Boolean = true, visible: Boolean = true) =
        RawTask(id, pkg, cls, label, running, visible)

    private val raw = listOf(
        t(7, "org.eu.droid_ng.jellyfish", label = "Example page"), // newest, focused
        t(6, own, "$own.ui.DesktopActivity"),
        t(5, "com.experience.files"),
        t(4, "com.android.systemui"),
        t(3, "com.android.launcher3", "com.android.launcher3.uioverrides.QuickstepLauncher"),
        t(2, "com.android.settings", "com.android.settings.FallbackHome"),
        t(9, "com.experience.notes", running = false),
        t(1, "com.experience.files"),
        t(8, null, null),
    )

    @Test fun windowsDropShellSystemUiHomesAndDeadTasks() {
        val w = TaskModel.windows(raw, own, homeActivities = setOf("cu.axel.smartdock/cu.axel.smartdock.Main"))
        assertEquals(listOf(7, 5, 1), w.map { it.taskId })
        assertEquals("Example page", w[0].label)
        assertNull(w[1].label)
        assertTrue(TaskModel.windows(listOf(t(1, "cu.axel.smartdock")), own, setOf("cu.axel.smartdock/cu.axel.smartdock.Main")).isEmpty())
    }

    @Test fun onlyHomeActivitiesAreHiddenNotTheirWholePackage() {
        // Settings has a fallback HOME activity; its settings windows are still windows.
        val homes = setOf("com.android.settings/com.android.settings.FallbackHome", "org.example.home/org.example.home.Home")
        val tasks = listOf(
            t(3, "com.android.settings", "com.android.settings.Settings"),
            t(4, "com.android.settings", "com.android.settings.SubSettings"),
            t(5, "org.example.home", "org.example.home.Home"),
            t(6, "org.example.home", "org.example.home.Notes"),
        )
        assertEquals(listOf(3, 4, 6), TaskModel.windows(tasks, own, homes).map { it.taskId })
        val items = TaskModel.taskbarItems(
            listOf(AppId("com.android.settings", "com.android.settings.Settings")),
            TaskModel.windows(tasks, own, homes), activeTaskId = 3, labelOf = { _, _ -> "Settings" },
        )
        assertTrue("the pinned Settings button shows its running window", items[0].running && items[0].active)
    }

    @Test fun theShellsOwnSettingsWindowIsAWindowButItsDesktopAndStartAreNot() {
        val tasks = listOf(
            t(1, own, "$own.ui.SettingsActivity"),
            t(2, own, "$own.ui.DesktopActivity"),
            t(3, own, "$own.ui.FlyoutActivity"),
            t(4, own, "$own.ui.StartKeyActivity"),
        )
        assertEquals(listOf(1), TaskModel.windows(tasks, own).map { it.taskId })
    }

    @Test fun forceStopIsNeverOfferedForTheShellAlarmAppsOrSystemUi() {
        val protected = setOf("com.android.deskclock", "org.lineageos.etar")
        assertTrue(TaskModel.canForceStop("org.eu.droid_ng.jellyfish", own, protected))
        assertFalse(TaskModel.canForceStop(own, own, protected))
        assertFalse(TaskModel.canForceStop("com.android.deskclock", own, protected))
        assertFalse(TaskModel.canForceStop("org.lineageos.etar", own, protected))
        assertFalse(TaskModel.canForceStop("com.android.systemui", own, protected))
    }

    @Test fun activeIsTopVisibleAppWindowOnly() {
        val w = TaskModel.windows(raw, own)
        assertEquals(7, TaskModel.activeTaskId(raw, w))
        // The desktop (or the Start menu) on top: no active window.
        val desktopTop = listOf(t(6, own, "$own.ui.DesktopActivity")) + raw
        assertNull(TaskModel.activeTaskId(desktopTop, TaskModel.windows(desktopTop, own)))
        // An invisible top task is skipped.
        val hiddenTop = listOf(t(11, "com.example.hidden", visible = false)) + raw
        assertEquals(7, TaskModel.activeTaskId(hiddenTop, TaskModel.windows(hiddenTop, own)))
        assertNull(TaskModel.activeTaskId(emptyList(), emptyList()))
    }

    @Test fun stableOrderKeepsOldPositionsAndAppendsNewOnes() {
        val w = TaskModel.windows(raw, own)
        val first = TaskModel.stableOrder(emptyList(), w)
        assertEquals("oldest first on first sight", listOf(1, 5, 7), first.map { it.taskId })
        // Task 5 comes to the front and a new task 12 opens: order of known ones is unchanged.
        val next = listOf(t(12, "com.experience.calculator"), t(5, "com.experience.files"), t(7, "org.eu.droid_ng.jellyfish"), t(1, "com.experience.files"))
        val second = TaskModel.stableOrder(first.map { it.taskId }, TaskModel.windows(next, own))
        assertEquals(listOf(1, 5, 7, 12), second.map { it.taskId })
        // A closed window disappears.
        assertEquals(listOf(1, 12), TaskModel.stableOrder(second.map { it.taskId }, TaskModel.windows(next.filter { it.taskId in setOf(1, 12) }, own)).map { it.taskId })
    }

    @Test fun taskbarGroupsWindowsUnderPinsThenRunningApps() {
        val files = AppId("com.experience.files", "com.experience.files.Main")
        val settings = AppId("com.android.settings", "com.android.settings.Settings")
        val windows = TaskModel.stableOrder(emptyList(), TaskModel.windows(raw, own))
        val items = TaskModel.taskbarItems(listOf(files, settings), windows, activeTaskId = 7, labelOf = { _, p -> p.substringAfterLast('.') })
        assertEquals(listOf("com.experience.files", "com.android.settings", "org.eu.droid_ng.jellyfish"), items.map { it.packageName })
        val f = items[0]
        assertTrue(f.pinned); assertTrue(f.running); assertFalse(f.active)
        assertEquals(listOf(1, 5), f.taskIds)
        assertFalse(items[1].running)
        val j = items[2]
        assertFalse(j.pinned); assertTrue(j.active)
        assertEquals("unpinned window uses its task label", "Example page", j.label)
        assertEquals(AppId("org.eu.droid_ng.jellyfish", "org.eu.droid_ng.jellyfish.Main"), j.app)
    }

    @Test fun activeWindowComesFirstInItsButton() {
        val files = AppId("com.experience.files", "com.experience.files.Main")
        val windows = listOf(WindowTask(1, files.packageName, null, null), WindowTask(5, files.packageName, null, null))
        val item = TaskModel.taskbarItems(listOf(files), windows, activeTaskId = 5, labelOf = { _, _ -> "Files" }).single()
        assertEquals(listOf(5, 1), item.taskIds)
        assertTrue(item.active)
    }

    @Test fun duplicatePinsOfOnePackageDoNotShareWindows() {
        val a = AppId("p", "p.A"); val b = AppId("p", "p.B")
        val items = TaskModel.taskbarItems(listOf(a, b), listOf(WindowTask(3, "p", null, null)), null, labelOf = { _, _ -> "P" })
        assertEquals(listOf(3), items[0].taskIds)
        assertTrue(items[1].taskIds.isEmpty())
        assertEquals(2, items.size)
    }

    @Test fun clickLaunchesFocusesOrCycles() {
        val app = AppId("p", "p.A")
        fun item(ids: List<Int>, active: Boolean, a: AppId? = app) = TaskbarItem(a, "p", "P", ids, pinned = true, active = active)
        assertEquals(TaskbarClick.Launch(app), TaskModel.click(item(emptyList(), false)))
        assertEquals(TaskbarClick.Nothing, TaskModel.click(item(emptyList(), false, a = null)))
        assertEquals(TaskbarClick.Focus(4), TaskModel.click(item(listOf(4, 2), false)))
        assertEquals("cycle to the next window", TaskbarClick.Focus(2), TaskModel.click(item(listOf(4, 2), true)))
        assertEquals(TaskbarClick.Nothing, TaskModel.click(item(listOf(4), true)))
    }
}
