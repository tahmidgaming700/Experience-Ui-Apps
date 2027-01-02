package com.experience.setupwizard

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.experience.setupwizard.model.LanguageOption
import com.experience.setupwizard.model.LocaleCatalog
import com.experience.setupwizard.model.NetworkStatus
import com.experience.setupwizard.model.SetupFlow
import com.experience.setupwizard.model.SetupPage
import com.experience.setupwizard.system.SetupCompletion
import com.experience.setupwizard.system.SystemSetup
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import java.util.Locale

/** Result of the final step. */
sealed interface Completion {
    data object Idle : Completion
    data object Running : Completion
    data class Done(val failures: List<String>) : Completion
}

/**
 * EarthOS setup wizard state. Page and choices live in [SavedStateHandle], so they
 * survive the activity being recreated by the locale change the wizard applies, and
 * process death. The wizard mutates the device only through [SystemSetup]; everything
 * here is plain state, so the whole flow is unit-testable on the JVM.
 */
class SetupViewModel(
    private val handle: SavedStateHandle,
    private val system: SystemSetup,
    private val localeTags: Array<String>,
) : ViewModel() {

    /** The two EarthOS add-ons are optional apps; a missing one drops its step. */
    val faceUnlockInstalled: Boolean = system.isInstalled(FACE_UNLOCK_PACKAGE)
    val intelligenceInstalled: Boolean = system.isInstalled(INTELLIGENCE_PACKAGE)

    /** The pages this device shows. */
    val flow: SetupFlow = SetupFlow.of(faceUnlock = faceUnlockInstalled, intelligence = intelligenceInstalled)

    private val pageFlow = MutableStateFlow(flow.fromName(handle[KEY_PAGE]))
    val page: StateFlow<SetupPage> = pageFlow.asStateFlow()

    val languages: List<LanguageOption> = LocaleCatalog.languages(localeTags)

    private val _languageTag = MutableStateFlow(handle[KEY_LANGUAGE] ?: LocaleCatalog.languageTagOf(Locale.getDefault()))
    val languageTag: StateFlow<String> = _languageTag.asStateFlow()

    private val _region = MutableStateFlow(handle[KEY_REGION] ?: Locale.getDefault().country)
    val region: StateFlow<String> = _region.asStateFlow()

    private val _network = MutableStateFlow(NetworkStatus.OFFLINE)
    val network: StateFlow<NetworkStatus> = _network.asStateFlow()

    private val _deviceSecure = MutableStateFlow(false)
    val deviceSecure: StateFlow<Boolean> = _deviceSecure.asStateFlow()

    /** Set once the user opens the Face Unlock enrolment; persisted so the step reads "enrolled". */
    private val _faceEnrollStarted = MutableStateFlow(handle[KEY_FACE] ?: false)
    val faceEnrollStarted: StateFlow<Boolean> = _faceEnrollStarted.asStateFlow()

    /** Set once the user opens EarthOS Intelligence onboarding. */
    private val _intelligenceStarted = MutableStateFlow(handle[KEY_INTELLIGENCE] ?: false)
    val intelligenceStarted: StateFlow<Boolean> = _intelligenceStarted.asStateFlow()

    /** One-shot error/info to show in a snackbar. */
    private val _message = MutableStateFlow<String?>(null)
    val message: StateFlow<String?> = _message.asStateFlow()

    private val _completion = MutableStateFlow<Completion>(Completion.Idle)
    val completion: StateFlow<Completion> = _completion.asStateFlow()

    init {
        refresh()
    }

    /** Re-reads the live system values the wizard shows (network, screen-lock state). */
    fun refresh() {
        _network.value = system.networkStatus()
        _deviceSecure.value = system.isDeviceSecure()
    }

    fun refreshNetwork() { _network.value = system.networkStatus() }

    fun regions() = LocaleCatalog.regions(localeTags, _languageTag.value)

    private fun report(result: Result<Unit>): Boolean {
        result.exceptionOrNull()?.let { _message.value = it.message }
        return result.isSuccess
    }

    fun consumeMessage() { _message.value = null }
    fun showMessage(text: String) { _message.value = text }

    // --- Navigation -----------------------------------------------------------------

    private fun go(target: SetupPage) {
        pageFlow.value = target
        handle[KEY_PAGE] = target.name
    }

    fun next() {
        val current = pageFlow.value
        go(flow.next(current))
        // Apply the locale after moving on: the configuration change recreates the
        // activity, which then restores the new page from the saved state.
        if (current == SetupPage.LANGUAGE) applyLocale()
    }

    fun back() {
        if (!pageFlow.value.isFirst) go(flow.previous(pageFlow.value))
    }

    fun skip() = go(flow.next(pageFlow.value))

    // --- Language & region ----------------------------------------------------------

    fun selectLanguage(tag: String) {
        _languageTag.value = tag
        handle[KEY_LANGUAGE] = tag
        // Keep the region only if the system offers it for the new language.
        val offered = LocaleCatalog.regions(localeTags, tag)
        if (offered.none { it.country == _region.value }) {
            selectRegion(offered.firstOrNull()?.country ?: "")
        }
    }

    fun selectRegion(country: String) {
        _region.value = country
        handle[KEY_REGION] = country
    }

    fun chosenLocale(): Locale = LocaleCatalog.compose(_languageTag.value, _region.value.ifEmpty { null })

    private fun applyLocale() {
        val locale = chosenLocale()
        if (locale != Locale.getDefault()) report(system.applyLocale(locale))
    }

    // --- Security / Face Unlock / Intelligence --------------------------------------

    /** Re-reads whether a PIN/pattern/password is now set (after returning from Settings). */
    fun refreshSecurity() { _deviceSecure.value = system.isDeviceSecure() }

    fun onFaceEnrollStarted() {
        _faceEnrollStarted.value = true
        handle[KEY_FACE] = true
    }

    fun onIntelligenceStarted() {
        _intelligenceStarted.value = true
        handle[KEY_INTELLIGENCE] = true
    }

    // --- Start & finish -------------------------------------------------------------

    fun isProvisioned() = system.isProvisioned()

    fun onStarted() {
        system.setStatusBarExpansionDisabled(true) // best effort; failure is harmless
    }

    fun finish() {
        if (_completion.value == Completion.Running) return
        _completion.value = Completion.Running
        viewModelScope.launch {
            _completion.value = Completion.Done(SetupCompletion(system).run())
        }
    }

    companion object {
        /** EarthOS Face Unlock (camera look-to-unlock) and its enrolment activity. */
        const val FACE_UNLOCK_PACKAGE = "com.experience.faceunlock"
        const val FACE_UNLOCK_ENROLL_ACTIVITY = "com.experience.faceunlock.EnrollActivity"
        /** EarthOS Intelligence (Claude-powered assistant). */
        const val INTELLIGENCE_PACKAGE = "com.experience.intelligence"

        private const val KEY_PAGE = "page"
        private const val KEY_LANGUAGE = "language"
        private const val KEY_REGION = "region"
        private const val KEY_FACE = "face_started"
        private const val KEY_INTELLIGENCE = "intelligence_started"
    }
}
