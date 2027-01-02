package com.experience.intelligence.data

import android.content.Context
import android.content.SharedPreferences
import com.experience.intelligence.net.ClaudeApi

/**
 * Non-secret settings: the chosen model and the system prompt. Plain SharedPreferences — the API
 * key is NOT here; it lives encrypted in [SecureStore]. Nothing personal is stored.
 */
class Prefs(context: Context) {
    private val p: SharedPreferences =
        context.applicationContext.getSharedPreferences("intelligence", Context.MODE_PRIVATE)

    /** The Claude model id used for requests. Defaults to [ClaudeApi.DEFAULT_MODEL]. */
    var model: String
        get() = p.getString(KEY_MODEL, null)?.takeIf { it.isNotBlank() } ?: ClaudeApi.DEFAULT_MODEL
        set(v) { p.edit().putString(KEY_MODEL, v.trim().ifBlank { ClaudeApi.DEFAULT_MODEL }).apply() }

    /** The system prompt. Defaults to [ClaudeApi.DEFAULT_SYSTEM_PROMPT]; the owner may edit it. */
    var systemPrompt: String
        get() = p.getString(KEY_SYSTEM, null) ?: ClaudeApi.DEFAULT_SYSTEM_PROMPT
        set(v) { p.edit().putString(KEY_SYSTEM, v).apply() }

    private companion object {
        const val KEY_MODEL = "model"
        const val KEY_SYSTEM = "system_prompt"
    }
}
