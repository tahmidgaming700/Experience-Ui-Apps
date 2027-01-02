package com.experience.intelligence.net

import org.json.JSONObject

/**
 * Pure parser for the Claude Messages API streaming (SSE) format. No network, no Android —
 * unit-tested. The HTTP client reads the response line by line and feeds each raw line to
 * [parseLine]; the text deltas are appended to the assistant turn as they arrive.
 *
 * The wire format is Server-Sent Events: lines like `event: <type>` and `data: <json>`, with a
 * blank line between events. Only the `data:` lines carry the JSON we need; the `event:` lines are
 * redundant with the JSON's own "type" and are ignored. The deltas we care about:
 *   - content_block_delta with delta.type == "text_delta"  -> [StreamEvent.Delta]
 *   - message_stop                                          -> [StreamEvent.Stop]
 *   - error                                                 -> [StreamEvent.Failure]
 * Everything else (message_start, content_block_start/stop, message_delta, ping, tool/json deltas)
 * is [StreamEvent.Ignore].
 */
object SseParser {

    sealed interface StreamEvent {
        /** A chunk of assistant text to append. */
        data class Delta(val text: String) : StreamEvent
        /** A stream error payload; [message] is user-facing. */
        data class Failure(val message: String) : StreamEvent
        /** The assistant turn is complete. */
        data object Stop : StreamEvent
        /** A line with nothing to apply. */
        data object Ignore : StreamEvent
    }

    /**
     * Parses one raw line from the SSE stream. Returns null for lines that are not `data:` lines
     * (event:, id:, retry:, comments, and blank separators), so the caller can skip them.
     */
    fun parseLine(line: String): StreamEvent? {
        val trimmed = line.trimEnd('\r')
        if (!trimmed.startsWith("data:")) return null
        val payload = trimmed.removePrefix("data:").trim()
        if (payload.isEmpty()) return StreamEvent.Ignore
        return parseData(payload)
    }

    /** Parses the JSON payload of a single `data:` line. Malformed JSON is ignored (never crashes). */
    fun parseData(payload: String): StreamEvent {
        val json = runCatching { JSONObject(payload) }.getOrNull() ?: return StreamEvent.Ignore
        return when (json.optString("type")) {
            "content_block_delta" -> {
                val delta = json.optJSONObject("delta")
                if (delta != null && delta.optString("type") == "text_delta") {
                    StreamEvent.Delta(delta.optString("text"))
                } else {
                    StreamEvent.Ignore
                }
            }
            "message_stop" -> StreamEvent.Stop
            "error" -> {
                val err = json.optJSONObject("error")
                val message = err?.optString("message").takeUnless { it.isNullOrBlank() }
                    ?: "The Claude API reported a stream error."
                StreamEvent.Failure(message)
            }
            else -> StreamEvent.Ignore
        }
    }
}
