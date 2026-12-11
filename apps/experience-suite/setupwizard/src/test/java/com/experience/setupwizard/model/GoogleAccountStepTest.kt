package com.experience.setupwizard.model

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.IOException

class GoogleAccountStepTest {
    private fun services(installed: Boolean = true, enabled: Boolean = true, vararg types: String = arrayOf("com.google")) =
        GoogleServices(installed, enabled, types.toSet())

    @Test fun shownWithPlayServicesAndGoogleAuthenticator() {
        assertTrue(GoogleAccountStep.isAvailable(services()))
        assertTrue(GoogleAccountStep.isAvailable(services(types = arrayOf("org.lineageos.foo", "com.google"))))
    }

    @Test fun hiddenOnVanillaAndIncompleteGms() {
        assertFalse(GoogleAccountStep.isAvailable(GoogleServices.NONE)) // e.g. chagalllte LineageOS, stock emulator
        assertFalse(GoogleAccountStep.isAvailable(services(installed = false)))
        assertFalse(GoogleAccountStep.isAvailable(services(enabled = false)))
        assertFalse(GoogleAccountStep.isAvailable(services(types = arrayOf())))
        assertFalse(GoogleAccountStep.isAvailable(services(types = arrayOf("com.google.work", "com.example"))))
        // An authenticator alone (no Play services) is not enough.
        assertFalse(GoogleAccountStep.isAvailable(services(installed = false, enabled = false)))
    }

    @Test fun outcomeOfAddAccount() {
        assertEquals(GoogleSignIn.Added("me@gmail.com"), GoogleAccountStep.outcome("me@gmail.com", null, cancelled = false))
        assertEquals(GoogleSignIn.Cancelled, GoogleAccountStep.outcome(null, RuntimeException("cancelled"), cancelled = true))
        assertEquals(GoogleSignIn.Failed("network down"), GoogleAccountStep.outcome(null, IOException("network down"), cancelled = false))
        assertEquals(GoogleSignIn.Failed("IOException"), GoogleAccountStep.outcome(null, IOException(), cancelled = false))
        assertTrue(GoogleAccountStep.outcome(null, null, cancelled = false) is GoogleSignIn.Failed)
        assertTrue(GoogleAccountStep.outcome("", null, cancelled = false) is GoogleSignIn.Failed)
    }
}
