package com.experience.intelligence

import com.experience.intelligence.data.ApiKeyStore
import com.experience.intelligence.data.KeyValueStore
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Unit tests for the API-key store wrapper, driven by an in-memory [KeyValueStore] fake (no Android
 * Keystore, no EncryptedSharedPreferences, no network). They prove the validation, trimming,
 * presence, masking and clear logic that sits above the encrypted backing store on device.
 */
class ApiKeyStoreTest {

    /** Stands in for EncryptedSharedPreferences. */
    private class FakeStore : KeyValueStore {
        val map = HashMap<String, String>()
        override fun getString(key: String): String? = map[key]
        override fun putString(key: String, value: String) { map[key] = value }
        override fun remove(key: String) { map.remove(key) }
    }

    private val sampleKey = "sk-ant-api03-" + "a".repeat(40)

    @Test fun startsEmpty() {
        val store = ApiKeyStore(FakeStore())
        assertFalse(store.hasKey())
        assertNull(store.getKey())
        assertEquals("", store.maskedKey())
    }

    @Test fun savesAndReadsBackAValidKey() {
        val store = ApiKeyStore(FakeStore())
        assertTrue(store.setKey(sampleKey))
        assertTrue(store.hasKey())
        assertEquals(sampleKey, store.getKey())
    }

    @Test fun trimsSurroundingWhitespaceOnSave() {
        val fake = FakeStore()
        val store = ApiKeyStore(fake)
        assertTrue(store.setKey("   $sampleKey\n"))
        assertEquals(sampleKey, store.getKey())
    }

    @Test fun rejectsNonAnthropicOrBlankKeys() {
        val store = ApiKeyStore(FakeStore())
        assertFalse(store.setKey(""))
        assertFalse(store.setKey("   "))
        assertFalse(store.setKey("hunter2"))
        assertFalse(store.setKey("sk-proj-not-anthropic"))
        assertFalse(store.setKey("sk-ant-")) // too short
        assertFalse(store.hasKey())
    }

    @Test fun rejectsKeyWithInternalWhitespace() {
        assertFalse(ApiKeyStore.looksValid("sk-ant-api03-aaaa bbbb cccc dddd"))
    }

    @Test fun clearForgetsTheKey() {
        val store = ApiKeyStore(FakeStore())
        store.setKey(sampleKey)
        store.clear()
        assertFalse(store.hasKey())
        assertNull(store.getKey())
    }

    @Test fun maskedKeyHidesTheMiddleAndNeverLeaksTheSecret() {
        val store = ApiKeyStore(FakeStore())
        store.setKey(sampleKey)
        val masked = store.maskedKey()
        assertTrue(masked.startsWith("sk-ant-a"))
        assertTrue(masked.endsWith(sampleKey.takeLast(4)))
        assertFalse(masked.contains(sampleKey))
        assertTrue(masked.contains("…"))
    }

    @Test fun blankStoredValueReadsAsNoKey() {
        val fake = FakeStore()
        fake.map["anthropic_api_key"] = "   "
        val store = ApiKeyStore(fake)
        assertFalse(store.hasKey())
        assertNull(store.getKey())
    }
}
