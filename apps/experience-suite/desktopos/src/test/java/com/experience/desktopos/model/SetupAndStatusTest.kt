package com.experience.desktopos.model

import com.experience.desktopos.ui.monthCells
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.DayOfWeek
import java.time.YearMonth
import java.time.ZoneId
import java.util.Locale

class SetupAndStatusTest {
    private val own = "com.experience.desktopos/.ui.StartKeyActivity"
    private val fresh = SetupState(
        canWriteSecure = true, freeformSupport = null, forceResizable = "0", nonResizableMultiWindow = null,
        wallpaperDone = false, defaultsDone = false, assistant = null, metaKeyOpensStart = true,
        deviceProvisioned = true, provisionAvailable = false, ownAssistComponent = own,
    )

    @Test fun firstBootAsPrivilegedSystemApp() {
        assertEquals(
            listOf(
                SetupAction.ENABLE_FREEFORM, SetupAction.ENABLE_FORCE_RESIZABLE, SetupAction.ENABLE_NON_RESIZABLE_MULTI_WINDOW,
                SetupAction.CLAIM_META_KEY, SetupAction.SET_WALLPAPER, SetupAction.PIN_DEFAULTS,
            ),
            FirstRun.plan(fresh),
        )
    }

    @Test fun laterStartsDoNothingWhenAllIsSet() {
        val done = fresh.copy(freeformSupport = "1", forceResizable = "1", nonResizableMultiWindow = "1", wallpaperDone = true, defaultsDone = true, assistant = own)
        assertTrue(FirstRun.plan(done).isEmpty())
    }

    @Test fun freeformSwitchesAreWrittenOnlyOnceSoTheUserCanTurnThemOff() {
        val plan = FirstRun.plan(fresh.copy(windowSetupDone = true, freeformSupport = "0", forceResizable = "0", nonResizableMultiWindow = "0"))
        assertFalse(SetupAction.ENABLE_FREEFORM in plan)
        assertFalse(SetupAction.ENABLE_FORCE_RESIZABLE in plan)
        assertFalse(SetupAction.ENABLE_NON_RESIZABLE_MULTI_WINDOW in plan)
        assertTrue("the Meta key is still checked", SetupAction.CLAIM_META_KEY in plan)
    }

    @Test fun sideloadedWithoutSecureSettingsOnlyDoesWhatNeedsNoPrivilege() {
        val plan = FirstRun.plan(fresh.copy(canWriteSecure = false))
        assertEquals(listOf(SetupAction.SET_WALLPAPER, SetupAction.PIN_DEFAULTS), plan)
    }

    @Test fun neverReplacesAnExistingAssistant() {
        val plan = FirstRun.plan(fresh.copy(assistant = "org.example/.Assist"))
        assertFalse(SetupAction.CLAIM_META_KEY in plan)
        assertFalse(SetupAction.RELEASE_META_KEY in plan)
    }

    @Test fun releasesTheMetaKeyWhenTurnedOff() {
        val plan = FirstRun.plan(fresh.copy(metaKeyOpensStart = false, assistant = own))
        assertTrue(SetupAction.RELEASE_META_KEY in plan)
        assertFalse(SetupAction.CLAIM_META_KEY in plan)
        assertFalse(SetupAction.RELEASE_META_KEY in FirstRun.plan(fresh.copy(metaKeyOpensStart = false, assistant = null)))
    }

    @Test fun provisioningRunsTheBaseProvisionAppFirst() {
        val plan = FirstRun.plan(fresh.copy(deviceProvisioned = false, provisionAvailable = true))
        assertEquals(SetupAction.RUN_PROVISION, plan.first())
        assertFalse(SetupAction.MARK_PROVISIONED in plan)
        assertEquals(SetupAction.MARK_PROVISIONED, FirstRun.plan(fresh.copy(deviceProvisioned = false)).first())
        assertFalse("cannot mark without the permission", SetupAction.MARK_PROVISIONED in FirstRun.plan(fresh.copy(deviceProvisioned = false, canWriteSecure = false)))
    }

