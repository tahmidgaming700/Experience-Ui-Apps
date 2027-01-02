package com.experience.intelligence.net

import com.experience.intelligence.model.ChatMessage
import com.experience.intelligence.model.Role
import org.json.JSONArray
import org.json.JSONObject

/**
 * Pure builder for the Claude Messages API request body. No network, no Android — unit-tested.
 *
 * Shapes the JSON Anthropic expects:
 *   { "model": ..., "max_tokens": ..., "system": ..., "stream": true|false,
 *     "messages": [ { "role": "user"|"assistant", "content": "..." }, ... ] }
 *
 * Only USER/ASSISTANT turns are sent; the system prompt is a top-level field, never a message.
 * Streaming-placeholder, errored, and blank turns are dropped. The API requires the first message
 * to be a user turn and roles to alternate, so leading assistant turns are trimmed and consecutive
 * same-role turns are merged (their text joined with a blank line).
 */
object MessageRequest {

    /** Builds the request body as a [JSONObject]. */
    fun build(
        model: String,
        maxTokens: Int,
        systemPrompt: String,
        history: List<ChatMessage>,
        stream: Boolean,
    ): JSONObject {
        val body = JSONObject()
        body.put("model", model)
        body.put("max_tokens", maxTokens)
        val sys = systemPrompt.trim()
        if (sys.isNotEmpty()) body.put("system", sys)
        if (stream) body.put("stream", true)
        body.put("messages", messagesArray(history))
        return body
    }

    /** Builds the request body as a compact JSON string ready to write to the connection. */
    fun buildString(
        model: String,
        maxTokens: Int,
        systemPrompt: String,
        history: List<ChatMessage>,
        stream: Boolean,
    ): String = build(model, maxTokens, systemPrompt, history, stream).toString()

    /** The normalized "messages" array (see the class note for the rules). */
    fun messagesArray(history: List<ChatMessage>): JSONArray {
        val arr = JSONArray()
        for (wire in normalize(history)) {
            arr.put(JSONObject().put("role", wire.first).put("content", wire.second))
        }
        return arr
    }

    /** Pure normalization to (role-wire, content) pairs: drop non-conversation turns, trim a */
    /** leading assistant turn, and merge consecutive same-role turns. */
    fun normalize(history: List<ChatMessage>): List<Pair<String, String>> {
        val usable = history.filter { !it.error && !it.streaming && it.text.isNotBlank() }
        val out = ArrayList<Pair<String, String>>()
        for (m in usable) {
            val role = m.role.wire
            // The first turn must be a user turn.
            if (out.isEmpty() && m.role != Role.USER) continue
            val last = out.lastOrNull()
            if (last != null && last.first == role) {
                out[out.size - 1] = role to (last.second + "\n\n" + m.text.trim())
            } else {
                out.add(role to m.text.trim())
            }
        }
        return out
    }
}
