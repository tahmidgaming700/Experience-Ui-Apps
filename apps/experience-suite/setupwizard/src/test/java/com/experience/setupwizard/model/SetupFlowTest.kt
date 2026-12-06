package com.experience.setupwizard.model

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SetupFlowTest {
    private val plain = SetupFlow.of(googleAccount = false)
    private val google = SetupFlow.of(googleAccount = true)

    @Test fun nextAndPreviousStopAtEnds() {
        assertEquals(SetupPage.WELCOME, plain.previous(SetupPage.WELCOME))
        assertEquals(SetupPage.DONE, plain.next(SetupPage.DONE))
        assertEquals(SetupPage.REGION, plain.next(SetupPage.LANGUAGE))
    }

    @Test fun progressAndSteps() {
        assertEquals(0f, plain.progress(SetupPage.WELCOME))
        assertEquals(1f, plain.progress(SetupPage.DONE))
        assertEquals(9, plain.stepCount)
        assertEquals(1, plain.step(SetupPage.LANGUAGE))
        assertEquals(9, plain.step(SetupPage.NAVIGATION))
        assertEquals(10, google.stepCount)
        assertEquals(10, google.step(SetupPage.NAVIGATION))
    }

    @Test fun googleStepFollowsWifiOnlyWhenAvailable() {
        assertFalse(SetupPage.GOOGLE_ACCOUNT in plain)
        assertEquals(SetupPage.DATE_TIME, plain.next(SetupPage.WIFI))
        assertEquals(SetupPage.WIFI, plain.previous(SetupPage.DATE_TIME))

        assertTrue(SetupPage.GOOGLE_ACCOUNT in google)
        assertEquals(SetupPage.GOOGLE_ACCOUNT, google.next(SetupPage.WIFI))
        assertEquals(SetupPage.DATE_TIME, google.next(SetupPage.GOOGLE_ACCOUNT))
        assertEquals(SetupPage.WIFI, google.previous(SetupPage.GOOGLE_ACCOUNT))
        // Before every Experience personalisation step.
        val i = google.pages.indexOf(SetupPage.GOOGLE_ACCOUNT)
        listOf(SetupPage.DATE_TIME, SetupPage.PRIVACY, SetupPage.COPY_DATA, SetupPage.ACCOUNTS, SetupPage.NAVIGATION)
            .forEach { assertTrue(it.name, google.pages.indexOf(it) > i) }
        assertTrue(SetupPage.GOOGLE_ACCOUNT.skippable)
    }

    @Test fun fromNameFallsBackToWelcome() {
        assertEquals(SetupPage.WIFI, plain.fromName("WIFI"))
        assertEquals(SetupPage.WELCOME, plain.fromName("bogus"))
        assertEquals(SetupPage.WELCOME, plain.fromName(null))
    }

    @Test fun savedGoogleStepMapsToNextPageWhenGmsIsGone() {
        assertEquals(SetupPage.GOOGLE_ACCOUNT, google.fromName("GOOGLE_ACCOUNT"))
        assertEquals(SetupPage.DATE_TIME, plain.fromName("GOOGLE_ACCOUNT"))
    }
}
