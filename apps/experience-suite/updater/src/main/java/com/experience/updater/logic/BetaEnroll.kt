package com.experience.updater.logic

import java.security.MessageDigest

/**
 * Local-only beta enrolment. EarthOS has no server, so the enrolment ID is derived
 * on the phone from the tester's email: the same email always yields the same ID, and
 * nothing is sent anywhere. The tester re-enters the shown ID to confirm enrolment.
 */
object BetaEnroll {

    /** The owner's public beta contact. Requests are emailed here; the developer issues the ID. */
    const val CONTACT = "tahmidgaming700@gmail.com"

    /** Crockford base32 (no I, L, O, U) — easy to read back and type. */
    private const val ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

    private val EMAIL = Regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$")

    fun normalizeEmail(email: String): String = email.trim().lowercase()

    fun isValidEmail(email: String): Boolean = EMAIL.matches(email.trim())

    /**
     * Deterministic enrolment ID for an email, e.g. `EB-7F3A-9K2Q`.
     * 40 bits of SHA-256(normalised email) → eight Crockford base32 characters.
     */
    fun idFor(email: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(normalizeEmail(email).toByteArray(Charsets.UTF_8))
        var bits = 0L
        for (i in 0 until 5) bits = (bits shl 8) or (digest[i].toLong() and 0xFF) // 40 bits
        val chars = CharArray(8) { i -> ALPHABET[((bits shr ((7 - i) * 5)) and 0x1F).toInt()] }
        val s = String(chars)
        return "EB-${s.substring(0, 4)}-${s.substring(4, 8)}"
    }

    /**
     * A short reference the tester quotes in their request email, e.g. `RQ-4K7P`.
     * Derived from different hash bytes than [idFor], so it never reveals the ID.
     */
    fun requestCode(email: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(normalizeEmail(email).toByteArray(Charsets.UTF_8))
        var bits = 0L
        for (i in 10 until 13) bits = (bits shl 8) or (digest[i].toLong() and 0xFF) // 24 bits, distinct bytes
        val chars = CharArray(4) { i -> ALPHABET[((bits shr ((3 - i) * 5)) and 0x1F).toInt()] }
        return "RQ-" + String(chars)
    }

    /** Letters+digits only, upper-case: ignores the hyphens, spaces and case a tester might type. */
    fun canonical(id: String): String = id.uppercase().filter { it.isLetterOrDigit() }

    /** True when [entered] is the ID generated for [email] (hyphens/spaces/case ignored). */
    fun matches(entered: String, email: String): Boolean =
        canonical(entered).isNotEmpty() && canonical(entered) == canonical(idFor(email))

    /**
     * MASTER admin key for an email, e.g. `AD-7F3A-9K2Q-M4XZ`. Distinct from (and longer than)
     * the beta [idFor]: it hashes a separate "earthos-admin:" domain so the admin ID is never the
     * beta ID, and uses 60 bits → twelve Crockford base32 characters. This is a client-side
     * convenience unlock for the owner's own phone, NOT a security boundary.
     */
    fun adminIdFor(email: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(("earthos-admin:" + normalizeEmail(email)).toByteArray(Charsets.UTF_8))
        var full = 0L
        for (i in 0 until 8) full = (full shl 8) or (digest[i].toLong() and 0xFF) // 64 bits
        val bits = full ushr 4 // top 60 bits
        val chars = CharArray(12) { i -> ALPHABET[((bits ushr ((11 - i) * 5)) and 0x1F).toInt()] }
        val s = String(chars)
        return "AD-${s.substring(0, 4)}-${s.substring(4, 8)}-${s.substring(8, 12)}"
    }

    /** True when [entered] is the admin key generated for [email] (hyphens/spaces/case ignored). */
    fun adminMatches(entered: String, email: String): Boolean =
        canonical(entered).isNotEmpty() && canonical(entered) == canonical(adminIdFor(email))
}
