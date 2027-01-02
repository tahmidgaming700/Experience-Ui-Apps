package com.experience.intelligence.data

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey

/**
 * Android Keystore-backed [KeyValueStore]. The backing file is an EncryptedSharedPreferences whose
 * master key lives in the hardware-backed Android Keystore (AES-256-GCM), so the owner's API key is
 * encrypted at rest and never leaves the device. This is the only place the key is persisted.
 *
 * Nothing here ships a key: the store is created empty and is written only when the owner enters
 * their own key in onboarding / settings.
 */
class SecureStore private constructor(private val prefs: SharedPreferences) : KeyValueStore {

    override fun getString(key: String): String? = prefs.getString(key, null)

    override fun putString(key: String, value: String) {
        prefs.edit().putString(key, value).apply()
    }

    override fun remove(key: String) {
        prefs.edit().remove(key).apply()
    }

    companion object {
        private const val FILE = "intelligence_secure"

        fun create(context: Context): SecureStore {
            val app = context.applicationContext
            val masterKey = MasterKey.Builder(app)
                .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
                .build()
            val prefs = EncryptedSharedPreferences.create(
                app,
                FILE,
                masterKey,
                EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
                EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
            )
            return SecureStore(prefs)
        }

        /** Convenience: the [ApiKeyStore] backed by encrypted storage on this device. */
        fun apiKeyStore(context: Context): ApiKeyStore = ApiKeyStore(create(context))
    }
}
