package com.experience.intelligence.ui

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.experience.design.components.ExperienceScaffold
import com.experience.design.components.GlassCard
import com.experience.intelligence.net.ClaudeApi

/**
 * First-run (and no-key) screen: explains that the owner supplies their OWN Anthropic API key, that
 * it is stored encrypted on the device and never sent anywhere but api.anthropic.com, and links to
 * where to make a key. No key is ever bundled.
 */
@Composable
fun OnboardingScreen(onSave: (String) -> Boolean) {
    val context = LocalContext.current
    var key by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }

    ExperienceScaffold(title = "EarthOS Intelligence", centered = true, flatBackdrop = true) { padding ->
        Column(
            Modifier
                .fillMaxSize()
                .padding(padding)
                .verticalScroll(rememberScrollState())
                .padding(20.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Icon(
                Icons.Filled.AutoAwesome,
                contentDescription = null,
                modifier = Modifier.padding(top = 8.dp),
                tint = MaterialTheme.colorScheme.primary,
            )
            Text("Connect your Claude key", style = MaterialTheme.typography.headlineSmall)
            Text(
                "EarthOS Intelligence is powered by Claude (Anthropic). Use your own API key — it is " +
                    "stored encrypted on this device (Android Keystore) and is only ever sent to " +
                    "api.anthropic.com. It is never shared and never leaves with anyone else.",
                style = MaterialTheme.typography.bodyMedium,
                modifier = Modifier.widthIn(max = 560.dp),
            )
            GlassCard(modifier = Modifier.fillMaxWidth().widthIn(max = 560.dp)) {
                Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    OutlinedTextField(
                        value = key,
                        onValueChange = { key = it; error = null },
                        modifier = Modifier.fillMaxWidth(),
                        label = { Text("Anthropic API key") },
                        placeholder = { Text("sk-ant-…") },
                        singleLine = true,
                        isError = error != null,
                        visualTransformation = PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                    )
                    error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
                    Button(
                        onClick = { if (!onSave(key)) error = "That doesn't look like an Anthropic key (it should start with \"sk-ant-\")." },
                        modifier = Modifier.fillMaxWidth(),
                        enabled = key.isNotBlank(),
                    ) { Text("Save key") }
                    TextButton(
                        onClick = {
                            runCatching {
                                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(ClaudeApi.CONSOLE_KEYS_URL)))
                            }
                        },
                        modifier = Modifier.fillMaxWidth(),
                    ) { Text("Get an API key") }
                }
            }
        }
    }
}
