package com.experience.intelligence

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.experience.intelligence.data.ApiKeyStore
import com.experience.intelligence.data.ConversationStore
import com.experience.intelligence.data.Prefs
import com.experience.intelligence.data.SecureStore
import com.experience.intelligence.model.ChatMessage
import com.experience.intelligence.model.ChatUiState
import com.experience.intelligence.model.Conversation
import com.experience.intelligence.model.Role
import com.experience.intelligence.net.ClaudeApi
import com.experience.intelligence.net.ClaudeClient
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/**
 * Drives the EarthOS Intelligence chat screen. Holds the UI state as a [StateFlow], owns the
 * encrypted key store, the (optional) on-device history, and the in-flight request. All network
 * work is delegated to [ClaudeClient] (on its own IO dispatcher); this class only orchestrates.
 */
class IntelligenceViewModel(app: Application) : AndroidViewModel(app) {

    private val keyStore: ApiKeyStore = SecureStore.apiKeyStore(app)
    private val prefs = Prefs(app)
    private val historyStore = ConversationStore(app)

    private val _state = MutableStateFlow(
        ChatUiState(
            history = historyStore.load(),
            hasKey = keyStore.hasKey(),
            model = prefs.model,
            systemPrompt = prefs.systemPrompt,
        ),
    )
    val state: StateFlow<ChatUiState> = _state.asStateFlow()

    private var sendJob: Job? = null

    /** The masked form of the stored key for the Settings screen (never the full secret). */
    fun maskedKey(): String = keyStore.maskedKey()

    /** Saves a user-supplied key (encrypted). Returns false if it doesn't look like a key. */
    fun saveKey(raw: String): Boolean {
        val ok = keyStore.setKey(raw)
        if (ok) _state.update { it.copy(hasKey = true, banner = null) }
        return ok
    }

    /** Forgets the key and stops any reply in flight. */
    fun clearKey() {
        sendJob?.cancel()
        keyStore.clear()
        _state.update { it.copy(hasKey = false, sending = false) }
    }

    fun setModel(model: String) {
        prefs.model = model
        _state.update { it.copy(model = prefs.model) }
    }

    fun setSystemPrompt(prompt: String) {
        prefs.systemPrompt = prompt
        _state.update { it.copy(systemPrompt = prefs.systemPrompt) }
    }

    fun dismissBanner() = _state.update { it.copy(banner = null) }

    /** Starts a fresh thread, archiving the current one into history if it has content. */
    fun newConversation() {
        sendJob?.cancel()
        _state.update { s ->
            val archived = archive(s)
            s.copy(conversation = Conversation(), history = archived, sending = false)
        }
        persist()
    }

    /** Re-opens a past thread from history. */
    fun openConversation(id: String) {
        sendJob?.cancel()
        _state.update { s ->
            val picked = s.history.firstOrNull { it.id == id } ?: return@update s
            val archived = archive(s).filterNot { it.id == id }
            s.copy(conversation = picked, history = archived, sending = false)
        }
    }

    /**
     * Sends [raw] as a user turn and streams the assistant reply. Ignored while a reply is already
     * in flight, when the text is blank, or when no key is set (the UI shows onboarding instead).
     */
    fun send(raw: String) {
        val text = raw.trim()
        if (text.isEmpty() || _state.value.sending) return
        val key = keyStore.getKey()
        if (key == null) {
            _state.update { it.copy(hasKey = false) }
            return
        }

        val userMsg = ChatMessage(role = Role.USER, text = text)
        val placeholder = ChatMessage(role = Role.ASSISTANT, text = "", streaming = true)
        _state.update { s ->
            s.copy(conversation = s.conversation.copy(messages = s.conversation.messages + userMsg + placeholder), sending = true)
        }
        val assistantId = placeholder.id
        val history = _state.value.conversation.messages
        val model = _state.value.model
        val system = _state.value.systemPrompt

        sendJob = viewModelScope.launch {
            val result = ClaudeClient.stream(
                apiKey = key,
                model = model,
                maxTokens = ClaudeApi.DEFAULT_MAX_TOKENS,
                systemPrompt = system,
                history = history,
                onDelta = { chunk -> appendDelta(assistantId, chunk) },
            )
            finish(assistantId, result)
            persist()
        }
    }

    /** Appends a streamed chunk to the assistant placeholder. */
    private fun appendDelta(assistantId: String, chunk: String) {
        _state.update { s ->
            s.copy(conversation = s.conversation.copy(messages = s.conversation.messages.map {
                if (it.id == assistantId) it.copy(text = it.text + chunk) else it
            }))
        }
    }

    /** Finalizes the assistant turn: clears the streaming flag, or replaces it with an error note. */
    private fun finish(assistantId: String, result: ClaudeClient.Result) {
        _state.update { s ->
            val messages = s.conversation.messages.map { m ->
                if (m.id != assistantId) {
                    m
                } else when (result) {
                    is ClaudeClient.Result.Success ->
                        m.copy(text = if (m.text.isNotEmpty()) m.text else result.text, streaming = false)
                    is ClaudeClient.Result.Failure ->
                        m.copy(text = result.message, streaming = false, error = true)
                }
            }
            s.copy(conversation = s.conversation.copy(messages = messages), sending = false)
        }
    }

    /** The history with the current thread folded in (if it has any saved-worthy messages), newest last. */
    private fun archive(s: ChatUiState): List<Conversation> {
        val keep = s.conversation.messages.any { !it.streaming && !it.error && it.text.isNotBlank() }
        if (!keep) return s.history
        return (s.history.filterNot { it.id == s.conversation.id } + s.conversation)
    }

    private fun persist() {
        val s = _state.value
        historyStore.save(archive(s))
    }
}
