package com.experience.desktopkit.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Check
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.Key
import androidx.compose.material.icons.outlined.Palette
import androidx.compose.material.icons.outlined.RestartAlt
import androidx.compose.material.icons.outlined.Wallpaper
import androidx.compose.material.icons.outlined.Computer
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import com.experience.design.components.ExperienceScaffold
import com.experience.design.components.GlassCard
import com.experience.design.components.IconBadge
import com.experience.design.components.WidthClass
import com.experience.design.components.currentWidthClass
import com.experience.desktopkit.logic.DeviceName
import com.experience.desktopkit.logic.Palette
import com.experience.desktopkit.logic.RootGrant
import com.experience.desktopkit.logic.WallpaperRenderer

const val GBOS86_COMMIT = "68f7b82084bf70b62e0d9629dcb76f712c6434ec"
const val GBOS86_URL = "https://github.com/linuxkid473/gbos-x86"

data class UiState(
    val versionName: String,
    /** WRITE_SECURE_SETTINGS granted (accent and device name can be written). */
    val canWriteSecure: Boolean,
    /** Preset accent seed currently set, or null (colours from the wallpaper). */
    val currentAccent: Int?,
    val currentDeviceName: String?,
    val wallpaperSize: WallpaperRenderer.Size?,
    val wallpaperPreview: ImageBitmap?,
    val wallpaperAllowed: Boolean = true,
    val busy: Busy? = null,
)

enum class Busy { WALLPAPER, ACCENT, NAME, ROOT, RESET }

class UiActions(
    val onApplyWallpaper: () -> Unit = {},
    val onApplyAccent: (Palette.Accent) -> Unit = {},
    val onApplyName: (String) -> Unit = {},
    val onCopyAdb: () -> Unit = {},
    val onGrantRoot: () -> Unit = {},
    val onReset: () -> Unit = {},
)

