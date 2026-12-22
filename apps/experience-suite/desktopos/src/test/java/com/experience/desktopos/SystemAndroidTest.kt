package com.experience.desktopos

import android.Manifest
import android.app.Application
import android.content.Context
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.pm.ApplicationInfo
import android.content.pm.ResolveInfo
import android.provider.AlarmClock
import com.experience.desktopos.model.TaskbarItem
import com.experience.desktopos.ui.DesktopActions
import com.experience.desktopos.ui.FlyoutActivity
import com.experience.desktopos.ui.taskbarMenu
import android.provider.Settings
import com.experience.desktopos.model.AppId
import com.experience.desktopos.model.SetupAction
import com.experience.desktopos.model.TaskbarPosition
import com.experience.desktopos.system.AppRepository
import com.experience.desktopos.system.DesktopStore
import com.experience.desktopos.system.GrantReader
import com.experience.desktopos.system.Hidden
import com.experience.desktopos.system.PowerController
import com.experience.desktopos.system.PowerResult
import com.experience.desktopos.system.SystemSetup
import com.experience.desktopos.system.TaskRepository
import com.experience.desktopos.system.WindowLauncher
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/**
 * Robolectric (Android 13): the shell's Android side runs without crashing whether or not the
 * platform granted its privileged permissions, and does exactly the setup the grants allow.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [33])
class SystemAndroidTest {
    private val app: Application = ApplicationProvider.getApplicationContext()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)

    private fun global(key: String) = Settings.Global.getString(app.contentResolver, key)
    private fun secure(key: String) = Settings.Secure.getString(app.contentResolver, key)

    @Test fun sideloadedGrantsAreAllMissingAndNothingCrashes() {
        val g = GrantReader.read(app)
        assertFalse(g.realGetTasks)
        assertFalse(g.writeSecureSettings)
        assertFalse(g.shutdown)
        assertFalse(g.forceStop)
        assertFalse(g.notificationListener)
        val power = PowerController(app)
        assertEquals(PowerResult.NOT_PERMITTED, power.shutDown())
        assertEquals(PowerResult.NOT_PERMITTED, power.restart())
        assertFalse(TaskRepository(app, scope).forceStop("com.example"))
        // Hidden-API helpers never throw, whatever the runtime answers.
        Hidden.activeNotifications(app)
        Hidden.expandNotificationsPanel(app)
        Hidden.prop("ro.experience.desktop.version")
    }

    @Test fun lockWithoutDeviceAdminAsksForConsent() {
        assertEquals(PowerResult.NEEDS_CONSENT, PowerController(app).lock(null))
        val started = shadowOf(app).nextStartedActivity
        assertEquals(android.app.admin.DevicePolicyManager.ACTION_ADD_DEVICE_ADMIN, started.action)
        assertTrue("own task, not the Start menu's", started.flags and Intent.FLAG_ACTIVITY_NEW_TASK != 0)
    }

    private fun resolve(pkg: String, cls: String) = ResolveInfo().apply {
        activityInfo = ActivityInfo().apply {
            packageName = pkg; name = cls
            applicationInfo = ApplicationInfo().apply { packageName = pkg }
        }
    }

    @Test fun homeActivitiesAreComponentsAndAlarmAppsAreProtected() {
        val pm = shadowOf(app.packageManager)
        pm.addResolveInfoForIntent(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME), resolve("com.android.settings", "com.android.settings.FallbackHome"))
        pm.addResolveInfoForIntent(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME), resolve(app.packageName, "${app.packageName}.ui.DesktopActivity"))
        pm.addResolveInfoForIntent(Intent(AlarmClock.ACTION_SET_ALARM), resolve("com.android.deskclock", "com.android.deskclock.HandleApiCalls"))
        pm.addResolveInfoForIntent(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_APP_CALENDAR), resolve("org.lineageos.etar", "com.android.calendar.AllInOneActivity"))
        val repo = AppRepository(app, scope)
        assertEquals(setOf("com.android.settings/com.android.settings.FallbackHome"), repo.homeActivities())
        val protected = repo.protectedPackages()
        assertTrue("com.android.deskclock" in protected)
        assertTrue("org.lineageos.etar" in protected)
        assertFalse("com.android.settings" in protected)
    }

    @Test fun forceStopIsConfirmedAndOpenIsNotCalledNewWindow() {
        val running = TaskbarItem(AppId("p", "p.Main"), "p", "Paint", listOf(4), pinned = true, active = true, canForceStop = true)
        val menu = taskbarMenu(running, DesktopActions(), canForceStop = true)
        assertEquals(listOf("Open", "Unpin from taskbar", "App info", "Force stop"), menu.map { it.label })
        val stop = menu.last()
        assertTrue(stop.danger)
        assertTrue(stop.confirm!!.message.contains("unsaved work is lost"))
        assertFalse("not offered for a protected app", taskbarMenu(running.copy(canForceStop = false), DesktopActions(), true).any { it.label == "Force stop" })
        assertFalse("not offered without the permission", taskbarMenu(running, DesktopActions(), false).any { it.label == "Force stop" })
    }

    @Test fun flyoutPauseAndResumeDoNotLeaveThePollersRunning() {
        val services = app.desktop
        val flyout = Robolectric.buildActivity(FlyoutActivity::class.java).create().start().resume()
        assertTrue(services.tasks.polling)
        // A pause for the Meta key's assist activity, then back.
        flyout.pause().resume()
        flyout.pause().stop()
        assertFalse("onStop balances onStart", services.tasks.polling)
    }

    @Test fun shutdownUsesTheFrameworkShutdownActivityWhenPermitted() {
        shadowOf(app).grantPermissions("android.permission.SHUTDOWN")
        assertEquals(PowerResult.DONE, PowerController(app).shutDown())
        val started = shadowOf(app).nextStartedActivity
        assertEquals(PowerController.ACTION_REQUEST_SHUTDOWN, started.action)
        assertFalse(started.getBooleanExtra(PowerController.EXTRA_KEY_CONFIRM, true))
    }

    @Test fun setupWithoutSecureSettingsTouchesNoSystemSetting() = runBlocking {
        val store = DesktopStore(app)
        val setup = SystemSetup(app, store, AppRepository(app, scope))
        Settings.Global.putString(app.contentResolver, Settings.Global.DEVICE_PROVISIONED, "1")
        val done = setup.run(null, GrantReader.read(app))
        assertFalse(SetupAction.ENABLE_FREEFORM in done)
        assertNull(global("enable_freeform_support"))
        assertNull(secure("assistant"))
    }

    @Test fun setupAsPrivilegedAppEnablesFreeformAndTheMetaKey() = runBlocking {
        shadowOf(app).grantPermissions(Manifest.permission.WRITE_SECURE_SETTINGS)
        Settings.Global.putString(app.contentResolver, Settings.Global.DEVICE_PROVISIONED, "1")
        val store = DesktopStore(app)
        val setup = SystemSetup(app, store, AppRepository(app, scope))
        val done = setup.run(null, GrantReader.read(app))
        assertTrue(done.containsAll(listOf(SetupAction.ENABLE_FREEFORM, SetupAction.ENABLE_FORCE_RESIZABLE, SetupAction.ENABLE_NON_RESIZABLE_MULTI_WINDOW, SetupAction.CLAIM_META_KEY)))
        assertEquals("1", global("enable_freeform_support"))
        assertEquals("1", global("force_resizable_activities"))
        assertEquals("1", global("enable_non_resizable_multi_window"))
        assertEquals("com.experience.desktopos/.ui.StartKeyActivity", secure("assistant"))
        assertTrue(GrantReader.read(app).freeform)
        assertTrue(store.windowSetupDone)
        // Second start: nothing left to do for the platform switches.
        val again = setup.run(null, GrantReader.read(app))
        assertFalse(SetupAction.ENABLE_FREEFORM in again)
        assertFalse(SetupAction.CLAIM_META_KEY in again)
        // The user turns freeform off in Developer options: the shell leaves it off.
        Settings.Global.putString(app.contentResolver, "enable_freeform_support", "0")
        assertFalse(SetupAction.ENABLE_FREEFORM in setup.run(null, GrantReader.read(app)))
        assertEquals("0", global("enable_freeform_support"))
        // Turning the Meta key off gives it back.
        store.updateSettings { it.copy(metaKeyOpensStart = false) }
        assertTrue(SetupAction.RELEASE_META_KEY in setup.run(null, GrantReader.read(app)))
        assertEquals("", secure("assistant"))
    }

    @Test fun unprovisionedDeviceWithoutProvisionAppIsMarkedProvisioned() = runBlocking {
        shadowOf(app).grantPermissions(Manifest.permission.WRITE_SECURE_SETTINGS)
        Settings.Global.putString(app.contentResolver, Settings.Global.DEVICE_PROVISIONED, "0")
        val setup = SystemSetup(app, DesktopStore(app), AppRepository(app, scope))
        assertTrue(SetupAction.MARK_PROVISIONED in setup.run(null, GrantReader.read(app)))
        assertEquals("1", global(Settings.Global.DEVICE_PROVISIONED))
        assertEquals("1", secure("user_setup_complete"))
    }

    @Test fun accentIsSharedWithTheSuiteOnlyWithThePermission() {
        val store = DesktopStore(app)
        store.updateSettings { it.copy(accentSeed = 0xFF006A60.toInt()) }
        val setup = SystemSetup(app, store, AppRepository(app, scope))
        setup.applyAccent(GrantReader.read(app))
        assertNull(secure("experience_theme_seed"))
        shadowOf(app).grantPermissions(Manifest.permission.WRITE_SECURE_SETTINGS)
        setup.applyAccent(GrantReader.read(app))
        assertEquals((0xFF006A60L).toString(), secure("experience_theme_seed"))
    }

    @Test fun storeKeepsSettingsAndPins() {
        val store = DesktopStore(app)
        val files = AppId("com.experience.files", "com.experience.files.MainActivity")
        store.updateSettings { it.copy(taskbarPosition = TaskbarPosition.LEFT, openMaximized = true, clock24h = true) }
        store.setTaskbarPins(listOf(files))
        store.opened(files)
        val reread = DesktopStore(app.applicationContext as Context)
        assertEquals(TaskbarPosition.LEFT, reread.settings.value.taskbarPosition)
        assertTrue(reread.settings.value.openMaximized)
        assertEquals(true, reread.settings.value.clock24h)
        assertEquals(listOf(files), reread.taskbarPins.value)
        assertEquals(listOf(files), reread.recent.value)
        store.updateSettings { it.copy(clock24h = null) }
        assertNull(DesktopStore(app).settings.value.clock24h)
    }

    @Test fun launchWithoutFreeformStillStartsTheApp() {
        val store = DesktopStore(app)
        val launcher = WindowLauncher(app, store, AppRepository(app, scope))
        assertFalse(launcher.freeformEnabled())
        assertNull("no window options without freeform", launcher.options())
        assertTrue(launcher.launch(null, AppId("com.example.app", "com.example.app.Main")))
        assertEquals("com.example.app", shadowOf(app).nextStartedActivity.component?.packageName)
    }

    @Test fun freeformLaunchCarriesBounds() {
        Settings.Global.putString(app.contentResolver, "enable_freeform_support", "1")
        val launcher = WindowLauncher(app, DesktopStore(app), AppRepository(app, scope))
        assertTrue(launcher.freeformEnabled())
        val opts = launcher.options(maximized = false)
        assertTrue(opts != null && opts.launchBounds != null && !opts.launchBounds!!.isEmpty)
    }

    @Test fun wallpaperIsRenderedAndSet() = runBlocking {
        org.robolectric.shadows.ShadowLog.stream = System.out
        val setup = SystemSetup(app, DesktopStore(app), AppRepository(app, scope))
        assertTrue(setup.setExperienceWallpaper())
    }
}
