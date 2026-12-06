package com.experience.setupwizard.google

import android.accounts.AccountManager
import android.content.Context
import android.content.pm.ApplicationInfo
import android.content.pm.PackageInfo
import androidx.lifecycle.SavedStateHandle
import androidx.test.core.app.ApplicationProvider
import com.experience.setupwizard.SetupViewModel
import com.experience.setupwizard.model.GoogleAccountStep
import com.experience.setupwizard.model.SetupPage
import com.experience.setupwizard.system.AndroidSystemSetup
import com.experience.setupwizard.system.PreviewSystemSetup
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** The Google step's visibility, read through the real PackageManager / AccountManager. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [30])
class GoogleAccountVisibilityTest {
    private val context: Context = ApplicationProvider.getApplicationContext()
    private val tags = arrayOf("en-US")

    private fun installPlayServices(enabled: Boolean = true) {
        val info = PackageInfo().apply {
            packageName = GoogleAccountStep.PLAY_SERVICES_PACKAGE
            applicationInfo = ApplicationInfo().apply {
                packageName = GoogleAccountStep.PLAY_SERVICES_PACKAGE
                this.enabled = enabled
            }
        }
        shadowOf(context.packageManager).installPackage(info)
    }

    private fun registerGoogleAuthenticator() =
        shadowOf(AccountManager.get(context)).addAuthenticator(GoogleAccountStep.ACCOUNT_TYPE)

    private fun flowOf(system: com.experience.setupwizard.system.SystemSetup) =
        SetupViewModel(SavedStateHandle(), system, tags).flow

    @Test fun hiddenWithoutPlayServices() {
        // A stock emulator / a Vanilla build: neither Play services nor a Google authenticator.
        val real = AndroidSystemSetup(context)
        assertFalse(GoogleAccountStep.isAvailable(real.googleServices()))
        assertFalse(SetupPage.GOOGLE_ACCOUNT in flowOf(real))
        // Setup preview (the runtime test's entry point) reads the same and hides the step.
        assertFalse(SetupPage.GOOGLE_ACCOUNT in flowOf(PreviewSystemSetup(real)))
        assertEquals(SetupPage.DATE_TIME, flowOf(real).next(SetupPage.WIFI))
    }

    @Test fun hiddenWithAuthenticatorButNoPlayServices() {
        registerGoogleAuthenticator()
        assertFalse(SetupPage.GOOGLE_ACCOUNT in flowOf(AndroidSystemSetup(context)))
    }

    @Test fun hiddenWithPlayServicesButNoGoogleAuthenticator() {
        installPlayServices()
        val services = AndroidSystemSetup(context).googleServices()
        assertTrue(services.playServicesInstalled)
        assertFalse(GoogleAccountStep.ACCOUNT_TYPE in services.authenticatorTypes)
        assertFalse(SetupPage.GOOGLE_ACCOUNT in flowOf(AndroidSystemSetup(context)))
    }

    @Test fun hiddenWhenPlayServicesIsDisabled() {
        installPlayServices(enabled = false)
        registerGoogleAuthenticator()
        assertFalse(SetupPage.GOOGLE_ACCOUNT in flowOf(AndroidSystemSetup(context)))
    }

    @Test fun shownWithPlayServicesAndGoogleAuthenticator() {
        installPlayServices()
        registerGoogleAuthenticator()
        val real = AndroidSystemSetup(context)
        assertTrue(GoogleAccountStep.isAvailable(real.googleServices()))
        val flow = flowOf(real)
        assertEquals(SetupPage.GOOGLE_ACCOUNT, flow.next(SetupPage.WIFI))
        assertEquals(SetupPage.DATE_TIME, flow.next(SetupPage.GOOGLE_ACCOUNT))
        assertTrue(SetupPage.GOOGLE_ACCOUNT in flowOf(PreviewSystemSetup(real)))
    }
}
