package com.experience.intelligence.model

import java.util.UUID

/** Who authored a chat turn. Maps to the Claude Messages API roles "user" / "assistant". */
enum class Role(val wire: String) {
    USER("user"),
    ASSISTANT("assistant"),
}

/**
 * One message in a conversation. [streaming] marks an assistant turn that is still being received
 * (text arrives token by token); [error] holds a user-facing failure note shown in place of a reply.
 */
data class ChatMessage(
    val id: String = UUID.randomUUID().toString(),
    val role: Role,
    val text: String,
    val streaming: Boolean = false,
    val error: Boolean = false,
)

/** A single chat thread: an ordered list of messages with a derived title. */
data class Conversation(
    val id: String = UUID.randomUUID().toString(),
    val messages: List<ChatMessage> = emptyList(),
    val createdAt: Long = System.currentTimeMillis(),
) {
    /** The first user line (trimmed) as a title, or a default for an empty thread. */
    val title: String
        get() = messages.firstOrNull { it.role == Role.USER }?.text?.trim()?.take(60)?.ifBlank { null }
            ?: "New conversation"
}

/**
 * The whole screen state. [sending] is true while a reply is in flight (input disabled);
 * [hasKey] gates the chat vs. the onboarding key prompt.
 */
data class ChatUiState(
    val conversation: Conversation = Conversation(),
    val history: List<Conversation> = emptyList(),
    val sending: Boolean = false,
    val hasKey: Boolean = false,
    val model: String = com.experience.intelligence.net.ClaudeApi.DEFAULT_MODEL,
    val systemPrompt: String = com.experience.intelligence.net.ClaudeApi.DEFAULT_SYSTEM_PROMPT,
    val banner: String? = null,
)
