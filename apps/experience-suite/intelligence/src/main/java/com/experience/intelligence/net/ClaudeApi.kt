package com.experience.intelligence.net

/**
 * Constants and defaults for the Claude (Anthropic) Messages API.
 *
 * Endpoint and headers are fixed by Anthropic:
 *   POST https://api.anthropic.com/v1/messages
 *   x-api-key: <the user's own key>
 *   anthropic-version: 2023-06-01
 *   content-type: application/json
 *
 * The default model is a current id; the owner can pick another in Settings (including any model
 * id they type). Model ids move over time, so the list here is a convenience, not a hard gate —
 * an unknown id simply comes back from the API as an error shown in the chat.
 */
object ClaudeApi {
    const val ENDPOINT = "https://api.anthropic.com/v1/messages"
    const val VERSION_HEADER = "2023-06-01"
    const val HEADER_KEY = "x-api-key"
    const val HEADER_VERSION = "anthropic-version"

    /** Where a user without a key is sent to make one. */
    const val CONSOLE_KEYS_URL = "https://console.anthropic.com/settings/keys"

    const val DEFAULT_MODEL = "claude-sonnet-5-6"
    const val DEFAULT_MAX_TOKENS = 1024

    /** Convenience presets for the model picker; the owner may also type any id. */
    val MODEL_PRESETS = listOf(
        "claude-sonnet-5-6",
        "claude-opus-4-8",
        "claude-haiku-4-5",
    )

    /**
     * Honest framing: Intelligence is a chat assistant inside EarthOS. It does NOT control the
     * device — no fake capabilities. (Explicit, safe device intents could be added later.)
     */
    const val DEFAULT_SYSTEM_PROMPT =
        "You are EarthOS Intelligence, the on-device assistant for the EarthOS operating system. " +
            "You help the user with questions, writing, coding, and general tasks through chat. " +
            "You cannot control the device, change settings, or access the user's files or apps — " +
            "if asked to do something like that, say plainly that you can only chat for now. " +
            "Be concise, friendly, and honest."
}
