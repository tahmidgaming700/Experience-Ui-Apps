package com.experience.setupwizard.model

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SetupFlowTest {
    private val full = SetupFlow.of()
    private val noFace = SetupFlow.of(faceUnlock = false)
    private val noAddons = SetupFlow.of(faceUnlock = false, intelligence = false)

    @Test fun fullFlowRunsWelcomeToFinishInOrder() {
        assertEquals(
            listOf(
                SetupPage.WELCOME, SetupPage.LANGUAGE, SetupPage.NETWORK, SetupPage.SECURITY,
                SetupPage.FACE_UNLOCK, SetupPage.INTELLIGENCE, SetupPage.FINISH,
            ),
            full.pages,
        )
        assertTrue(SetupPage.WELCOME.isFirst)
        assertTrue(SetupPage.FINISH.isLast)
    }

    @Test fun nextAndPreviousStopAtEnds() {
        assertEquals(SetupPage.WELCOME, full.previous(SetupPage.WELCOME))
        assertEquals(SetupPage.FINISH, full.next(SetupPage.FINISH))
        assertEquals(SetupPage.LANGUAGE, full.next(SetupPage.WELCOME))
        assertEquals(SetupPage.SECURITY, full.next(SetupPage.NETWORK))
        assertEquals(SetupPage.NETWORK, full.previous(SetupPage.SECURITY))
    }

    @Test fun progressAndSteps() {
        assertEquals(0f, full.progress(SetupPage.WELCOME))
        assertEquals(1f, full.progress(SetupPage.FINISH))
        assertEquals(5, full.stepCount)
        assertEquals(1, full.step(SetupPage.LANGUAGE))
        assertEquals(3, full.step(SetupPage.SECURITY))
        assertEquals(5, full.step(SetupPage.INTELLIGENCE))
    }

    @Test fun skippableStepsAreTheOptionalOnes() {
        assertFalse(SetupPage.WELCOME.skippable)
        assertFalse(SetupPage.LANGUAGE.skippable)
        assertFalse(SetupPage.SECURITY.skippable)
        assertFalse(SetupPage.FINISH.skippable)
        assertTrue(SetupPage.NETWORK.skippable)
        assertTrue(SetupPage.FACE_UNLOCK.skippable)
        assertTrue(SetupPage.INTELLIGENCE.skippable)
    }

    @Test fun missingFaceUnlockAppDropsItsStep() {
        assertFalse(SetupPage.FACE_UNLOCK in noFace)
        assertEquals(6, noFace.pages.size)
        assertEquals(4, noFace.stepCount)
        // Security now advances straight to the Intelligence intro.
        assertEquals(SetupPage.INTELLIGENCE, noFace.next(SetupPage.SECURITY))
        assertEquals(SetupPage.SECURITY, noFace.previous(SetupPage.INTELLIGENCE))
        // A saved Face Unlock page resolves forward to the next page that is in the flow.
        assertEquals(SetupPage.INTELLIGENCE, noFace.resolve(SetupPage.FACE_UNLOCK))
        assertEquals(SetupPage.INTELLIGENCE, noFace.fromName("FACE_UNLOCK"))
    }

    @Test fun missingBothAddonsLeavesFiveSteps() {
        assertFalse(SetupPage.FACE_UNLOCK in noAddons)
        assertFalse(SetupPage.INTELLIGENCE in noAddons)
        assertEquals(
            listOf(SetupPage.WELCOME, SetupPage.LANGUAGE, SetupPage.NETWORK, SetupPage.SECURITY, SetupPage.FINISH),
            noAddons.pages,
        )
        assertEquals(SetupPage.FINISH, noAddons.next(SetupPage.SECURITY))
    }

    @Test fun fromNameFallsBackToWelcome() {
        assertEquals(SetupPage.NETWORK, full.fromName("NETWORK"))
        assertEquals(SetupPage.WELCOME, full.fromName("bogus"))
        assertEquals(SetupPage.WELCOME, full.fromName(null))
    }
}
