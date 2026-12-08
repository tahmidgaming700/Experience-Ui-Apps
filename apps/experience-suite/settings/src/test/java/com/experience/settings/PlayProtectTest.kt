package com.experience.settings

import android.content.ContentProvider
import android.content.ContentValues
import android.content.Context
import android.content.pm.ApplicationInfo
import android.content.pm.PackageInfo
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri
import androidx.compose.ui.test.assertHasClickAction
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.click
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.onAllNodesWithText
import androidx.test.core.app.ApplicationProvider
import com.experience.design.theme.ExperienceTheme
import com.experience.settings.system.PlayProtect
import com.experience.settings.system.PlayProtect.AppState
import com.experience.settings.system.PlayProtect.ClearMethod
import com.experience.settings.system.PlayProtect.ClearResult
import com.experience.settings.system.PlayProtect.GsfId
import com.experience.settings.system.PlayProtect.Reason
import com.experience.settings.ui.hubHiddenPages
import com.experience.settings.ui.pages.PlayProtectActions
import com.experience.settings.ui.pages.PlayProtectContent
import com.experience.settings.ui.pages.PlayProtectUi
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** Play Protect certification: GSF ID reading, the Vanilla (no GMS) state and the clear-data fallback. */
@RunWith(RobolectricTestRunner::class)
// A phone-sized window: in the default 320x470 px one, scrolling to a row first collapses the large title.
@Config(sdk = [30], qualifiers = "w411dp-h891dp-port-xxhdpi")
class PlayProtectTest {
    @get:Rule val compose = createComposeRule()
    private val context: Context = ApplicationProvider.getApplicationContext()

    private fun gservices(vararg rows: Pair<String, String?>) =
        MatrixCursor(arrayOf("key", "value")).apply { rows.forEach { (k, v) -> addRow(arrayOf(k, v)) } }

    // --- GSF Android ID -----------------------------------------------------------------

    @Test fun decimalIdGetsHex() {
        assertEquals(GsfId.Available("3958210374859362710", "36ee635d4bc21196"), PlayProtect.parseAndroidId("3958210374859362710"))
        assertEquals(GsfId.Available("1234567890123456789", "112210f47de98115"), PlayProtect.parseAndroidId(" 1234567890123456789\n"))
        // A signed value: hex is the unsigned 64-bit form, decimal stays as GSF reports it.
        assertEquals(GsfId.Available("-1", "ffffffffffffffff"), PlayProtect.parseAndroidId("-1"))
        // Above Long.MAX_VALUE (unsigned) still parses.
        assertEquals("ffffffffffffffff", (PlayProtect.parseAndroidId("18446744073709551615") as GsfId.Available).hex)
    }

    @Test fun missingIdIsNotAssigned() {
        listOf(null, "", "  ", "0", "abc", "12x").forEach {
            assertEquals(it.toString(), GsfId.Unavailable(Reason.NOT_ASSIGNED), PlayProtect.parseAndroidId(it))
        }
    }

    @Test fun readsTheValueColumn() {
        assertEquals(GsfId.Available("3958210374859362710", "36ee635d4bc21196"),
            PlayProtect.readAndroidId { gservices("android_id" to "3958210374859362710") })
        // Empty cursor / null value: GSF hasn't checked in yet.
        assertEquals(GsfId.Unavailable(Reason.NOT_ASSIGNED), PlayProtect.readAndroidId { gservices() })
        assertEquals(GsfId.Unavailable(Reason.NOT_ASSIGNED), PlayProtect.readAndroidId { gservices("android_id" to null) })
        // No provider (Vanilla): the resolver returns null.
        assertEquals(GsfId.Unavailable(Reason.NO_PROVIDER), PlayProtect.readAndroidId { null })
    }

    @Test fun securityExceptionIsNotFatal() {
        assertEquals(GsfId.Unavailable(Reason.DENIED), PlayProtect.readAndroidId { throw SecurityException("READ_GSERVICES") })
        assertEquals(GsfId.Unavailable(Reason.ERROR), PlayProtect.readAndroidId { throw IllegalArgumentException("Unknown URL") })
    }

    /** A stand-in for GSF's GservicesProvider: key/value rows for the requested keys. */
    class FakeGservices : ContentProvider() {
        override fun onCreate() = true
        override fun query(uri: Uri, projection: Array<out String>?, selection: String?, args: Array<out String>?, sort: String?): Cursor =
            MatrixCursor(arrayOf("key", "value")).apply { args?.forEach { if (it == "android_id") addRow(arrayOf(it, "3958210374859362710")) } }
        override fun getType(uri: Uri): String? = null
        override fun insert(uri: Uri, values: ContentValues?): Uri? = null
        override fun delete(uri: Uri, selection: String?, args: Array<out String>?) = 0
        override fun update(uri: Uri, values: ContentValues?, selection: String?, args: Array<out String>?) = 0
    }

