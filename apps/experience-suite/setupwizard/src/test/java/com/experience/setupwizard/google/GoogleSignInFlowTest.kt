package com.experience.setupwizard.google

import androidx.activity.ComponentActivity
import androidx.lifecycle.SavedStateHandle
import com.experience.setupwizard.FakeSystemSetup
import com.experience.setupwizard.SetupViewModel
import com.experience.setupwizard.model.GoogleServices
import com.experience.setupwizard.model.GoogleSignIn
import com.experience.setupwizard.model.NetworkStatus
import com.experience.setupwizard.model.SetupPage
import com.experience.setupwizard.system.PreviewSystemSetup
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [30])
class GoogleSignInFlowTest {
    private val gms = GoogleServices(playServicesInstalled = true, playServicesEnabled = true, authenticatorTypes = setOf("com.google"))
    private val activity = Robolectric.buildActivity(ComponentActivity::class.java).setup().get()

    private fun vm(system: FakeSystemSetup, handle: SavedStateHandle = SavedStateHandle(mapOf("page" to "GOOGLE_ACCOUNT"))) =
        SetupViewModel(handle, if (system.google == GoogleServices.NONE) system else system, arrayOf("en-US"))

    @Test fun signInShowsTheReturnedAccountAndSurvivesRecreation() {
        val system = FakeSystemSetup(google = gms)
        val handle = SavedStateHandle(mapOf("page" to "GOOGLE_ACCOUNT"))
        val model = vm(system, handle)
        assertEquals(SetupPage.GOOGLE_ACCOUNT, model.page.value)

        model.signInToGoogle(activity)
        assertEquals(GoogleSignIn.InProgress, model.google.value.signIn)
        assertEquals(listOf("google-sign-in"), system.calls)
        model.signInToGoogle(activity) // a second tap while Google's screen is up does nothing
        assertEquals(1, system.calls.count { it == "google-sign-in" })

        system.pendingSignIn!!(GoogleSignIn.Added("me@gmail.com"))
        assertEquals(GoogleSignIn.Added("me@gmail.com"), model.google.value.signIn)
        assertEquals(listOf("me@gmail.com"), model.google.value.accounts)
        assertEquals(listOf("me@gmail.com (Google)"), model.accountsAdded.value) // Done page summary

        val recreated = vm(system, handle)
        assertEquals(listOf("me@gmail.com"), recreated.google.value.accounts)
        model.next()
        assertEquals(SetupPage.DATE_TIME, model.page.value)
    }

    @Test fun cancelAndFailureAreShownAndCanBeRetriedOrSkipped() {
        val system = FakeSystemSetup(google = gms)
        val model = vm(system)
        model.signInToGoogle(activity)
        system.pendingSignIn!!(GoogleSignIn.Cancelled)
        assertEquals(GoogleSignIn.Cancelled, model.google.value.signIn)
        assertTrue(model.google.value.accounts.isEmpty())

        model.signInToGoogle(activity)
        system.pendingSignIn!!(GoogleSignIn.Failed("Network error"))
        assertEquals(GoogleSignIn.Failed("Network error"), model.google.value.signIn)
        assertTrue(model.accountsAdded.value.isEmpty())

        model.skip()
        assertEquals(SetupPage.DATE_TIME, model.page.value)
    }

    @Test fun offlineDoesNotStartSignInAndOffersWifi() {
        val system = FakeSystemSetup(google = gms, network = NetworkStatus.OFFLINE)
        val model = vm(system)
        assertEquals(NetworkStatus.OFFLINE, model.google.value.network)
        model.signInToGoogle(activity)
        assertEquals(GoogleSignIn.Idle, model.google.value.signIn)
        assertTrue(system.calls.isEmpty())
        model.backTo(SetupPage.WIFI)
        assertEquals(SetupPage.WIFI, model.page.value)

        system.network = NetworkStatus.ONLINE
        model.refreshNetwork()
        assertEquals(NetworkStatus.ONLINE, model.google.value.network)
    }

    @Test fun failureToStartIsReported() {
        val system = FakeSystemSetup(google = gms, failing = setOf("google-sign-in"))
        val model = vm(system)
        model.signInToGoogle(activity)
        assertEquals(GoogleSignIn.Idle, model.google.value.signIn)
        assertEquals("Couldn't google-sign-in", model.message.value)
    }

    @Test fun accountsVisibleOnTheDeviceAreListed() {
        val model = vm(FakeSystemSetup(google = gms, visibleGoogleAccounts = listOf("already@gmail.com")))
        assertEquals(listOf("already@gmail.com"), model.google.value.accounts)
    }

    @Test fun previewNeverStartsARealSignIn() {
        val real = FakeSystemSetup(google = gms)
        val model = SetupViewModel(SavedStateHandle(mapOf("page" to "GOOGLE_ACCOUNT")), PreviewSystemSetup(real), arrayOf("en-US"))
        assertEquals(SetupPage.GOOGLE_ACCOUNT, model.page.value)
        model.signInToGoogle(activity)
        assertEquals(GoogleSignIn.Idle, model.google.value.signIn)
        assertEquals(PreviewSystemSetup.PREVIEW_SIGN_IN, model.message.value)
        assertTrue("no real sign-in: ${real.calls}", "google-sign-in" !in real.calls)
        assertNull(real.pendingSignIn)
    }

    @Test fun withoutGmsASavedGoogleStepResumesOnTheNextPage() {
        val model = vm(FakeSystemSetup())
        assertEquals(SetupPage.DATE_TIME, model.page.value)
    }
}
