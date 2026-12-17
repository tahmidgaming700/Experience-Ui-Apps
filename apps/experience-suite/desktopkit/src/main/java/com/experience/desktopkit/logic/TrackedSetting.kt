package com.experience.desktopkit.logic

/** One system setting (a Settings.Secure / Settings.Global key); null means the key is absent. */
interface SettingSlot {
    fun read(): String?

    /** Writes [value] (null removes the value). May throw SecurityException without the permission. */
    fun write(value: String?)
}

/** What Desktop Kit remembers about its own write: the value before it and the value it wrote. */
data class Snapshot(val previous: String?, val written: String)

interface SnapshotStore {
    fun load(): Snapshot?
    fun save(snapshot: Snapshot?)
}

enum class ResetOutcome {
    /** The value from before Desktop Kit's first change is back. */
    RESTORED,

    /** No saved value (or it was changed elsewhere since): only Desktop Kit's own part was removed. */
    STRIPPED,

    /** The setting was changed elsewhere since Desktop Kit wrote it and holds nothing of ours: left alone. */
    LEFT_ALONE,

    /** Desktop Kit has not changed this setting. */
    NOTHING,
}

/**
 * Apply / Reset with a saved previous value.
 *
 * - [apply] saves the value it replaces (before writing); applying again keeps the ORIGINAL
 *   previous value (the one from before Desktop Kit), unless the setting was changed elsewhere in
 *   between, in which case that newer value becomes the one Reset returns to.
 * - [reset] restores the previous value (null = the key was absent, so it is removed again) when
 *   the setting still holds exactly what Desktop Kit wrote. Otherwise it asks [strip] for a value
 *   without Desktop Kit's part (null = nothing of ours left: leave the setting alone). The snapshot
 *   is dropped either way.
 */
class TrackedSetting(
    private val slot: SettingSlot,
    private val store: SnapshotStore,
    private val strip: (current: String?) -> String? = { null },
) {
    /** Writes [transform] of the current value; returns the value written. */
    fun apply(transform: (current: String?) -> String): String {
        val current = slot.read()
        val saved = store.load()
        val previous = if (saved != null && saved.written == current) saved.previous else current
        val next = transform(current)
        // The snapshot goes to disk BEFORE the setting changes: if the process dies in between,
        // Reset still has the previous value (the snapshot then simply does not match, which
        // reset() and the next apply() handle). A refused write puts the old snapshot back.
        store.save(Snapshot(previous, next))
        try {
            slot.write(next)
        } catch (e: Exception) {
            runCatching { store.save(saved) }.onFailure { e.addSuppressed(it) }
            throw e
        }
        return next
    }

    fun reset(): ResetOutcome {
        val saved = store.load()
        val current = slot.read()
        val outcome = when {
            saved != null && saved.written == current -> {
                slot.write(saved.previous)
                ResetOutcome.RESTORED
            }
            else -> {
                val stripped = strip(current)
                if (stripped != null && stripped != current) {
                    slot.write(stripped)
                    ResetOutcome.STRIPPED
                } else if (saved != null) {
                    ResetOutcome.LEFT_ALONE
                } else {
                    ResetOutcome.NOTHING
                }
            }
        }
        store.save(null)
        return outcome
    }

    /** True when there is something for [reset] to do. */
    fun hasChange(): Boolean {
        if (store.load() != null) return true
        val current = slot.read()
        return strip(current).let { it != null && it != current }
    }
}
