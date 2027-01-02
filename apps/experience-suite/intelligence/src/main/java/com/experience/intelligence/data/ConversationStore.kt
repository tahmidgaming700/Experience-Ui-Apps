package com.experience.intelligence.data

import android.content.Context
import android.content.SharedPreferences
import com.experience.intelligence.model.ChatMessage
import com.experience.intelligence.model.Conversation
import com.experience.intelligence.model.Role
import org.json.JSONArray
import org.json.JSONObject

/**
 * Optional local persistence for chat history, in plain SharedPreferences (conversations are not a
 * secret; the API key is never part of them). History is kept in memory by the view model and
 * mirrored here so it survives a restart. Streaming placeholders and errored turns are not saved.
 *
 * Capped at [MAX_CONVERSATIONS] most-recent threads so the store cannot grow without bound.
 */
class ConversationStore(context: Context) {
    private val p: SharedPreferences =
        context.applicationContext.getSharedPreferences("intelligence_history", Context.MODE_PRIVATE)

    fun load(): List<Conversation> {
        val raw = p.getString(KEY, null) ?: return emptyList()
        return runCatching { decode(raw) }.getOrDefault(emptyList())
    }

    fun save(conversations: List<Conversation>) {
        val kept = conversations
            .map { it.copy(messages = it.messages.filter { m -> !m.streaming && !m.error && m.text.isNotBlank() }) }
            .filter { it.messages.isNotEmpty() }
            .takeLast(MAX_CONVERSATIONS)
        p.edit().putString(KEY, encode(kept)).apply()
    }

    fun clear() = p.edit().remove(KEY).apply()

    companion object {
        private const val KEY = "conversations"
        const val MAX_CONVERSATIONS = 50

        /** Pure: conversations -> JSON string. */
        fun encode(conversations: List<Conversation>): String {
            val arr = JSONArray()
            for (c in conversations) {
                val msgs = JSONArray()
                for (m in c.messages) {
                    msgs.put(JSONObject().put("role", m.role.wire).put("text", m.text))
                }
                arr.put(JSONObject().put("id", c.id).put("createdAt", c.createdAt).put("messages", msgs))
            }
            return arr.toString()
        }

        /** Pure: JSON string -> conversations. */
        fun decode(raw: String): List<Conversation> {
            val arr = JSONArray(raw)
            val out = ArrayList<Conversation>(arr.length())
            for (i in 0 until arr.length()) {
                val c = arr.getJSONObject(i)
                val msgsJson = c.optJSONArray("messages") ?: JSONArray()
                val msgs = ArrayList<ChatMessage>(msgsJson.length())
                for (j in 0 until msgsJson.length()) {
                    val m = msgsJson.getJSONObject(j)
                    val role = if (m.optString("role") == Role.ASSISTANT.wire) Role.ASSISTANT else Role.USER
                    msgs.add(ChatMessage(role = role, text = m.optString("text")))
                }
                out.add(
                    Conversation(
                        id = c.optString("id", java.util.UUID.randomUUID().toString()),
                        messages = msgs,
                        createdAt = c.optLong("createdAt", System.currentTimeMillis()),
                    ),
                )
            }
            return out
        }
    }
}