    @Test fun realQueryThroughTheProvider() {
        // No GSF: nothing answers the authority.
        assertTrue(PlayProtect.readAndroidId(context.contentResolver) is GsfId.Unavailable)
        Robolectric.setupContentProvider(FakeGservices::class.java, "com.google.android.gsf.gservices")
        assertEquals(GsfId.Available("3958210374859362710", "36ee635d4bc21196"), PlayProtect.readAndroidId(context.contentResolver))
    }

    // --- Google apps / Vanilla ----------------------------------------------------------

    private fun install(pkg: String, enabled: Boolean = true) {
        shadowOf(context.packageManager).installPackage(PackageInfo().apply {
            packageName = pkg
            applicationInfo = ApplicationInfo().apply { packageName = pkg; this.enabled = enabled }
        })
    }

    @Test fun vanillaHasNoGms() {
        assertEquals(PlayProtect.GoogleApps.NONE, PlayProtect.googleApps(context))
        assertFalse(PlayProtect.googleApps(context).hasGms)
        // Play services alone (microG-style, no GSF) isn't enough either.
        install(PlayProtect.PLAY_SERVICES)
        assertFalse(PlayProtect.googleApps(context).hasGms)
    }

    @Test fun gappsBuildHasGms() {
        install(PlayProtect.PLAY_SERVICES)
        install(PlayProtect.GSF)
        install(PlayProtect.PLAY_STORE, enabled = false)
        val apps = PlayProtect.googleApps(context)
        assertTrue(apps.hasGms)
        assertEquals(AppState.DISABLED, apps.playStore)
    }

    @Test fun hubHidesThePageWithoutGms() {
        assertTrue(Page.PLAY_PROTECT in hubHiddenPages(tv = false, hasGms = false))
        assertFalse(Page.PLAY_PROTECT in hubHiddenPages(tv = false, hasGms = true))
        assertEquals(TvHidden + Page.PLAY_PROTECT, hubHiddenPages(tv = true, hasGms = false))
        // Search still finds it (a Vanilla user gets the explanation).
        assertEquals(Page.PLAY_PROTECT, SettingsSearch.search("uncertified").first().page)
        assertEquals(Page.PLAY_PROTECT, SettingsSearch.search("play protect").first().page)
        assertEquals(Page.PLAY_PROTECT, SettingsSearch.search("gsf").first().page)
    }

    private val TvHidden = com.experience.settings.ui.TV_HIDDEN_PAGES

    // --- Clearing Play Store data -------------------------------------------------------

    @Test fun clearMethodDecision() {
        assertEquals(ClearMethod.DIRECT, PlayProtect.clearMethod(AppState.INSTALLED, holdsClearPermission = true))
        assertEquals(ClearMethod.DIRECT, PlayProtect.clearMethod(AppState.DISABLED, holdsClearPermission = true))
        assertEquals(ClearMethod.APP_INFO, PlayProtect.clearMethod(AppState.INSTALLED, holdsClearPermission = false))
        assertEquals(ClearMethod.UNAVAILABLE, PlayProtect.clearMethod(AppState.MISSING, holdsClearPermission = true))
    }

    @Test fun clearFallsBackToAppInfo() {
        var cleared = 0; var opened = 0
        fun run(method: ClearMethod, clearOk: Boolean, openOk: Boolean) =
            PlayProtect.clearWithFallback(method, { cleared++; clearOk }, { opened++; openOk })

        assertEquals(ClearResult.CLEARED, run(ClearMethod.DIRECT, clearOk = true, openOk = true))
        assertEquals(1 to 0, cleared to opened)
        // The direct call failed (refused, hidden API gone): App info instead.
        assertEquals(ClearResult.OPENED_APP_INFO, run(ClearMethod.DIRECT, clearOk = false, openOk = true))
        assertEquals(2 to 1, cleared to opened)
        // Permission not held: never tries the direct call.
        assertEquals(ClearResult.OPENED_APP_INFO, run(ClearMethod.APP_INFO, clearOk = true, openOk = true))
        assertEquals(2 to 2, cleared to opened)
        assertEquals(ClearResult.FAILED, run(ClearMethod.APP_INFO, clearOk = true, openOk = false))
        assertEquals(ClearResult.FAILED, run(ClearMethod.UNAVAILABLE, clearOk = true, openOk = true))
        assertEquals(2 to 3, cleared to opened)
    }

    @Test fun withoutThePermissionNothingIsCleared() {
        // The standalone (not platform-signed) install doesn't hold CLEAR_APP_USER_DATA.
        assertFalse(PlayProtect.holdsClearPermission(context))
        assertFalse(PlayProtect.clearPlayStoreData(context))
        val intent = PlayProtect.appInfoIntent()
        assertEquals(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS, intent.action)
        assertEquals("package:com.android.vending", intent.dataString)
        assertEquals("https://www.google.com/android/uncertified", PlayProtect.registerIntent().dataString)
    }

    // --- Page content -------------------------------------------------------------------

