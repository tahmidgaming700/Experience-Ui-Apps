package com.experience.settings.system

import android.annotation.SuppressLint
import android.app.ActivityManager
import android.content.ContentResolver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.database.Cursor
import android.net.Uri
import android.provider.Settings

/**
 * "This device isn't Play Protect certified": the Google-sanctioned fix for a custom ROM
 * with Google apps is registering the device's Google Services Framework (GSF) Android ID
 * at [REGISTER_URL], then clearing Google Play Store's data and restarting.
 *
 * Nothing here changes how the device identifies itself: no build fingerprint, model or
 * security-patch spoofing, no Play Integrity / SafetyNet workaround, no property writes.
 * It only reads the GSF ID, opens Google's own registration form and (on the ROM, where
 * the platform-signed app holds CLEAR_APP_USER_DATA) clears Play Store's data.
 * On 2.0 the Pixel Experience base itself reports a Pixel identity to Google apps
 * (PixelPropsUtils, upstream); the page discloses that ([identityNote]).
 */
object PlayProtect {
    const val PLAY_SERVICES = "com.google.android.gms"
    const val GSF = "com.google.android.gsf"
    const val PLAY_STORE = "com.android.vending"

    /** GSF's Gservices provider; the "android_id" key holds the device's GSF Android ID (decimal). */
    val GSERVICES_URI: Uri = Uri.parse("content://com.google.android.gsf.gservices")
    const val GSERVICES_KEY = "android_id"
    /** Normal-level permission defined by GSF; declared in the manifest. */
    const val READ_GSERVICES = "com.google.android.providers.gsf.permission.READ_GSERVICES"

    /** Google's registration form for uncertified devices running custom ROMs. */
    const val REGISTER_URL = "https://www.google.com/android/uncertified"

    /** signature|installer: held by the platform-signed ROM copy only. Not privileged, so no privapp entry. */
    const val CLEAR_APP_USER_DATA = "android.permission.CLEAR_APP_USER_DATA"

    const val NOT_AVAILABLE_YET = "Not available yet: connect to the internet, open Play Store once and wait a minute."
    const val NO_PROVIDER_TEXT = "Couldn't reach Google Services Framework. Make sure it's installed and enabled, then retry."
    const val READ_FAILED_TEXT = "Couldn't read the ID from Google Services Framework. Restart the device, then retry."

    // --- Device identity disclosure ---------------------------------------------------

    /** ro.experience.base of Experience UI 2.0 (Pixel Experience 12.1). 1.x images set a human-readable label instead. */
    const val BASE_PE12 = "pe12"

    /** The closing note on 1.x (LineageOS base): nothing in the image changes the device's identity. */
    const val IDENTITY_NOTE =
        "Experience UI doesn't disguise this device as another model or change its security patch level; it only helps you " +
            "register it with Google. Registering doesn't change Play Integrity results, so apps that check them may still refuse to run."

    /**
     * The closing note on 2.0. The Pixel Experience base (upstream, not Experience UI) contains
     * PixelPropsUtils, which reports a Pixel identity to Google Play services, Play Store and some
     * Google apps and blocks hardware key attestation for SafetyNet / Play Integrity, so the 1.x
     * sentence would be false there.
     */
    const val IDENTITY_NOTE_PE12 =
        "The Pixel Experience base of this build reports a Pixel device identity to Google Play services, Play Store and " +
            "some Google apps, and limits key attestation for SafetyNet/Play Integrity. Experience UI doesn't add or change " +
            "this, and doesn't change the security patch level; it only helps you register this device with Google. " +
            "Registering doesn't change Play Integrity results, so apps that check them may still refuse to run."

    /** The note for the image's ro.experience.base ([base]); exact match, so 1.x labels keep [IDENTITY_NOTE]. */
    fun identityNote(base: String): String = if (base.trim() == BASE_PE12) IDENTITY_NOTE_PE12 else IDENTITY_NOTE

    // --- Google apps --------------------------------------------------------------------

    enum class AppState { INSTALLED, DISABLED, MISSING }

    data class GoogleApps(val playServices: AppState, val gsf: AppState, val playStore: AppState) {
        /** Google Play services and GSF present: a GApps build, so certification applies. */
        val hasGms: Boolean get() = playServices != AppState.MISSING && gsf != AppState.MISSING

        companion object {
            val NONE = GoogleApps(AppState.MISSING, AppState.MISSING, AppState.MISSING)
        }
    }

    fun appState(pm: PackageManager, pkg: String): AppState = try {
        @Suppress("DEPRECATION") // getApplicationInfo(String, ApplicationInfoFlags) is API 33+.
        if (pm.getApplicationInfo(pkg, 0).enabled) AppState.INSTALLED else AppState.DISABLED
    } catch (_: PackageManager.NameNotFoundException) {
        AppState.MISSING
    }

    fun googleApps(context: Context): GoogleApps {
        val pm = context.packageManager
        return GoogleApps(appState(pm, PLAY_SERVICES), appState(pm, GSF), appState(pm, PLAY_STORE))
    }

    // --- GSF Android ID -----------------------------------------------------------------

    sealed interface GsfId {
        /** [decimal] is what Google's form asks for; [hex] is the same ID as most ID apps show it. */
        data class Available(val decimal: String, val hex: String) : GsfId
        /** No ID yet (GSF hasn't checked in), the provider is missing, or reading it was refused. */
        data class Unavailable(val reason: Reason) : GsfId
    }

