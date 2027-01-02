package com.experience.faceunlock.logic

/**
 * Persistence for the single enrolled face template. The production implementation
 * (store/SecureTemplateStore) is backed by Android-Keystore EncryptedSharedPreferences; the
 * in-memory implementation here is for unit tests. The store only ever holds the serialised
 * template string — never a photo, never raw camera frames.
 */
interface TemplateStore {
    /** The enrolled template, or null if none is enrolled. */
    fun load(): FaceTemplate.Template?

    /** Replaces the enrolled template. */
    fun save(template: FaceTemplate.Template)

    /** Deletes the enrolled template (delete / re-enrol). */
    fun clear()

    fun isEnrolled(): Boolean = load() != null
}

/** A simple in-memory store used by unit tests and previews. Persists via [FaceTemplate] strings. */
class InMemoryTemplateStore(initial: String? = null) : TemplateStore {
    private var blob: String? = initial

    override fun load(): FaceTemplate.Template? = FaceTemplate.deserialize(blob)
    override fun save(template: FaceTemplate.Template) { blob = FaceTemplate.serialize(template) }
    override fun clear() { blob = null }

    /** The raw stored string (test visibility). */
    fun raw(): String? = blob
}
