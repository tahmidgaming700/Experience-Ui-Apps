package com.experience.setupwizard.model

/**
 * What the device offers for signing in to Google, as read from the package manager and
 * AccountManager. A Vanilla build (no GApps, e.g. LineageOS for the Galaxy Tab S 10.5)
 * has neither, so the Google step is not shown there.
 */
data class GoogleServices(
    /** com.google.android.gms is installed for this user. */
    val playServicesInstalled: Boolean,
    /** ... and not disabled. */
    val playServicesEnabled: Boolean,
    /** Types of the registered account authenticators (AccountManager.getAuthenticatorTypes). */
    val authenticatorTypes: Set<String>,
) {
    companion object {
        val NONE = GoogleServices(playServicesInstalled = false, playServicesEnabled = false, authenticatorTypes = emptySet())
    }
}

/** State of the device's network, as far as signing in is concerned. */
enum class NetworkStatus {
    /** No network at all. Signing in cannot work. */
    OFFLINE,
    /** Connected, but the network has not been validated as reaching the internet (captive portal, no uplink). */
    NO_INTERNET,
    ONLINE,
}

/** Outcome of Google's own sign-in screens, started with AccountManager.addAccount. */
sealed interface GoogleSignIn {
    data object Idle : GoogleSignIn
    data object InProgress : GoogleSignIn
    data class Added(val account: String) : GoogleSignIn
    data object Cancelled : GoogleSignIn
    data class Failed(val reason: String) : GoogleSignIn
}

object GoogleAccountStep {
    const val PLAY_SERVICES_PACKAGE = "com.google.android.gms"
    const val ACCOUNT_TYPE = "com.google"

    /**
     * The Google step is shown only when Google Play services is installed and enabled
     * and an authenticator for "com.google" accounts is registered: then Google's own
     * sign-in UI exists to hand over to.
     */
    fun isAvailable(services: GoogleServices): Boolean =
        services.playServicesInstalled && services.playServicesEnabled && ACCOUNT_TYPE in services.authenticatorTypes

    /**
     * Maps the outcome of the addAccount future: the account name returned in the result
     * bundle (KEY_ACCOUNT_NAME), or the exception AccountManagerFuture.getResult threw.
     * [cancelled] tells whether that exception was an OperationCanceledException (the user
     * backed out of Google's screens).
     */
    fun outcome(accountName: String?, error: Throwable?, cancelled: Boolean): GoogleSignIn = when {
        error != null && cancelled -> GoogleSignIn.Cancelled
        error != null -> GoogleSignIn.Failed(error.message?.takeIf { it.isNotBlank() } ?: error.javaClass.simpleName)
        accountName.isNullOrBlank() -> GoogleSignIn.Failed("Google sign-in finished without returning an account")
        else -> GoogleSignIn.Added(accountName)
    }
}
