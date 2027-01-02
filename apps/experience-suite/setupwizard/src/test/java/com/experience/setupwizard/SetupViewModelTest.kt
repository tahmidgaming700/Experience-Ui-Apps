package com.experience.setupwizard

import androidx.lifecycle.SavedStateHandle
import com.experience.setupwizard.model.SetupPage
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Locale

class SetupViewModelTest {
    private val tags = arrayOf("en-US", "en-GB", "de-DE", "de-AT", "fr-FR")

    private fun vm(system: FakeSystemSetup = FakeSystemSetup(), handle: SavedStateHandle = SavedStateHandle()) =
        SetupViewModel(handle, system, tags)

    @Test fun navigatesAndPersistsPage() {
        val handle = SavedStateHandle()
        val model = vm(handle = handle)
        assertEquals(SetupPage.WELCOME, model.page.value)
        model.next()
        assertEquals(SetupPage.LANGUAGE, model.page.value)
        // A fresh ViewModel (process death) restores the page from the saved handle.
        assertEquals(SetupPage.LANGUAGE, vm(handle = handle).page.value)
        model.back()
        assertEquals(SetupPage.WELCOME, model.page.value)
        model.back() // cannot leave the first page
        assertEquals(SetupPage.WELCOME, model.page.value)
    }

    @Test fun fullFlowStepsThroughEveryPage() {
        val model = vm()
        assertEquals(
            listOf(
                SetupPage.WELCOME, SetupPage.LANGUAGE, SetupPage.NETWORK, SetupPage.SECURITY,
                SetupPage.FACE_UNLOCK, SetupPage.INTELLIGENCE, SetupPage.FINISH,
            ),
            model.flow.pages,
        )
        repeat(model.flow.pages.size) { model.skip() }
        assertEquals(SetupPage.FINISH, model.page.value) // skip never runs off the end
    }

    @Test fun languageSelectionAppliesLocaleWhenLeavingLanguage() {
        val system = FakeSystemSetup()
        val model = vm(system)
        model.selectLanguage("de")
        assertEquals("DE", model.region.value) // first offered region of the new language
        model.selectRegion("AT")
        model.next() // WELCOME -> LANGUAGE (no locale applied yet)
        assertEquals(SetupPage.LANGUAGE, model.page.value)
        assertEquals(null, system.appliedLocale)
        model.next() // LANGUAGE -> NETWORK, applies the chosen locale
        assertEquals(Locale.forLanguageTag("de-AT"), system.appliedLocale)
        assertEquals(SetupPage.NETWORK, model.page.value)
    }

    @Test fun faceAndIntelligenceFlagsPersistInHandle() {
        val handle = SavedStateHandle()
        val model = vm(handle = handle)
        assertFalse(model.faceEnrollStarted.value)
        assertFalse(model.intelligenceStarted.value)
        model.onFaceEnrollStarted()
        model.onIntelligenceStarted()
        assertTrue(model.faceEnrollStarted.value)
        assertTrue(model.intelligenceStarted.value)
        // Survive recreation.
        val restored = vm(handle = handle)
        assertTrue(restored.faceEnrollStarted.value)
        assertTrue(restored.intelligenceStarted.value)
    }

    @Test fun missingAddonAppsDropTheirSteps() {
        // isInstalled() follows launcherInstalled for every package in the fake.
        val model = vm(FakeSystemSetup(launcherInstalled = false))
        assertFalse(model.faceUnlockInstalled)
        assertFalse(model.intelligenceInstalled)
        assertFalse(SetupPage.FACE_UNLOCK in model.flow)
        assertFalse(SetupPage.INTELLIGENCE in model.flow)
        assertEquals(SetupPage.FINISH, model.flow.next(SetupPage.SECURITY))
    }

    @Test fun reflectsProvisionedAndSecureState() {
        val system = FakeSystemSetup()
        val model = vm(system)
        assertFalse(model.isProvisioned())
        assertFalse(model.deviceSecure.value)
        system.provisioned = true
        system.deviceSecure = true
        model.refresh()
        assertTrue(model.isProvisioned())
        assertTrue(model.deviceSecure.value)
    }

    @Test fun failuresAreSurfacedAsMessages() {
        val system = FakeSystemSetup(failing = setOf("locale"))
        val model = vm(system)
        model.selectLanguage("fr")
        model.selectRegion("FR")
        model.next() // to LANGUAGE
        model.next() // applies locale -> fails -> message
        // Locale.getDefault() in the test JVM is not fr-FR, so applyLocale is attempted and fails.
        assertTrue(system.calls.contains("locale"))
        assertTrue(model.message.value != null)
        model.consumeMessage()
        assertTrue(model.message.value == null)
    }
}