    private var copied: String? = null
    private var registered = 0
    private var clears = 0
    private var retries = 0
    private val actions = PlayProtectActions(
        copy = { println("PPDBG copy called"); copied = it },
        register = { println("PPDBG register called " + Thread.currentThread().name); registered++; true },
        clear = { clears++; ClearResult.CLEARED },
        retry = { retries++ },
    )
    private val gms = PlayProtect.GoogleApps(AppState.INSTALLED, AppState.INSTALLED, AppState.INSTALLED)

    private fun show(ui: PlayProtectUi) = compose.setContent { ExperienceTheme { PlayProtectContent(ui, actions, onBack = {}) } }

    @Test fun vanillaPageExplainsAndOffersNoActions() {
        show(PlayProtectUi(PlayProtect.GoogleApps.NONE, gsfId = null, clear = ClearMethod.UNAVAILABLE))
        compose.onNodeWithText("No Google apps on this build").assertExists()
        compose.onNodeWithText("Register this device with Google").assertDoesNotExist()
        compose.onNodeWithText("Clear Google Play Store data").assertDoesNotExist()
        compose.onNodeWithText("Copy GSF Android ID").assertDoesNotExist()
    }

    @Test fun idCanBeCopiedAndRegistered() {
        show(PlayProtectUi(gms, GsfId.Available("3958210374859362710", "36ee635d4bc21196"), ClearMethod.DIRECT))
        compose.onNodeWithText("3958210374859362710").assertExists()
        compose.onNodeWithText("36ee635d4bc21196").assertExists()
        val node = compose.onNodeWithText("Copy GSF Android ID")
        node.performTouchInput { down(center); }
        compose.mainClock.advanceTimeBy(50)
        node.performTouchInput { up() }
        compose.mainClock.advanceTimeBy(500)
        println("PPDBG after manual " + copied)
        node.performTouchInput { click(androidx.compose.ui.geometry.Offset(20f, 20f)) }
        compose.waitForIdle()
        println("PPDBG after corner " + copied)
        compose.runOnIdle { assertEquals("3958210374859362710", copied) }
        compose.onNodeWithText("Register this device with Google").performScrollTo().performClick()
        compose.runOnIdle { assertEquals(1, registered) }
    }

    @Test fun probe() {
        show(PlayProtectUi(gms, GsfId.Available("3958210374859362710", "36ee635d4bc21196"), ClearMethod.DIRECT))
        println("PPDBG copy " + compose.onNodeWithText("Copy GSF Android ID").fetchSemanticsNode().boundsInRoot + " reg " + compose.onNodeWithText("Register this device with Google").fetchSemanticsNode().boundsInRoot + " clear " + compose.onNodeWithText("Clear Google Play Store data").fetchSemanticsNode().boundsInRoot)
        for (y in 1300..2000 step 100) {
            val before = "$copied/$registered"
            compose.onRoot().performTouchInput { click(androidx.compose.ui.geometry.Offset(600f, y.toFloat())) }
            compose.waitForIdle()
            val dlg = compose.onAllNodesWithText("Clear Google Play Store data?").fetchSemanticsNodes().isNotEmpty()
            println("PPDBG y=$y before=$before after=$copied/$registered dialog=$dlg")
            if (dlg) compose.onNodeWithText("Cancel").performClick()
            copied = null; registered = 0
        }
    }

    @Test fun clearingAsksFirst() {
        show(PlayProtectUi(gms, GsfId.Available("1", "1"), ClearMethod.DIRECT))
        compose.onNodeWithText("Clear Google Play Store data").performScrollTo().performClick()
        assertEquals(0, clears)
        compose.onNodeWithText("Clear Google Play Store data?").assertExists()
        compose.onNodeWithText("Google Services Framework are not touched", substring = true).assertExists()
        compose.onNodeWithText("Cancel").performClick()
        assertEquals(0, clears)
        compose.onNodeWithText("Clear Google Play Store data").performScrollTo().performClick()
        compose.onNodeWithText("Clear data").performClick()
        compose.runOnIdle { assertEquals(1, clears) }
    }

    @Test fun appInfoFallbackIsNamedInTheDialog() {
        show(PlayProtectUi(gms, GsfId.Available("1", "1"), ClearMethod.APP_INFO))
        compose.onNodeWithText("Clear Google Play Store data").performScrollTo().performClick()
        compose.onNodeWithText("Open App info").assertHasClickAction()
    }

    @Test fun unavailableIdOffersRetry() {
        show(PlayProtectUi(gms, GsfId.Unavailable(Reason.DENIED), ClearMethod.APP_INFO))
        compose.onNodeWithText(PlayProtect.NOT_AVAILABLE_YET).assertExists()
        compose.onNodeWithText("Copy GSF Android ID").assertDoesNotExist()
        compose.onNodeWithText("Retry").performClick()
        compose.runOnIdle { assertEquals(1, retries) }
    }
}
