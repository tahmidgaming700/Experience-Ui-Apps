package com.experience.faceunlock.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Face
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.experience.design.components.ExperienceScaffold
import com.experience.design.components.GlassCard
import com.experience.design.components.GroupedRow
import com.experience.design.components.HeroCard
import com.experience.design.components.SectionHeader
import com.experience.design.components.SwitchRow

/** Immutable view state for the home screen. */
data class HomeState(
    val enabled: Boolean,
    val enrolled: Boolean,
    val requireEyesOpen: Boolean,
    val autoScan: Boolean,
)

/** Callbacks for the home screen. */
data class HomeActions(
    val onEnable: (Boolean) -> Unit,
    val onEnroll: () -> Unit,
    val onDelete: () -> Unit,
    val onRequireEyesOpen: (Boolean) -> Unit,
    val onAutoScan: (Boolean) -> Unit,
)

private const val SECURITY_NOTE =
    "Convenience unlock — less secure than a fingerprint; a photo may fool it. " +
        "Your PIN or pattern stays required as the backup and is never replaced."

@Composable
fun FaceUnlockHome(state: HomeState, actions: HomeActions) {
    ExperienceScaffold(title = "Face Unlock") { padding ->
        Column(
            Modifier
                .padding(padding)
                .padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            HeroCard(
                title = "Look-to-unlock",
                body = SECURITY_NOTE,
                icon = Icons.Outlined.Face,
            )

            SectionHeader("Face")
            if (state.enrolled) {
                SwitchRow(
                    title = "Use face unlock",
                    summary = "Scan with the front camera when the screen turns on.",
                    checked = state.enabled,
                    onCheckedChange = actions.onEnable,
                    index = 0, count = 2,
                    icon = Icons.Outlined.Face,
                )
                GroupedRow(
                    title = "Delete face data",
                    summary = "Removes the enrolled face from this phone. Turns face unlock off.",
                    index = 1, count = 2,
                    onClick = actions.onDelete,
                )
            } else {
                GroupedRow(
                    title = "Set up face unlock",
                    summary = "Enrol your face to turn on look-to-unlock.",
                    index = 0, count = 1,
                    icon = Icons.Outlined.Face,
                    onClick = actions.onEnroll,
                )
            }

            if (state.enrolled) {
                SectionHeader("Options")
                SwitchRow(
                    title = "Require eyes open",
                    summary = "Best-effort liveness: only unlock when both eyes are open. Not real anti-spoofing.",
                    checked = state.requireEyesOpen,
                    onCheckedChange = actions.onRequireEyesOpen,
                    index = 0, count = 2,
                    enabled = state.enabled,
                )
                SwitchRow(
                    title = "Scan automatically",
                    summary = "On: scan as soon as the screen turns on. Off: only scan when you tap to scan.",
                    checked = state.autoScan,
                    onCheckedChange = actions.onAutoScan,
                    index = 1, count = 2,
                    enabled = state.enabled,
                )
            }

            SectionHeader("About")
            GlassCard {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("How it works", style = androidx.compose.material3.MaterialTheme.typography.titleMedium)
                    Text(
                        "When the screen turns on at the lock screen, the front camera briefly looks for your " +
                            "face and compares it to the one you enrolled — all on this phone. Nothing is uploaded " +
                            "or recorded. If it does not recognise you, the normal PIN or pattern lock stays.",
                        style = androidx.compose.material3.MaterialTheme.typography.bodyMedium,
                    )
                    Text(
                        "boot_tested=false: this is an unverified, convenience-grade unlock. For anything " +
                            "sensitive, rely on your PIN or pattern.",
                        style = androidx.compose.material3.MaterialTheme.typography.bodySmall,
                        color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }

            if (!state.enrolled) {
                Spacer(Modifier.height(4.dp))
                Button(onClick = actions.onEnroll, modifier = Modifier.fillMaxWidth()) {
                    Text("Set up face unlock")
                }
            } else {
                Spacer(Modifier.height(4.dp))
                OutlinedButton(onClick = actions.onEnroll, modifier = Modifier.fillMaxWidth()) {
                    Text("Re-enrol face")
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}
