package com.experience.desktopkit.logic

/**
 * The user-visible device name, Settings.Global "device_name" (Settings.Global.DEVICE_NAME): the
 * name Settings shows under About. It is a display name only; it does not change ro.product.*,
 * the model, the serial number or any other identity value, and Desktop Kit never touches those.
 */
object DeviceName {
    const val DEFAULT = "Experience UI Desktop"
    const val MAX_LENGTH = 64

    sealed interface Result {
        data class Valid(val name: String) : Result
        data class Invalid(val reason: String) : Result
    }

    /** Trims [input] and checks it: 1..[MAX_LENGTH] characters, no control characters. */
    fun validate(input: String): Result {
        val name = input.trim()
        if (name.isEmpty()) return Result.Invalid("Enter a name.")
        val length = name.codePointCount(0, name.length)
        if (length > MAX_LENGTH) return Result.Invalid("Use at most $MAX_LENGTH characters ($length entered).")
        var i = 0
        while (i < name.length) {
            val cp = name.codePointAt(i)
            if (Character.isISOControl(cp) || cp == 0x2028 || cp == 0x2029) {
                return Result.Invalid("Remove line breaks, tabs and other control characters.")
            }
            i += Character.charCount(cp)
        }
        return Result.Valid(name)
    }
}
