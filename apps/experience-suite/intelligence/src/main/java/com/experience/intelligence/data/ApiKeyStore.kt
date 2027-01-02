package com.experience.intelligence.data

/**
 * The owner's Anthropic API key, kept in a [KeyValueStore] (encrypted on device — see
 * [SecureStore]). This wrapper holds the pure logic: validation, trimming, presence, and a masked
 * form for display. No key is ever hardcoded, defaulted, or committed — the store starts empty and
 * the UI prompts the owner to add their own. Unit-tested against an in-memory [KeyValueStore].
 */
class ApiKeyStore(private val store: KeyValueStore) {

    /** The stored key, or null if none is set (blank is treated as none). */
    fun getKey(): String? = store.getString(KEY)?.trim()?.takeIf { it.isNotEmpty() }

    /** True when a usable key is present. */
    fun hasKey(): Boolean = getKey() != null

    /**
     * Stores [raw] (trimmed) if it looks like a key, and returns true; returns false without
     * storing when it is blank or clearly not an Anthropic key. Callers show the onboarding error
     * on false. The check is lenient on purpose (key formats can change) — it only rejects the
     * obviously-wrong so a stray paste is not saved.
     */
    fun setKey(raw: String): Boolean {
        val candidate = raw.trim()
        if (!looksValid(candidate)) return false
        store.putString(KEY, candidate)
        return true
    }

    /** Forgets the key. */
    fun clear() = store.remove(KEY)

    /**
     * A masked form for display: keeps the first 8 and last 4 characters, hiding the middle.
     * Never returns the full secret. Empty string when no key is set.
     */
    fun maskedKey(): String {
        val k = getKey() ?: return ""
        if (k.length <= 12) return "•".repeat(k.length)
        val head = k.take(8)
        val tail = k.takeLast(4)
        return "$head…$tail"
    }

    companion object {
        private const val KEY = "anthropic_api_key"

        /** Lenient shape check: Anthropic keys start with "sk-ant-" and are not trivially short. */
        fun looksValid(candidate: String): Boolean {
            val c = candidate.trim()
            return c.startsWith("sk-ant-") && c.length >= 20 && c.none { it.isWhitespace() }
        }
    }
}
