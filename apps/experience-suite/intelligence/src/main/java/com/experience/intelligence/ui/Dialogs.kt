package com.experience.intelligence.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.experience.intelligence.model.ChatUiState
import com.experience.intelligence.model.Conversation
import com.experience.intelligence.net.ClaudeApi

/**
 * Settings: model selection (presets plus any custom id), the system prompt, and API-key
 * management (masked key, replace, remove). Everything here is non-secret except the key field,
 * which is masked on entry and only ever written to the encrypted store.
 */
@Composable
fun SettingsDialog(
    state: ChatUiState,
    maskedKey: String,
    onModel: (String) -> Unit,
    onSystemPrompt: (String) -> Unit,
    onSaveKey: (String) -> Boolean,
    onClearKey: () -> Unit,
    onDismiss: () -> Unit,
) {
    var customModel by remember { mutableStateOf(state.model) }
    var system by remember { mutableStateOf(state.systemPrompt) }
    var newKey by remember { mutableStateOf("") }
    var keyError by remember { mutableStateOf<String?>(null) }

    AlertDialog(
        onDismissRequest = onDismiss,
        confirmButton = { TextButton(onClick = onDismiss) { Text("Done") } },
        title = { Text("Settings") },
        text = {
            Column(
                Modifier.verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Text("Model", style = MaterialTheme.typography.titleSmall)
                ClaudeApi.MODEL_PRESETS.forEach { preset ->
                    ModelRow(
                        selected = state.model == preset,
                        label = preset,
                        onClick = { customModel = preset; onModel(preset) },
                    )
                }
                OutlinedTextField(
                    value = customModel,
                    onValueChange = { customModel = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("Model id") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                )
                OutlinedButton(
                    onClick = { if (customModel.isNotBlank()) onModel(customModel) },
                    modifier = Modifier.fillMaxWidth(),
                ) { Text("Use this model") }

                HorizontalDivider()
                Text("System prompt", style = MaterialTheme.typography.titleSmall)
                OutlinedTextField(
                    value = system,
                    onValueChange = { system = it },
                    modifier = Modifier.fillMaxWidth().heightIn(min = 96.dp),
                    minLines = 3,
                    maxLines = 8,
                )
                OutlinedButton(onClick = { onSystemPrompt(system) }, modifier = Modifier.fillMaxWidth()) {
                    Text("Save system prompt")
                }

                HorizontalDivider()
                Text("API key", style = MaterialTheme.typography.titleSmall)
                Text(
                    if (maskedKey.isNotEmpty()) "Current key: $maskedKey" else "No key set.",
                    style = MaterialTheme.typography.bodySmall,
                )
                OutlinedTextField(
                    value = newKey,
                    onValueChange = { newKey = it; keyError = null },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("Replace key") },
                    placeholder = { Text("sk-ant-…") },
                    singleLine = true,
                    isError = keyError != null,
                    visualTransformation = PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                )
                keyError?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(
                        onClick = {
                            if (onSaveKey(newKey)) newKey = "" else keyError = "That doesn't look like an \"sk-ant-\" key."
                        },
                        modifier = Modifier.weight(1f),
                    ) { Text("Save") }
                    OutlinedButton(onClick = onClearKey, modifier = Modifier.weight(1f)) { Text("Remove") }
                }
            }
        },
    )
}

/** A selectable preset row. */
@Composable
private fun ModelRow(selected: Boolean, label: String, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().selectable(selected = selected, onClick = onClick).padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        RadioButton(selected = selected, onClick = onClick)
        Text(label, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(start = 4.dp))
    }
}

/** Past conversations; tapping one re-opens it. */
@Composable
fun HistoryDialog(history: List<Conversation>, onOpen: (String) -> Unit, onDismiss: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss,
        confirmButton = { TextButton(onClick = onDismiss) { Text("Close") } },
        title = { Text("History") },
        text = {
            if (history.isEmpty()) {
                Text("No past conversations yet.")
            } else {
                Column(
                    Modifier.heightIn(max = 420.dp).verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(2.dp),
                ) {
                    history.asReversed().forEach { convo ->
                        Text(
                            convo.title,
                            style = MaterialTheme.typography.bodyLarge,
                            maxLines = 1,
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { onOpen(convo.id) }
                                .padding(vertical = 12.dp),
                        )
                    }
                }
            }
        },
    )
}
