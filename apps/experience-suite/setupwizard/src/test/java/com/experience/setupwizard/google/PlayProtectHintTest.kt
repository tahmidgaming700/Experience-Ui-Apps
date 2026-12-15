package com.experience.setupwizard.google

import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.runtime.Composable
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.lifecycle.SavedStateHandle
import com.experience.design.theme.ExperienceTheme
import com.experience.setupwizard.FakeSystemSetup
import com.experience.setupwizard.GoogleAccountState
import com.experience.setupwizard.SetupViewModel
import com.experience.setupwizard.model.GoogleAccountStep
import com.experience.setupwizard.model.GoogleServices
import com.experience.setupwizard.model.GsfId
import com.experience.setupwizard.model.NetworkStatus
import com.experience.setupwizard.model.PlayProtectHint
import com.experience.setupwizard.ui.pages.GoogleAccountContent
import kotlinx.coroutines.Dispatchers
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.io.FileOutputStream
import java.util.concurrent.TimeUnit

/** The Google step's optional "isn't Play Protect certified" hint. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [30], qualifiers = "w411dp-h891dp-port-xxhdpi")
class PlayProtectHintTest {
    @get:Rule val compose = createComposeRule()

    private val gms = GoogleServices(playServicesInstalled = true, playServicesEnabled = true, authenticatorTypes = setOf(GoogleAccountStep.ACCOUNT_TYPE))
    private val id = GsfId.Available("3958210374859362710", "36ee635d4bc21196")

    // --- Model --------------------------------------------------------------------------

    @Test fun parsesTheGsfId() {
        assertEquals(id, PlayProtectHint.parseAndroidId("3958210374859362710"))
        assertEquals(GsfId.Available("-1", "ffffffffffffffff"), PlayProtectHint.parseAndroidId("-1"))
        listOf(null, "", "0", "nope").forEach { assertEquals(GsfId.Unavailable, PlayProtectHint.parseAndroidId(it)) }
    }

    @Test fun notAvailableTextFitsSetup() {
        // Play Store can't be opened from inside setup, so the hint mustn't ask for it.
        assertFalse(PlayProtectHint.NOT_AVAILABLE_YET.contains("Play Store"))
        assertTrue(PlayProtectHint.NOT_AVAILABLE_YET.contains("Settings > Play Protect certification"))
    }

    @Test fun hideDropsTheIdAndShowReadsAgain() {
        val system = FakeSystemSetup(google = gms, gsfId = id)
        val model = vm(system)
        model.showGsfId()
        model.hideGsfId()
        assertNull(model.google.value.gsfId)
        system.gsfId = GsfId.Unavailable
        model.showGsfId()
        assertEquals(GsfId.Unavailable, model.google.value.gsfId)
    }

    @Test fun visibleOnlyWithGoogleApps() {
        assertTrue(PlayProtectHint.isVisible(gms))
        assertFalse(PlayProtectHint.isVisible(GoogleServices.NONE))
        assertFalse(PlayProtectHint.isVisible(gms.copy(playServicesEnabled = false)))
    }

    // --- ViewModel ----------------------------------------------------------------------

    private fun vm(system: FakeSystemSetup) = SetupViewModel(SavedStateHandle(), system, arrayOf("en-US"), io = Dispatchers.Unconfined)

    @Test fun hintStateFollowsGoogleApps() {
        assertFalse(vm(FakeSystemSetup()).google.value.playProtectHint)
        val model = vm(FakeSystemSetup(google = gms, gsfId = id))
        assertTrue(model.google.value.playProtectHint)
        // Collapsed until asked: setup never reads the ID by itself.
        assertFalse(model.google.value.gsfIdShown)
        assertNull(model.google.value.gsfId)
        model.showGsfId()
        assertTrue(model.google.value.gsfIdShown)
        assertEquals(id, model.google.value.gsfId)
        model.hideGsfId()
        assertFalse(model.google.value.gsfIdShown)
    }

    @Test fun vanillaNeverReads() {
        val model = vm(FakeSystemSetup(google = GoogleServices.NONE, gsfId = id))
        model.showGsfId()
        assertFalse(model.google.value.gsfIdShown)
        assertNull(model.google.value.gsfId)
    }

    @Test fun retryReadsAgain() {
        val system = FakeSystemSetup(google = gms, gsfId = GsfId.Unavailable)
        val model = vm(system)
        model.showGsfId()
        assertEquals(GsfId.Unavailable, model.google.value.gsfId)
        system.gsfId = id
        model.showGsfId()
        assertEquals(id, model.google.value.gsfId)
    }

    // --- UI -----------------------------------------------------------------------------

    private var shows = 0
    private var hides = 0
    private var signIns = 0
    private var copied: String? = null

    private fun show(state: GoogleAccountState) = compose.setContent {
        ExperienceTheme {
            GoogleAccountContent(state, onSignIn = { signIns++ }, onWifi = {}, onShowGsfId = { shows++ }, onHideGsfId = { hides++ }, onCopyGsfId = { copied = it })
        }
    }

    @Test fun hiddenWithoutGoogleApps() {
        show(GoogleAccountState(network = NetworkStatus.ONLINE, playProtectHint = false))
        compose.onNodeWithText(PlayProtectHint.TITLE).assertDoesNotExist()
        compose.onNodeWithText("Sign in").assertExists()
    }

    @Test fun collapsedHintDoesNotGetInTheWay() {
        show(GoogleAccountState(network = NetworkStatus.ONLINE, playProtectHint = true))
        compose.onNodeWithText("Sign in").performClick()
        assertEquals(1, signIns)
        compose.onNodeWithText(PlayProtectHint.TITLE).performScrollTo().performClick()
        assertEquals(1, shows)
        compose.onNodeWithText("GSF Android ID").assertDoesNotExist()
    }

    @Test fun shownIdCanBeCopied() {
        show(GoogleAccountState(network = NetworkStatus.ONLINE, playProtectHint = true, gsfIdShown = true, gsfId = id))
        compose.onNodeWithText("3958210374859362710").assertExists()
        compose.onNodeWithText("Copy ID").performScrollTo().performClick()
        assertEquals("3958210374859362710", copied)
        compose.onNodeWithText(PlayProtectHint.SETTINGS_POINTER).assertExists()
        compose.onNodeWithText(PlayProtectHint.TITLE).performScrollTo().performClick()
        assertEquals(1, hides)
    }

    @Test fun unavailableIdOffersRetry() {
        show(GoogleAccountState(network = NetworkStatus.ONLINE, playProtectHint = true, gsfIdShown = true, gsfId = GsfId.Unavailable))
        compose.onNodeWithText(PlayProtectHint.NOT_AVAILABLE_YET).assertExists()
        compose.onNodeWithText("Retry").performScrollTo().performClick()
        assertEquals(1, shows)
    }

    @Test fun offlineStillShowsTheHint() {
        show(GoogleAccountState(network = NetworkStatus.OFFLINE, playProtectHint = true))
        compose.onNodeWithText("You're offline").assertExists()
        compose.onNodeWithText(PlayProtectHint.TITLE).assertExists()
    }

    // --- Preview renders ----------------------------------------------------------------

    private val outDir = File(System.getenv("EXPERIENCE_PREVIEW_DIR") ?: System.getProperty("java.io.tmpdir"))

    private fun render(name: String, content: @Composable () -> Unit) {
        val activity = Robolectric.buildActivity(ComponentActivity::class.java).setup().get()
        val view = ComposeView(activity).apply { setContent(content) }
        activity.setContentView(view)
        val m = activity.resources.displayMetrics
        val decor: View = activity.window.decorView
        repeat(4) {
            shadowOf(Looper.getMainLooper()).idleFor(600, TimeUnit.MILLISECONDS)
            decor.measure(
                View.MeasureSpec.makeMeasureSpec(m.widthPixels, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(m.heightPixels, View.MeasureSpec.EXACTLY),
            )
            decor.layout(0, 0, m.widthPixels, m.heightPixels)
        }
        val bmp = Bitmap.createBitmap(m.widthPixels, m.heightPixels, Bitmap.Config.ARGB_8888)
        decor.draw(Canvas(bmp))
        outDir.mkdirs()
        FileOutputStream(File(outDir, "$name.png")).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    @Test fun renders() {
        val expanded = GoogleAccountState(network = NetworkStatus.ONLINE, playProtectHint = true, gsfIdShown = true, gsfId = id)
        render("setup_google_play_protect_light") { ExperienceTheme(darkTheme = false) { GoogleAccountContent(expanded, {}, {}) } }
        render("setup_google_play_protect_dark") { ExperienceTheme(darkTheme = true) { GoogleAccountContent(expanded, {}, {}) } }
        render("setup_google_play_protect_collapsed_light") {
            ExperienceTheme(darkTheme = false) { GoogleAccountContent(GoogleAccountState(network = NetworkStatus.ONLINE, playProtectHint = true), {}, {}) }
        }
    }
}