@Composable
fun DesktopKitContent(state: UiState, actions: UiActions, snackbar: SnackbarHostState = remember { SnackbarHostState() }) {
    val wide = currentWidthClass() == WidthClass.EXPANDED
    ExperienceScaffold(title = "Desktop Kit", snackbarHostState = snackbar, maxContentWidth = 1200.dp) { padding ->
        Column(
            Modifier
                .verticalScroll(rememberScrollState())
                .padding(padding)
                .padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Header()
            if (!state.canWriteSecure) PermissionCard(state, actions)
            if (wide) {
                // Desktop / landscape: two columns.
                Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                        WallpaperCard(state, actions)
                        AccentCard(state, actions)
                    }
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                        DeviceNameCard(state, actions)
                        ResetCard(state, actions)
                        AboutCard(state)
                    }
                }
            } else {
                WallpaperCard(state, actions)
                AccentCard(state, actions)
                DeviceNameCard(state, actions)
                ResetCard(state, actions)
                AboutCard(state)
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun Header() {
    GlassCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            MarkImage(size = 76.dp)
            Spacer(Modifier.width(20.dp))
            Column(Modifier.weight(1f)) {
                Text("Experience UI Desktop Kit", style = MaterialTheme.typography.headlineSmall)
                Spacer(Modifier.height(4.dp))
                Text(
                    "Unofficial Experience UI branding for your own gbOS86 build. Not made by or affiliated with Google or gbOS86. Not tested on a device.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
private fun CardTitle(icon: androidx.compose.ui.graphics.vector.ImageVector, title: String, color: Color) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        IconBadge(icon, container = color)
        Spacer(Modifier.width(14.dp))
        Text(title, style = MaterialTheme.typography.titleLarge)
    }
}

@Composable
private fun Note(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
private fun Section(content: @Composable ColumnScope.() -> Unit) {
    GlassCard { Column(verticalArrangement = Arrangement.spacedBy(12.dp), content = content) }
}

@Composable
private fun BusyLabel(busy: Boolean, label: String) {
    if (busy) {
        CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
        Spacer(Modifier.width(10.dp))
    }
    Text(label)
}

@Composable
private fun PermissionCard(state: UiState, actions: UiActions) {
    Section {
        CardTitle(Icons.Outlined.Key, "Allow changing system settings", Color(0xFFEDA300))
        Text(
            "Accent colour and device name are system settings. Android only lets this app change them after you grant it " +
                "WRITE_SECURE_SETTINGS once. Either run this on a computer connected with adb:",
            style = MaterialTheme.typography.bodyMedium,
        )
        Surface(shape = RoundedCornerShape(12.dp), color = MaterialTheme.colorScheme.surfaceContainerHighest) {
            Row(Modifier.padding(start = 14.dp, end = 4.dp, top = 4.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(
                    RootGrant.ADB_COMMAND,
                    fontFamily = FontFamily.Monospace,
                    style = MaterialTheme.typography.bodySmall,
                    modifier = Modifier.weight(1f).padding(vertical = 8.dp),
                )
                TextButton(onClick = actions.onCopyAdb) {
                    Icon(Icons.Outlined.ContentCopy, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Copy")
                }
            }
        }
        Text(
            "or grant it with root. gbOS86 ships KernelSU: open the KernelSU manager, allow root (superuser) for " +
                "Experience UI Desktop Kit, then press the button. The app runs exactly one root command, " +
                "\"${RootGrant.GRANT_COMMAND}\", and nothing else.",
            style = MaterialTheme.typography.bodyMedium,
        )
        FilledTonalButton(onClick = actions.onGrantRoot, enabled = state.busy == null) {
            BusyLabel(state.busy == Busy.ROOT, "Grant with root (KernelSU)")
        }
        Note("The wallpaper works without this permission.")
    }
}

@Composable
private fun WallpaperCard(state: UiState, actions: UiActions) {
    Section {
        CardTitle(Icons.Outlined.Wallpaper, "Wallpaper", Color(0xFF5E6BFF))
        val size = state.wallpaperSize
        val ratio = (if (size != null) size.width.toFloat() / size.height else 16f / 9f).coerceIn(0.4f, 3f)
        Box(
            Modifier
                // At most 560dp wide and 320dp tall (a portrait display gives a narrow preview).
                .widthIn(max = minOf(560f, 320f * ratio).dp)
                .fillMaxWidth()
                .aspectRatio(ratio)
                .clip(RoundedCornerShape(16.dp))
                .background(Color(Palette.NEUTRAL_6)),
            contentAlignment = Alignment.Center,
        ) {
            val preview = state.wallpaperPreview
            if (preview != null) {
                Image(preview, contentDescription = "Experience wallpaper preview", contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
            } else {
                CircularProgressIndicator()
            }
        }
        Text(
            "A calm Experience gradient with the Experience mark, drawn on this device" +
                (if (size != null) " at ${size.width} x ${size.height} pixels" else "") + " (the display size, at most 3840 x 2160).",
            style = MaterialTheme.typography.bodyMedium,
        )
        Button(onClick = actions.onApplyWallpaper, enabled = state.busy == null && state.wallpaperAllowed) {
            BusyLabel(state.busy == Busy.WALLPAPER, "Apply Experience wallpaper")
        }
        Note(
            if (state.wallpaperAllowed) {
                "Sets the home and lock screen. Your current wallpaper cannot be saved first; Reset returns to the system default wallpaper."
            } else {
                "This system does not allow apps to set the wallpaper."
            },
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun AccentCard(state: UiState, actions: UiActions) {
    Section {
        CardTitle(Icons.Outlined.Palette, "Accent colour", Color(0xFF9B6BFF))
        Text(
            "Sets a Material You preset colour, as the Wallpaper & style picker does. Your colour style and other theme choices are kept (Monochrome changes to Tonal spot, so the colour shows).",
            style = MaterialTheme.typography.bodyMedium,
        )
        FlowRow(horizontalArrangement = Arrangement.spacedBy(14.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Palette.ACCENTS.forEach { accent ->
                val selected = state.currentAccent != null && Palette.accentOf(state.currentAccent) == accent
                val enabled = state.canWriteSecure && state.busy == null
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    val c = Color(accent.seed)
                    Box(
                        Modifier
                            .size(52.dp)
                            .clip(CircleShape)
                            .background(c)
                            .border(
                                if (selected) 3.dp else 1.dp,
                                if (selected) MaterialTheme.colorScheme.onSurface else Color.White.copy(alpha = 0.4f),
                                CircleShape,
                            )
                            .clickable(enabled = enabled, role = Role.RadioButton) { actions.onApplyAccent(accent) }
                            .semantics {
                                contentDescription = "${accent.name} accent"
                                this.selected = selected
                            },
                        contentAlignment = Alignment.Center,
                    ) {
                        if (selected) Icon(Icons.Outlined.Check, contentDescription = null, tint = if (c.luminance() > 0.4f) Color.Black else Color.White)
                    }
                    Spacer(Modifier.height(4.dp))
                    Text(accent.name, style = MaterialTheme.typography.labelMedium)
                }
            }
        }
        if (state.busy == Busy.ACCENT) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
        Note(
            if (state.canWriteSecure) {
                "Writes Settings.Secure theme_customization_overlay_packages (merged, unknown keys kept). The previous value is saved for Reset."
            } else {
                "Needs the permission above."
            },
        )
    }
}

@Composable
private fun DeviceNameCard(state: UiState, actions: UiActions) {
    Section {
        CardTitle(Icons.Outlined.Computer, "Device name", Color(0xFF14B8C4))
        var text by rememberSaveable { mutableStateOf(DeviceName.DEFAULT) }
        val check = DeviceName.validate(text)
        OutlinedTextField(
            value = text,
            onValueChange = { text = it },
            label = { Text("Name") },
            singleLine = true,
            isError = check is DeviceName.Result.Invalid,
            supportingText = {
                Text(if (check is DeviceName.Result.Invalid) check.reason else "Current: ${state.currentDeviceName ?: "not set (Settings shows the model)"}")
            },
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
            modifier = Modifier.fillMaxWidth(),
        )
        Button(
            onClick = { if (check is DeviceName.Result.Valid) actions.onApplyName(check.name) },
            enabled = state.canWriteSecure && state.busy == null && check is DeviceName.Result.Valid,
        ) { BusyLabel(state.busy == Busy.NAME, "Set device name") }
        Note(
            "Writes Settings.Global device_name, the name Settings shows under About. It is a display name only: " +
                "the model, ro.product.* properties and serial number are not changed. Bluetooth and hotspot keep the names set in their own settings.",
        )
    }
}

@Composable
private fun ResetCard(state: UiState, actions: UiActions) {
    var confirm by remember { mutableStateOf(false) }
    Section {
        CardTitle(Icons.Outlined.RestartAlt, "Reset", Color(0xFFF2554A))
        Text(
            "Puts back the accent setting and device name saved before Desktop Kit changed them (or removes only Desktop Kit's " +
                "accent keys when nothing was saved), and clears Desktop Kit's wallpaper so the system default returns.",
            style = MaterialTheme.typography.bodyMedium,
        )
        OutlinedButton(onClick = { confirm = true }, enabled = state.busy == null) {
            BusyLabel(state.busy == Busy.RESET, "Reset Desktop Kit changes")
        }
    }
    if (confirm) {
        AlertDialog(
            onDismissRequest = { confirm = false },
            title = { Text("Reset Desktop Kit changes?") },
            text = { Text("Accent and device name go back to their saved values; Desktop Kit's wallpaper is replaced by the system default.") },
            confirmButton = { TextButton(onClick = { confirm = false; actions.onReset() }) { Text("Reset") } },
            dismissButton = { TextButton(onClick = { confirm = false }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun AboutCard(state: UiState) {
    Section {
        CardTitle(Icons.Outlined.Info, "About", Color(0xFF6E7C93))
        Text("Version ${state.versionName}", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Medium)
        Text("Built for gbOS86 commit ${GBOS86_COMMIT.take(7)} ($GBOS86_URL)", style = MaterialTheme.typography.bodyMedium)
        listOf(
            "No system properties are changed (nothing under ro.*).",
            "No identity spoofing: model, fingerprint, serial number, verified boot and attestation are left alone.",
            "No network access: the app has no INTERNET permission.",
            "Changes only the wallpaper, the Material You accent setting and the device name, and can reset them.",
            "Not tested on a device.",
        ).forEach { Text("\u2022 $it", style = MaterialTheme.typography.bodyMedium) }
        Note("Experience UI Desktop Kit is an unofficial add-on. gbOS86 is a separate project with its own authors.")
    }
}
