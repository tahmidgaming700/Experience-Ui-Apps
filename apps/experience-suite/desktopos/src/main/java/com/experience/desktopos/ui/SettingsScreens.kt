package com.experience.desktopos.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Code
import androidx.compose.material.icons.rounded.DesktopWindows
import androidx.compose.material.icons.rounded.Fullscreen
import androidx.compose.material.icons.rounded.Info
import androidx.compose.material.icons.rounded.KeyboardArrowDown
import androidx.compose.material.icons.rounded.KeyboardArrowUp
import androidx.compose.material.icons.rounded.Keyboard
import androidx.compose.material.icons.rounded.Memory
import androidx.compose.material.icons.rounded.Notifications
import androidx.compose.material.icons.rounded.Schedule
import androidx.compose.material.icons.rounded.Wallpaper
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material.icons.rounded.Window
import androidx.compose.material.icons.rounded.Layers
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.experience.desktopos.model.AboutInfo
import com.experience.desktopos.model.Accents
import com.experience.desktopos.model.TaskbarPosition
import com.experience.design.components.ExperienceScaffold
import com.experience.design.components.GlassCard
import com.experience.design.components.GroupedRow
import com.experience.design.components.SectionHeader
import com.experience.design.components.SwitchRow

/** Experience Desktop settings. */
@Composable
fun SettingsScreen(state: SettingsUiState, actions: SettingsActions) {
    val s = state.settings
    ExperienceScaffold(title = "Experience Desktop", onBack = actions.back) { padding ->
        Column(Modifier.padding(padding).padding(horizontal = 16.dp).verticalScroll(rememberScrollState()).padding(bottom = 32.dp)) {
            if (state.limitations.isNotEmpty()) {
                SectionHeader("Limited features")
                state.limitations.forEachIndexed { i, l ->
                    GroupedRow(l.feature, i, state.limitations.size, summary = l.message, icon = Icons.Rounded.WarningAmber)
                }
            }

            SectionHeader("Taskbar")
            GroupedRow(
                "Taskbar position", 0, 2, icon = Icons.Rounded.DesktopWindows,
                trailing = {
                    SingleChoiceSegmentedButtonRow {
                        TaskbarPosition.entries.forEachIndexed { i, p ->
                            SegmentedButton(
                                selected = s.taskbarPosition == p,
                                onClick = { actions.update { it.copy(taskbarPosition = p) } },
                                shape = SegmentedButtonDefaults.itemShape(i, TaskbarPosition.entries.size),
                            ) { Text(if (p == TaskbarPosition.BOTTOM) "Bottom" else "Left") }
                        }
                    }
                },
            )
            SwitchRow("Show desktop icons", s.showDesktopIcons, { v -> actions.update { it.copy(showDesktopIcons = v) } }, 1, 2, icon = Icons.Rounded.Layers)

            SectionHeader("Pinned apps")
            if (state.taskbarPins.isEmpty()) {
                GroupedRow("No pinned apps", 0, 1, summary = "Right-click an app in Start and choose Pin to taskbar.")
            }
            state.taskbarPins.forEachIndexed { i, app ->
                GroupedRow(
                    app.label, i, state.taskbarPins.size,
                    trailing = {
                        Row {
                            IconButton(onClick = { actions.movePin(app.id, i - 1) }, enabled = i > 0) { Icon(Icons.Rounded.KeyboardArrowUp, "Move up") }
                            IconButton(onClick = { actions.movePin(app.id, i + 1) }, enabled = i < state.taskbarPins.size - 1) { Icon(Icons.Rounded.KeyboardArrowDown, "Move down") }
                            IconButton(onClick = { actions.unpin(app.id) }) { Icon(Icons.Rounded.Close, "Unpin") }
                        }
                    },
                )
            }
            Spacer(Modifier.height(8.dp))
            GroupedRow("Reset pinned apps", 0, 1, summary = "Taskbar, Start and desktop go back to the default apps.", onClick = actions.resetPins)

            SectionHeader("App windows")
            SwitchRow(
                "Open apps maximized", s.openMaximized, { v -> actions.update { it.copy(openMaximized = v) } }, 0, 2,
                summary = "Apps open in a window that fills the desktop above the taskbar.", icon = Icons.Rounded.Fullscreen,
            )
            GroupedRow(
                "Freeform windows", 1, 2, icon = Icons.Rounded.Window,
                summary = when {
                    state.freeform -> "On: apps open as resizable windows."
                    state.canWriteSecure -> "Off. Select to turn on."
                    else -> "Off. Turning them on needs the privileged system install."
                },
                onClick = if (!state.freeform && state.canWriteSecure) actions.enableFreeform else null,
            )

            SectionHeader("Clock and keyboard")
            SwitchRow(
                "Use the system time format", s.clock24h == null,
                { v -> actions.update { it.copy(clock24h = if (v) null else false) } }, 0, 3, icon = Icons.Rounded.Schedule,
            )
            SwitchRow(
                "24-hour clock", s.clock24h == true, { v -> actions.update { it.copy(clock24h = v) } }, 1, 3,
                enabled = s.clock24h != null, summary = if (s.clock24h == null) "Following the system setting" else null,
            )
            SwitchRow(
                "Meta key opens Start", s.metaKeyOpensStart, { v -> actions.update { it.copy(metaKeyOpensStart = v) } }, 2, 3,
                icon = Icons.Rounded.Keyboard,
                summary = "The logo key next to Ctrl. Ctrl+Esc and the Home key always open Start; the Meta key is used only when no assistant app is set.",
            )

            SectionHeader("Personalize")
            GlassCard {
                Column {
                    Text("Accent colour", style = MaterialTheme.typography.titleMedium)
                    Text("Also used by the Experience apps.", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Spacer(Modifier.height(12.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
                        AccentDot(null, "System", s.accentSeed == null) { actions.update { it.copy(accentSeed = null) } }
                        for (a in Accents.ALL) AccentDot(a.seed, a.name, s.accentSeed == a.seed) { actions.update { it.copy(accentSeed = a.seed) } }
                    }
                }
            }
            Spacer(Modifier.height(8.dp))
            GroupedRow("Change wallpaper", 0, 2, icon = Icons.Rounded.Wallpaper, onClick = actions.changeWallpaper)
            GroupedRow("Restore Experience wallpaper", 1, 2, icon = Icons.Rounded.AutoAwesome, onClick = actions.restoreWallpaper)

            SectionHeader("Notifications")
            GroupedRow(
                "Notification count", 0, 1, icon = Icons.Rounded.Notifications,
                summary = "Allow notification access so the taskbar can count notifications (not needed on Experience Desktop OS).",
                onClick = actions.notificationAccess,
            )

            SectionHeader("About")
            GroupedRow("About Experience Desktop OS", 0, 2, icon = Icons.Rounded.Info, onClick = actions.about, trailing = { Icon(Icons.AutoMirrored.Rounded.KeyboardArrowRight, null) })
            GroupedRow("Open-source licences", 1, 2, icon = Icons.Rounded.Code, onClick = actions.licences, trailing = { Icon(Icons.AutoMirrored.Rounded.KeyboardArrowRight, null) })
        }
    }
}

@Composable
private fun AccentDot(seed: Int?, name: String, selected: Boolean, onClick: () -> Unit) {
    val cs = MaterialTheme.colorScheme
    Box(
        Modifier
            .size(36.dp)
            .semantics { contentDescription = name }
            .desktopItem(CircleShape, onClick = onClick)
            .background(if (seed != null) Color(seed) else cs.surfaceVariant, CircleShape)
            .then(if (selected) Modifier.border(3.dp, cs.onSurface, CircleShape) else Modifier),
        contentAlignment = Alignment.Center,
    ) {
        if (selected) Icon(Icons.Rounded.Check, null, tint = if (seed != null) Color.White else cs.onSurface, modifier = Modifier.size(18.dp))
        else if (seed == null) Text("A", style = MaterialTheme.typography.labelMedium, color = cs.onSurface)
    }
}

/** About Experience Desktop OS. */
@Composable
fun AboutScreen(info: AboutUiState, onLicences: () -> Unit, onBack: () -> Unit) {
    ExperienceScaffold(title = "About", onBack = onBack) { padding ->
        Column(Modifier.padding(padding).padding(horizontal = 16.dp).verticalScroll(rememberScrollState()).padding(bottom = 32.dp)) {
            GlassCard {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    MarkIcon(64.dp)
                    Spacer(Modifier.size(16.dp))
                    Column {
                        Text("Experience Desktop OS", style = MaterialTheme.typography.headlineSmall)
                        Text("Version ${info.osVersion}", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
            SectionHeader("System")
            val rows = listOf(
                Triple("Experience Desktop", info.shellVersion, Icons.Rounded.DesktopWindows),
                Triple("Based on", info.base, Icons.Rounded.Layers),
                Triple("Android version", info.android, Icons.Rounded.Info),
                Triple("Kernel", info.kernel, Icons.Rounded.Memory),
            )
            rows.forEachIndexed { i, (t, v, ic) -> GroupedRow(t, i, rows.size, summary = v, icon = ic) }
            SectionHeader("Open source")
            GroupedRow("Kernel source (GPL-2.0)", 0, 4, summary = info.kernelSource, icon = Icons.Rounded.Code)
            GroupedRow("KernelSU source (GPL-2.0)", 1, 4, summary = AboutInfo.KERNELSU_SOURCE, icon = Icons.Rounded.Code)
            GroupedRow("Initrd and installer source (GPL)", 2, 4, summary = AboutInfo.INSTALLER_SOURCE, icon = Icons.Rounded.Code)
            GroupedRow("Open-source licences", 3, 4, icon = Icons.Rounded.Info, onClick = onLicences, trailing = { Icon(Icons.AutoMirrored.Rounded.KeyboardArrowRight, null) })
            Spacer(Modifier.height(16.dp))
            Text(
                "Experience Desktop OS is an independent remaster of ${AboutInfo.BASE}. It is not made or endorsed by BlissLabs. " +
                    "It has not been tested on real PC hardware.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 8.dp),
            )
        }
    }
}

/** Open-source licences. */
@Composable
fun LicencesScreen(onBack: () -> Unit) {
    ExperienceScaffold(title = "Licences", onBack = onBack) { padding ->
        Column(Modifier.padding(padding).padding(horizontal = 16.dp).verticalScroll(rememberScrollState()).padding(bottom = 32.dp)) {
            AboutInfo.LICENCES.forEachIndexed { i, l ->
                GroupedRow(l.name, i, AboutInfo.LICENCES.size, summary = "${l.licence}\n${l.note}")
            }
            Spacer(Modifier.height(16.dp))
            Text(
                "Licence texts: Apache License 2.0 at https://www.apache.org/licenses/LICENSE-2.0, GNU GPL v2.0 at https://www.gnu.org/licenses/old-licenses/gpl-2.0.html, " +
                    "SIL OFL 1.1 at https://openfontlicense.org. The NOTICE files of the Android components are kept in the system image.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 8.dp),
            )
        }
    }
}
