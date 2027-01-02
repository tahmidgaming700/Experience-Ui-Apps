package com.experience.intelligence.data

/**
 * Minimal string key-value store. The real implementation ([SecureStore]) is Android
 * Keystore-backed EncryptedSharedPreferences; tests supply an in-memory fake. Keeping [ApiKeyStore]
 * on top of this interface lets the key-handling logic be unit-tested without Android or the
 * keystore.
 */
interface KeyValueStore {
    fun getString(key: String): String?
    fun putString(key: String, value: String)
    fun remove(key: String)
}