    @Test fun capabilitiesExplainEveryMissingGrant() {
        val none = Capabilities.limitations(Grants())
        assertEquals(
            listOf("Taskbar windows", "Switch windows", "Window setup and Meta key", "Freeform windows", "Notification count", "Shut down", "Force stop"),
            none.map { it.feature },
        )
        assertTrue(none.all { it.message.isNotBlank() })
        val system = Grants(
            realGetTasks = true, reorderTasks = true, writeSecureSettings = true, reboot = true, shutdown = true,
            accessNotifications = true, forceStop = true, systemApp = true, freeform = true,
        )
        assertTrue(Capabilities.limitations(system).isEmpty())
        // Either notification source is enough.
        assertTrue(Capabilities.canCountNotifications(Grants(notificationListener = true)))
        assertTrue(Capabilities.canCountNotifications(Grants(accessNotifications = true)))
        assertTrue(Capabilities.canRestart(Grants(shutdown = true)))
        assertFalse(Capabilities.canShutDown(Grants(reboot = true)))
    }

    @Test fun batteryHiddenOnDesktopPcs() {
        assertFalse(BatteryStatus.from(present = false, level = 50, scale = 100, plugged = 0).present)
        assertFalse("no level reported", BatteryStatus.from(present = true, level = -1, scale = -1, plugged = 1).present)
        val b = BatteryStatus.from(present = true, level = 37, scale = 50, plugged = 2)
        assertTrue(b.present); assertEquals(74, b.percent); assertTrue(b.charging)
    }

    @Test fun notificationCountSkipsOngoingSummariesAndUnclearable() {
        val list = listOf(
            NotificationInfo("a", isGroupSummary = false, isOngoing = false, isClearable = true),
            NotificationInfo("a", isGroupSummary = true, isOngoing = false, isClearable = true),
            NotificationInfo("b", isGroupSummary = false, isOngoing = true, isClearable = false),
            NotificationInfo("c", isGroupSummary = false, isOngoing = false, isClearable = false),
            NotificationInfo("d", isGroupSummary = false, isOngoing = false, isClearable = true),
        )
        assertEquals(2, NotificationCount.count(list))
        assertEquals("", NotificationCount.badge(0))
        assertEquals("7", NotificationCount.badge(7))
        assertEquals("9+", NotificationCount.badge(12))
    }

    @Test fun clockFormats() {
        val t = 1766361600000L + 13 * 3600_000L + 5 * 60_000L // 2025-12-22 13:05 UTC
        val utc = ZoneId.of("UTC")
        assertEquals("13:05", ClockFormat.time(t, utc, use24h = true, Locale.US))
        assertEquals("1:05 PM", ClockFormat.time(t, utc, use24h = false, Locale.US))
        assertEquals("12/22/25", ClockFormat.date(t, utc, Locale.US))
        assertTrue(ClockFormat.longDate(t, utc, Locale.US).contains("December 22, 2025"))
    }

    @Test fun volumeFraction() {
        assertEquals(0.5f, VolumeStatus(5, 10, false).fraction)
        assertEquals(0f, VolumeStatus(5, 10, true).fraction)
        assertEquals(0f, VolumeStatus(5, 0, false).fraction)
    }

    @Test fun aboutVersionPrefersTheImageProperty() {
        assertEquals("1.0", AboutInfo.version(null, "1.0"))
        assertEquals("1.0", AboutInfo.version("  ", "1.0"))
        assertEquals("1.0.1", AboutInfo.version("1.0.1", "1.0"))
        assertTrue(AboutInfo.BASE.contains("BlissOS 16.9.7 FOSS") && AboutInfo.BASE.contains("Android 13"))
        val names = AboutInfo.LICENCES.joinToString { it.name + " " + it.licence }
        for (needle in listOf("BlissOS", "Android Open Source Project", "Apache License 2.0", "GNU General Public License v2.0", "Linux")) {
            assertTrue(needle, names.contains(needle))
        }
        assertTrue(AboutInfo.KERNEL_SOURCE.contains("874e123a2f570d0a99a976cfda74c25600fe2c14"))
    }

    @Test fun calendarMonthStartsOnLocaleWeekday() {
        val dec2025 = YearMonth.of(2025, 12) // 1 December 2025 is a Monday
        assertEquals(31, monthCells(dec2025, DayOfWeek.MONDAY).size)
        assertEquals(1, monthCells(dec2025, DayOfWeek.SUNDAY).takeWhile { it == null }.size)
        assertEquals(6, monthCells(dec2025, DayOfWeek.TUESDAY).takeWhile { it == null }.size)
    }
}
