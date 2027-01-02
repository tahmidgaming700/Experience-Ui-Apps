package com.experience.intelligence.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material.icons.filled.History
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.experience.design.components.EmptyState
import com.experience.design.components.ExperienceScaffold
import com.experience.design.components.GlassCard
import com.experience.intelligence.IntelligenceViewModel
import com.experience.intelligence.model.ChatMessage
import com.experience.intelligence.model.ChatUiState
import com.experience.intelligence.model.Role

/**
 * The EarthOS Intelligence screen. With no key set it shows onboarding; otherwise a chat with a
 * message list, an input bar, new-conversation, history and settings. Streaming replies grow in
 * place as chunks arrive.
 */
@Composable
fun IntelligenceApp(vm: IntelligenceViewModel = viewModel()) {
    val state by vm.state.collectAsState()
    var showSettings by remember { mutableStateOf(false) }
    var showHistory by remember { mutableStateOf(false) }

    if (!state.hasKey) {
        OnboardingScreen(onSave = vm::saveKey)
        return
    }

    ExperienceScaffold(
        title = "EarthOS Intelligence",
        centered = true,
        flatBackdrop = true,
        actions = {
            IconButton(onClick = { showHistory = true }) {
                Icon(Icons.Filled.History, contentDescription = "History")
            }
            IconButton(onClick = { vm.newConversation() }) {
                Icon(Icons.Filled.Add, contentDescription = "New conversation")
            }
            IconButton(onClick = { showSettings = true }) {
                Icon(Icons.Filled.Settings, contentDescription = "Settings")
            }
        },
        bottomBar = {
            InputBar(sending = state.sending, onSend = vm::send)
        },
    ) { padding ->
        MessageList(state = state, modifier = Modifier.padding(padding))
    }

    if (showSettings) {
        SettingsDialog(
            state = state,
            maskedKey = vm.maskedKey(),
            onModel = vm::setModel,
            onSystemPrompt = vm::setSystemPrompt,
            onSaveKey = vm::saveKey,
            onClearKey = vm::clearKey,
            onDismiss = { showSettings = false },
        )
    }
    if (showHistory) {
        HistoryDialog(
            history = state.history,
            onOpen = { id -> vm.openConversation(id); showHistory = false },
            onDismiss = { showHistory = false },
        )
    }
}

@Composable
private fun MessageList(state: ChatUiState, modifier: Modifier = Modifier) {
    val messages = state.conversation.messages
    val listState = rememberLazyListState()
    LaunchedEffect(messages.size, messages.lastOrNull()?.text) {
        if (messages.isNotEmpty()) listState.animateScrollToItem(messages.size - 1)
    }
    if (messages.isEmpty()) {
        Box(modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
            EmptyState(
                icon = Icons.Filled.AutoAwesome,
                title = "Ask EarthOS Intelligence",
                body = "Your on-device assistant, powered by Claude. Start typing below.",
            )
        }
        return
    }
    LazyColumn(
        state = listState,
        modifier = modifier.fillMaxSize(),
        contentPadding = androidx.compose.foundation.layout.PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        items(messages, key = { it.id }) { msg -> MessageBubble(msg) }
    }
}

@Composable
private fun MessageBubble(msg: ChatMessage) {
    val user = msg.role == Role.USER
    val container = when {
        msg.error -> MaterialTheme.colorScheme.errorContainer
        user -> MaterialTheme.colorScheme.primaryContainer
        else -> MaterialTheme.colorScheme.surfaceContainerHigh
    }
    val onContainer = when {
        msg.error -> MaterialTheme.colorScheme.onErrorContainer
        user -> MaterialTheme.colorScheme.onPrimaryContainer
        else -> MaterialTheme.colorScheme.onSurface
    }
    Row(
        Modifier.fillMaxWidth(),
        horizontalArrangement = if (user) Arrangement.End else Arrangement.Start,
    ) {
        Surface(
            color = container,
            shape = RoundedCornerShape(18.dp),
            modifier = Modifier.widthIn(max = 560.dp),
        ) {
            val shown = if (msg.streaming && msg.text.isEmpty()) "…" else msg.text
            Text(
                text = shown,
                color = onContainer,
                style = MaterialTheme.typography.bodyLarge,
                modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
            )
        }
    }
}

@Composable
private fun InputBar(sending: Boolean, onSend: (String) -> Unit) {
    var text by remember { mutableStateOf("") }
    fun submit() {
        val t = text.trim()
        if (t.isNotEmpty() && !sending) {
            onSend(t)
            text = ""
        }
    }
    GlassCard(
        modifier = Modifier
            .fillMaxWidth()
            .navigationBarsPadding()
            .imePadding()
            .padding(horizontal = 12.dp, vertical = 8.dp),
    ) {
        Row(
            Modifier.fillMaxWidth().padding(6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            OutlinedTextField(
                value = text,
                onValueChange = { text = it },
                modifier = Modifier.weight(1f),
                placeholder = { Text("Message EarthOS Intelligence") },
                maxLines = 6,
                keyboardOptions = KeyboardOptions(
                    capitalization = KeyboardCapitalization.Sentences,
                    imeAction = ImeAction.Send,
                ),
                keyboardActions = androidx.compose.foundation.text.KeyboardActions(onSend = { submit() }),
                enabled = true,
            )
            IconButton(onClick = { submit() }, enabled = text.isNotBlank() && !sending) {
                Icon(Icons.AutoMirrored.Filled.Send, contentDescription = "Send")
            }
        }
    }
}