    enum class Reason { NOT_ASSIGNED, NO_PROVIDER, DENIED, ERROR }

    /** What the page says when the ID can't be shown: only "not assigned yet" is fixed by going online. */
    fun unavailableText(reason: Reason): String = when (reason) {
        Reason.NOT_ASSIGNED -> NOT_AVAILABLE_YET
        Reason.NO_PROVIDER -> NO_PROVIDER_TEXT
        Reason.DENIED, Reason.ERROR -> READ_FAILED_TEXT
    }

    /**
     * Parses the provider's "android_id" value. It is a signed 64-bit decimal; "0", blank
     * and non-numbers mean GSF hasn't checked in yet. The hex form is the unsigned 64-bit
     * value, lower case without leading zeros (as GSF ID apps show it).
     */
    fun parseAndroidId(raw: String?): GsfId {
        val text = raw?.trim().orEmpty()
        val id = text.toLongOrNull() ?: text.toULongOrNull()?.toLong()
        if (id == null || id == 0L) return GsfId.Unavailable(Reason.NOT_ASSIGNED)
        return GsfId.Available(decimal = text.trimStart('+'), hex = java.lang.Long.toHexString(id))
    }

    /** Reads the value column of a Gservices cursor (columns: key, value). */
    fun valueOf(cursor: Cursor?): String? = cursor?.use { c ->
        if (!c.moveToFirst() || c.columnCount < 2) null else c.getString(1)
    }

    /**
     * Runs [query] (the Gservices query) and maps its outcome: a null cursor means the
     * provider isn't there; a SecurityException means READ_GSERVICES wasn't granted.
     */
    fun readAndroidId(query: () -> Cursor?): GsfId = try {
        val cursor = query()
        if (cursor == null) GsfId.Unavailable(Reason.NO_PROVIDER) else parseAndroidId(valueOf(cursor))
    } catch (_: SecurityException) {
        GsfId.Unavailable(Reason.DENIED)
    } catch (_: RuntimeException) {
        // IllegalArgumentException (unknown URI) and the like from a missing or broken GSF.
        GsfId.Unavailable(Reason.ERROR)
    }

    /** The real query. Does a binder call into GSF: call it off the main thread. */
    fun readAndroidId(resolver: ContentResolver): GsfId =
        readAndroidId { resolver.query(GSERVICES_URI, null, null, arrayOf(GSERVICES_KEY), null) }

    // --- Clearing Play Store data -------------------------------------------------------

    enum class ClearMethod {
        /** ActivityManager.clearApplicationUserData: the ROM's platform-signed copy. */
        DIRECT,
        /** Play Store's App info screen, where the user taps Storage > Clear storage. */
        APP_INFO,
        /** Play Store isn't installed. */
        UNAVAILABLE,
    }

    fun clearMethod(playStore: AppState, holdsClearPermission: Boolean): ClearMethod = when {
        playStore == AppState.MISSING -> ClearMethod.UNAVAILABLE
        holdsClearPermission -> ClearMethod.DIRECT
        else -> ClearMethod.APP_INFO
    }

    enum class ClearResult { CLEARED, OPENED_APP_INFO, FAILED }

    /**
     * Clears directly when [method] allows it; if that fails (or isn't allowed) opens Play
     * Store's App info instead. [clear] and [openAppInfo] report success. Inline so a
     * caller can run [clear] off the main thread (withContext) and [openAppInfo] on it.
     */
    inline fun clearWithFallback(method: ClearMethod, clear: () -> Boolean, openAppInfo: () -> Boolean): ClearResult = when {
        method == ClearMethod.UNAVAILABLE -> ClearResult.FAILED
        method == ClearMethod.DIRECT && clear() -> ClearResult.CLEARED
        openAppInfo() -> ClearResult.OPENED_APP_INFO
        else -> ClearResult.FAILED
    }

    fun holdsClearPermission(context: Context): Boolean =
        context.checkSelfPermission(CLEAR_APP_USER_DATA) == PackageManager.PERMISSION_GRANTED

    /**
     * Clears Google Play Store's data (never Google Services Framework's: that would give
     * the device a new GSF ID and void the registration). Uses the hidden
     * ActivityManager.clearApplicationUserData(String, IPackageDataObserver) with a null
     * observer (ActivityManagerService accepts null). Returns false when it is missing,
     * refused or failed, so the caller can fall back to [appInfoIntent].
     */
    @SuppressLint("PrivateApi") // Hidden API; the platform-signed ROM copy is exempt from hidden-API checks.
    fun clearPlayStoreData(context: Context): Boolean {
        if (!holdsClearPermission(context)) return false
        return try {
            val am = context.getSystemService(ActivityManager::class.java) ?: return false
            val observer = Class.forName("android.content.pm.IPackageDataObserver")
            val method = ActivityManager::class.java.getMethod("clearApplicationUserData", String::class.java, observer)
            method.invoke(am, PLAY_STORE, null) as? Boolean ?: false
        } catch (_: ReflectiveOperationException) {
            false
        } catch (_: RuntimeException) {
            false
        }
    }

    fun appInfoIntent(pkg: String = PLAY_STORE): Intent =
        Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", pkg, null))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

    fun registerIntent(): Intent =
        Intent(Intent.ACTION_VIEW, Uri.parse(REGISTER_URL))
            .addCategory(Intent.CATEGORY_BROWSABLE)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
}
