package com.experience.setupwizard.google

import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.runtime.Composable
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.test.assertHasClickAction
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.lifecycle.SavedStateHandle
import com.experience.design.theme.ExperienceTheme
import com.experience.setupwizard.FakeSystemSetup
import com.experience.setupwizard.GoogleAccountState
import com.experience.setupwizard.SetupViewModel
import com.experience.setupwizard.model.GoogleServices
import com.experience.setupwizard.model.GoogleSignIn
import com.experience.setupwizard.model.NetworkStatus
import com.experience.setupwizard.ui.SetupScreen
import com.experience.setupwizard.ui.pages.GoogleAccountContent
import org.junit.Assert.assertEquals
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

/**
 * The Google account step's states, asserted through semantics; [renders] also writes
 * PNG previews to $EXPERIENCE_PREVIEW_DIR (design previews, not assertions).
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [30], qualifiers = "w411dp-h891dp-port-xxhdpi")
class GoogleAccountPageTest {
    @get:Rule val compose = createComposeRule()

    private var signIns = 0
    private var wifi = 0

    private fun show(state: GoogleAccountState) = compose.setContent {
        ExperienceTheme { GoogleAccountContent(state, onSignIn = { signIns++ }, onWifi = { wifi++ }) }
    }

    @Test fun onlineOffersGoogleSignIn() {
        show(GoogleAccountState(network = NetworkStatus.ONLINE))
        compose.onNodeWithText("Sign in to Google").assertExists()
        compose.onNodeWithText("Opens Google's sign-in screen").assertExists()
        compose.onNodeWithText("Sign in").assertHasClickAction().performClick()
        assertEquals(1, signIns)
    }

    @Test fun offlineExplainsAndOffersWifi() {
        show(GoogleAccountState(network = NetworkStatus.OFFLINE))
        compose.onNodeWithText("You're offline").assertExists()
        compose.onNodeWithText("Sign in").assertDoesNotExist()
        compose.onNodeWithText("Connect to Wi-Fi").performClick()
        assertEquals(1, wifi)
        assertEquals(0, signIns)
    }

    @Test fun noInternetWarnsButStillAllowsTrying() {
        show(GoogleAccountState(network = NetworkStatus.NO_INTERNET))
        compose.onNodeWithText("No internet access").performClick()
        assertEquals(1, wifi)
        compose.onNodeWithText("Sign in").performClick()
        assertEquals(1, signIns)
    }

    @Test fun signedInShowsTheAccount() {
        show(GoogleAccountState(network = NetworkStatus.ONLINE, signIn = GoogleSignIn.Added("me@gmail.com"), accounts = listOf("me@gmail.com")))
        compose.onNodeWithText("me@gmail.com").assertExists()
        compose.onNodeWithText("Signed in").assertExists()
        compose.onNodeWithText("Add another Google Account").assertHasClickAction()
    }

    @Test fun cancelAndFailureAreExplained() {
        show(GoogleAccountState(network = NetworkStatus.ONLINE, signIn = GoogleSignIn.Cancelled))
        compose.onNodeWithText("Sign-in was cancelled", substring = true).assertExists()
        compose.onNodeWithText("Sign in").assertHasClickAction()
    }

    @Test fun failureIsExplained() {
        show(GoogleAccountState(network = NetworkStatus.ONLINE, signIn = GoogleSignIn.Failed("Network error")))
        compose.onNodeWithText("Couldn't sign in: Network error", substring = true).assertExists()
    }

    // --- Preview renders ------------------------------------------------------------------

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
        val gms = GoogleServices(playServicesInstalled = true, playServicesEnabled = true, authenticatorTypes = setOf("com.google"))
        fun wizard(system: FakeSystemSetup) = SetupViewModel(SavedStateHandle(mapOf("page" to "GOOGLE_ACCOUNT")), system, arrayOf("en-US"))
        val online = wizard(FakeSystemSetup(google = gms))
        render("setupwizard_google_online") { ExperienceTheme { SetupScreen(online, onFinished = {}) } }
        val offline = wizard(FakeSystemSetup(google = gms, network = NetworkStatus.OFFLINE))
        render("setupwizard_google_offline") { ExperienceTheme(darkTheme = true) { SetupScreen(offline, onFinished = {}) } }
        val signedIn = wizard(FakeSystemSetup(google = gms)).apply { onGoogleSignIn(GoogleSignIn.Added("alex.example@gmail.com")) }
        render("setupwizard_google_signed_in") { ExperienceTheme { SetupScreen(signedIn, onFinished = {}) } }
    }
}
