package com.experience.updater.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AdminPanelSettings
import androidx.compose.material.icons.outlined.Android
import androidx.compose.material.icons.outlined.Build
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.Layers
import androidx.compose.material.icons.outlined.MoreVert
import androidx.compose.material.icons.outlined.NotificationsOff
import androidx.compose.material.icons.outlined.PhonelinkErase
import androidx.compose.material.icons.outlined.Science
import androidx.compose.material.icons.outlined.SdCard
import androidx.compose.material.icons.outlined.SwapHoriz
import androidx.compose.material.icons.outlined.SystemUpdate
import androidx.compose.material.icons.outlined.WarningAmber
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.experience.design.components.EmptyState
import com.experience.design.components.ExperienceScaffold
import com.experience.design.components.GlassCard
import com.experience.design.components.GroupedRow
import com.experience.design.components.ScreenColumn
import com.experience.design.components.SectionHeader
import com.experience.design.components.SwitchRow
import com.experience.updater.CheckState
import com.experience.updater.InstallState
import com.experience.updater.download.DownloadService
import com.experience.updater.download.DownloadState
import com.experience.updater.download.Saved
import com.experience.updater.logic.BetaEnroll
import com.experience.updater.logic.CheckResult
import com.experience.updater.logic.DeviceGate
import com.experience.updater.logic.InstallSteps
import com.experience.updater.logic.Offer
import com.experience.updater.logic.OfferKind
import com.experience.updater.logic.OsBuild
import com.experience.updater.logic.OsLane
import com.experience.updater.logic.Selection
import com.experience.updater.logic.Source
import java.text.DateFormat
import java.util.Date

data class SystemSummary(val android: String, val sdk: Int, val build: String, val base: String, val installedBuild: String?)

data class UiState(
    val gate: DeviceGate.Result,
    val system: SystemSummary,
    val source: Source,
    val beta: Boolean,
    val check: CheckState,
    val download: DownloadState,
    val install: InstallState,
    /** Path of an `su` binary, or null (no root). */
    val suPath: String?,
    val sdCard: Boolean,
    val notificationsAllowed: Boolean,
    /** Build number recorded as being installed (the user started its install), if any. */
    val pendingBuild: String? = null,
    /** Which OS line the front end shows. */
    val osLane: OsLane = OsLane.EarthOS,
    /** The tester confirmed a local beta-enrolment ID. */
    val betaEnrolled: Boolean = false,
    val betaEmail: String? = null,
    val betaId: String? = null,
    /** Admin mode unlocked (owner entered a matching admin key). Client-side convenience only. */
    val adminUnlocked: Boolean = false,
    val adminEmail: String? = null,
)

class UiActions(
    val onCheck: () -> Unit = {},
    val onBeta: (Boolean) -> Unit = {},
    val onSwitchSource: () -> Unit = {},
    val onDownload: (OsBuild) -> Unit = {},
    val onPause: () -> Unit = {},
    val onDelete: (DownloadState.Ready) -> Unit = {},
    val onInstallRoot: (Offer, Saved) -> Unit = { _, _ -> },
    val onDismissInstall: () -> Unit = {},
    val onDismissDownload: () -> Unit = {},
    val onNotificationSettings: () -> Unit = {},
    val onCancelQueued: () -> Unit = {},
    /** The user is about to install the build by hand from the recovery. */
    val onMarkInstalling: (OsBuild) -> Unit = {},
    /** Switch the shown OS line (EarthOS Android ROM, or Altura OS Mobile). */
    val onSwitchLane: (OsLane) -> Unit = {},
    /** Beta enrolment confirmed locally: (email, id). */
    val onEnrollBeta: (String, String) -> Unit = { _, _ -> },
    val onLeaveBeta: () -> Unit = {},
    /** Admin unlock confirmed locally: (email, admin key). */
    val onUnlockAdmin: (String, String) -> Unit = { _, _ -> },
    val onLockAdmin: () -> Unit = {},
)

@Composable
fun UpdaterContent(state: UiState, actions: UiActions) {
    var showEnroll by rememberSaveable { mutableStateOf(false) }
    var showAdmin by rememberSaveable { mutableStateOf(false) }
    if (showEnroll) {
        BetaEnrollmentScreen(
            onBack = { showEnroll = false },
            onEnrolled = { email, id -> actions.onEnrollBeta(email, id); showEnroll = false },
        )
        return
    }
    if (showAdmin) {
        AdminUnlockDialog(
            onDismiss = { showAdmin = false },
            onUnlock = { email, key -> actions.onUnlockAdmin(email, key); showAdmin = false },
        )
    }
    ExperienceScaffold(
        title = "Software update",
        actions = { OverflowMenu(state, actions, onEnroll = { showEnroll = true }, onAdmin = { showAdmin = true }) },
    ) { padding ->
        Column(Modifier.verticalScroll(rememberScrollState())) {
            ScreenColumn(padding) {
                when {
                    // Admin mode lets the owner's own phone past the device gate (warnings stay intact).
                    !state.gate.supported && !state.adminUnlocked -> EmptyState(
                        icon = Icons.Outlined.PhonelinkErase,
                        title = DeviceGate.UNSUPPORTED,
                        body = state.gate.message.removePrefix(DeviceGate.UNSUPPORTED).trimStart('.', ' ').ifEmpty { null },
                    )
                    state.osLane == OsLane.AlturaMobile -> AlturaLane()
                    else -> EarthOsLane(state, actions)
                }
                if (state.adminUnlocked) {
                    Spacer(Modifier.height(20.dp))
                    AdminPanel(state, actions)
                }
                Spacer(Modifier.height(24.dp))
                Text(
                    "Builds come from github.com/tahmidgaming700/Experience-Ui-Apps and are checked against the manifest's SHA-256 before use. " +
                        "Pixel Experience reports a Pixel identity to some Google apps (PixelPropsUtils, upstream); this updater adds nothing of the kind.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = 8.dp),
                )
                Spacer(Modifier.height(32.dp))
            }
        }
    }
}

@Composable
private fun OverflowMenu(state: UiState, actions: UiActions, onEnroll: () -> Unit, onAdmin: () -> Unit) {
    var open by remember { mutableStateOf(false) }
    IconButton(onClick = { open = true }) { Icon(Icons.Outlined.MoreVert, contentDescription = "More") }
    DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
        if (state.osLane != OsLane.EarthOS) {
            DropdownMenuItem(text = { Text("Switch to EarthOS") }, onClick = { open = false; actions.onSwitchLane(OsLane.EarthOS) })
        }
        if (state.osLane != OsLane.AlturaMobile) {
            DropdownMenuItem(text = { Text("Switch to Altura OS Mobile") }, onClick = { open = false; actions.onSwitchLane(OsLane.AlturaMobile) })
        }
        if (state.betaEnrolled) {
            DropdownMenuItem(text = { Text("Leave the beta program") }, onClick = { open = false; actions.onLeaveBeta() })
        } else {
            DropdownMenuItem(text = { Text("Enroll in the beta program") }, onClick = { open = false; onEnroll() })
        }
        if (state.adminUnlocked) {
            DropdownMenuItem(
                text = { Text("Lock admin access") },
                leadingIcon = { Icon(Icons.Outlined.AdminPanelSettings, contentDescription = null) },
                onClick = { open = false; actions.onLockAdmin() },
            )
        } else {
            DropdownMenuItem(
                text = { Text("Admin access") },
                leadingIcon = { Icon(Icons.Outlined.AdminPanelSettings, contentDescription = null) },
                onClick = { open = false; onAdmin() },
            )
        }
    }
}

@Composable
private fun AdminUnlockDialog(onDismiss: () -> Unit, onUnlock: (String, String) -> Unit) {
    var email by rememberSaveable { mutableStateOf("") }
    var key by rememberSaveable { mutableStateOf("") }
    var error by rememberSaveable { mutableStateOf(false) }
    val emailOk = BetaEnroll.isValidEmail(email)
    AlertDialog(
        onDismissRequest = onDismiss,
        icon = { Icon(Icons.Outlined.AdminPanelSettings, contentDescription = null) },
        title = { Text("Admin access") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(
                    "Enter the owner email and its admin key. This is a client-side convenience unlock for your own phone — it is not a security boundary.",
                    style = MaterialTheme.typography.bodyMedium,
                )
                OutlinedTextField(
                    value = email, onValueChange = { email = it; error = false }, singleLine = true,
                    label = { Text("Owner email") }, isError = email.isNotEmpty() && !emailOk, modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = key, onValueChange = { key = it; error = false }, singleLine = true,
                    label = { Text("Admin key (AD-…)") }, isError = error, modifier = Modifier.fillMaxWidth(),
                )
                if (error) Text("That key doesn't match this email.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            }
        },
        confirmButton = {
            TextButton(
                enabled = emailOk && BetaEnroll.canonical(key).isNotEmpty(),
                onClick = { if (BetaEnroll.adminMatches(key, email)) onUnlock(email.trim(), key.trim()) else error = true },
            ) { Text("Unlock") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

@Composable
private fun AdminPanel(state: UiState, actions: UiActions) {
    SectionHeader("Admin / developer")
    GlassCard {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("Admin mode is on.", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
            Text(
                "Client-side convenience only (not a security boundary). Beta is forced on; the device gate is bypassed; OS lanes switch freely. Erase and not-boot-tested warnings still apply.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            val lines = listOf(
                "Owner" to (state.adminEmail ?: "—"),
                "Device gate" to (if (state.gate.supported) "supported" else "unsupported (bypassed): ${state.gate.message}"),
                "Gate evidence" to state.gate.evidence.joinToString(", ").ifEmpty { "—" },
                "Source / channel" to "${state.source.title} · ${if (state.beta) "beta" else "stable"}",
                "OS lane" to state.osLane.display,
                "su path" to (state.suPath ?: "none"),
                "Pending build" to (state.pendingBuild ?: "—"),
                "Installed build" to (state.system.installedBuild ?: "unknown"),
            )
            lines.forEach { (k, v) ->
                Row { Text("$k: ", fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodySmall); Text(v, style = MaterialTheme.typography.bodySmall) }
            }
            TextButton(onClick = actions.onLockAdmin) { Text("Lock admin access") }
        }
    }
}

@Composable
private fun EarthOsLane(state: UiState, actions: UiActions) {
    val done = state.check as? CheckState.Done
    val offer = (done?.result as? CheckResult.Available)?.offer
    val dl = if (offer != null) state.download.takeIf { com.experience.updater.UpdaterModel.isFor(it, offer.build) } ?: DownloadState.Idle else DownloadState.Idle
    val versionLine = "EarthOS · ${state.system.base} · " + (state.system.installedBuild ?: "Android ${state.system.android}")

    when {
        dl is DownloadState.Running -> {
            val frac = if (dl.total > 0) dl.done.toFloat() / dl.total else 0f
            UpdateHero("EarthOS", "OS", versionLine, "Downloading…", ringFraction = frac, ringCenter = "${(frac * 100).toInt()}%")
        }
        dl is DownloadState.Verifying -> UpdateHero("EarthOS", "OS", versionLine, "Checking the downloaded file…", ringCenter = "✓")
        offer != null -> UpdateHero("EarthOS", "OS", versionLine, "Update available", statusEmphasis = true)
        done?.result is CheckResult.UpToDate -> UpdateHero("EarthOS", "OS", versionLine, "Your software is up to date", statusEmphasis = true)
        state.check is CheckState.Checking -> UpdateHero("EarthOS", "OS", versionLine, "Checking…")
        else -> UpdateHero("EarthOS", "OS", versionLine, "Tap “Check for updates”")
    }

    Spacer(Modifier.height(20.dp))
    CheckSection(state, actions)
    Spacer(Modifier.height(20.dp))
    BetaBanner(enrolled = state.betaEnrolled, onClick = { if (state.betaEnrolled) actions.onLeaveBeta() })
    Spacer(Modifier.height(20.dp))
    SourceSection(state, actions)
    Spacer(Modifier.height(20.dp))
    SystemSection(state.system)
}

@Composable
private fun AlturaLane() {
    UpdateHero(
        "Altura OS Mobile", "Mobile",
        "Debian 13 · Droidian base · for the Huawei Y9 2019",
        "A full Linux phone OS",
        statusEmphasis = true,
    )
    Spacer(Modifier.height(20.dp))
    Notice(
        Icons.Outlined.Info, "Not an over-the-air update",
        "Altura OS Mobile replaces Android with Linux; it is installed, not updated over the air. The updater can't push it to you here.",
    )
    Spacer(Modifier.height(16.dp))
    SectionHeader("How to install it")
    GlassCard {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf(
                "Flash Harmony Internet Recovery to the recovery partition (signature-gated).",
                "In Harmony Internet Recovery, choose Altura OS Mobile and your edition: Phosh or Plasma Mobile.",
                "It fetches the signed image over the network and installs it, replacing Android.",
                "Nothing here is boot-tested; keep a stable EarthOS build to return to.",
            ).forEachIndexed { i, step ->
                Row { Text("${i + 1}.", modifier = Modifier.width(24.dp), fontWeight = FontWeight.SemiBold); Text(step, style = MaterialTheme.typography.bodyMedium) }
            }
        }
    }
}

@Composable
private fun SystemSection(s: SystemSummary) {
    SectionHeader("This phone")
    val rows = listOf(
        Triple("Android version", "Android ${s.android} (API ${s.sdk})", Icons.Outlined.Android),
        Triple("System", s.base, Icons.Outlined.Layers),
        Triple("Build", s.build, Icons.Outlined.Build),
        Triple("Installed build", s.installedBuild ?: "Not known (not installed with this updater)", Icons.Outlined.Info),
    )
    rows.forEachIndexed { i, (t, v, icon) -> GroupedRow(title = t, summary = v, icon = icon, index = i, count = rows.size) }
}

@Composable
private fun SourceSection(state: UiState, actions: UiActions) {
    SectionHeader("Update source")
    val other = if (state.source == Source.PixelExperience) Source.ExperienceUi else Source.PixelExperience
    GroupedRow(
        title = state.source.title,
        summary = "Channel: ${if (state.beta) "beta" else "stable"}",
        icon = Icons.Outlined.SystemUpdate,
        index = 0, count = 3,
    )
    SwitchRow(
        title = "Beta channel",
        summary = if (state.beta) "Beta builds of ${state.source.title}" else "Off: stable builds only",
        checked = state.beta, onCheckedChange = actions.onBeta, icon = Icons.Outlined.Science, index = 1, count = 3,
    )
    GroupedRow(
        title = "Switch to ${other.title}",
        summary = if (other == Source.ExperienceUi) "EarthOS 2.0 (Android 12L). From Android 13 or newer this is a downgrade that erases the phone."
        else "Pixel Experience builds for this phone",
        icon = Icons.Outlined.SwapHoriz,
        index = 2, count = 3,
        onClick = actions.onSwitchSource,
    )
}

@Composable
private fun CheckSection(state: UiState, actions: UiActions) {
    val checking = state.check is CheckState.Checking
    Button(onClick = actions.onCheck, enabled = !checking, modifier = Modifier.fillMaxWidth()) {
        if (checking) {
            CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
            Spacer(Modifier.width(10.dp))
            Text("Checking…")
        } else Text("Check for updates")
    }
    if (!state.sdCard) {
        Spacer(Modifier.height(12.dp))
        Notice(Icons.Outlined.SdCard, "No microSD card", "Updates are saved to the microSD card because the recovery can't read the phone's encrypted storage. Insert a card before downloading.")
    }
    if (!state.notificationsAllowed) {
        Spacer(Modifier.height(12.dp))
        Notice(Icons.Outlined.NotificationsOff, "Notifications are off", "Downloads still run, but their progress shows only here.", action = "Turn on" to actions.onNotificationSettings)
    }
    val done = state.check as? CheckState.Done
    if (done != null) CheckResultSection(done, state, actions)
}

@Composable
private fun CheckResultSection(done: CheckState.Done, state: UiState, actions: UiActions) {
    Spacer(Modifier.height(16.dp))
    when (val r = done.result) {
        is CheckResult.Available -> OfferCard(r.offer, state, actions)
        is CheckResult.UpToDate -> GlassCard { Column { Text("Up to date", style = MaterialTheme.typography.titleMedium); Text(r.note, style = MaterialTheme.typography.bodyMedium) } }
        is CheckResult.NotPublished -> GlassCard { Text("No ${Selection.channelName(r.channel)} build of ${state.source.title} is published yet.", style = MaterialTheme.typography.bodyMedium) }
        is CheckResult.Error -> GlassCard { Column { Text("Couldn't check", style = MaterialTheme.typography.titleMedium); Text(r.message, style = MaterialTheme.typography.bodyMedium) } }
    }
    Spacer(Modifier.height(8.dp))
    Text(
        "Last checked ${DateFormat.getTimeInstance(DateFormat.SHORT).format(Date(done.checkedAt))}",
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(horizontal = 8.dp),
    )
}

@Composable
internal fun Notice(icon: androidx.compose.ui.graphics.vector.ImageVector, title: String, body: String, error: Boolean = false, action: Pair<String, () -> Unit>? = null) {
    val cs = MaterialTheme.colorScheme
    Surface(
        color = if (error) cs.errorContainer else cs.secondaryContainer,
        contentColor = if (error) cs.onErrorContainer else cs.onSecondaryContainer,
        shape = RoundedCornerShape(20.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Row(Modifier.padding(16.dp), verticalAlignment = Alignment.Top) {
            Icon(icon, contentDescription = null)
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                Text(body, style = MaterialTheme.typography.bodyMedium)
                if (action != null) TextButton(onClick = action.second) { Text(action.first) }
            }
        }
    }
}

private fun kindText(o: Offer): String = when (o.kind) {
    OfferKind.Update -> "Update"
    OfferKind.Upgrade -> "Upgrade to ${Selection.androidName(o.build)}"
    OfferKind.Switch -> "Switch to ${o.build.label}"
    OfferKind.Downgrade -> "Downgrade to ${Selection.androidName(o.build)}"
}

@Composable
private fun OfferCard(offer: Offer, state: UiState, actions: UiActions) {
    val b = offer.build
    GlassCard {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(kindText(offer), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
            Text(b.label, style = MaterialTheme.typography.titleLarge)
            Text(
                "${Selection.androidName(b)} · ${b.buildNumber}" + (if (b.date.isNotBlank()) " · ${b.date}" else "") +
                    (if (b.size > 0) " · ${DownloadService.formatSize(b.size)}" else ""),
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (!b.bootTested) Text("Not boot-tested: nobody has confirmed this build starts on a phone.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            if (offer.installedUnknown) Text("The updater can't tell which build is installed, so it offers the newest one.", style = MaterialTheme.typography.bodySmall)
            if (b.changelog.isNotBlank()) Text(b.changelog, style = MaterialTheme.typography.bodyMedium)
        }
    }
    if (offer.eraseData) {
        Spacer(Modifier.height(12.dp))
        Notice(Icons.Outlined.WarningAmber, "This erases the phone", offer.eraseReason ?: "", error = true)
    }
    Spacer(Modifier.height(12.dp))
    // A download (or its check) of another build is running: one at a time.
    val busyOther = state.download.takeIf { !com.experience.updater.UpdaterModel.isFor(it, b) }?.let {
        when (it) {
            is DownloadState.Running -> it.build
            is DownloadState.Verifying -> it.build
            else -> null
        }
    }
    if (busyOther != null) {
        Notice(
            Icons.Outlined.SdCard, "Another download is running",
            "${busyOther.label} (${busyOther.buildNumber}) is being downloaded or checked. Pause it to download this build instead; " +
                "the earlier build's file is then deleted from the card.",
        )
        if (state.download is DownloadState.Running) {
            Spacer(Modifier.height(8.dp))
            OutlinedButton(onClick = actions.onPause, modifier = Modifier.fillMaxWidth()) { Text("Pause the other download") }
        }
        return
    }
    val dl = state.download.takeIf { com.experience.updater.UpdaterModel.isFor(it, b) } ?: DownloadState.Idle
    when (dl) {
        DownloadState.Idle -> Button(onClick = { actions.onDownload(b) }, enabled = state.sdCard, modifier = Modifier.fillMaxWidth()) {
            Text("Download to microSD card")
        }
        is DownloadState.Running -> {
            // Progress is shown by the hero ring above; here just the size and a cancel.
            Text(
                "${DownloadService.formatSize(dl.done)} of ${DownloadService.formatSize(dl.total)}",
                style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(bottom = 6.dp),
            )
            OutlinedButton(onClick = actions.onPause, modifier = Modifier.fillMaxWidth()) { Text("Cancel") }
        }
        is DownloadState.Verifying -> {
            Text("Reading the file on the microSD card back and checking its SHA-256…", style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(bottom = 6.dp))
        }
        is DownloadState.Failed -> {
            Notice(Icons.Outlined.WarningAmber, if (dl.noSdCard) "microSD card required" else "Download stopped", dl.message, error = true)
            Spacer(Modifier.height(8.dp))
            Button(onClick = { actions.onDismissDownload(); actions.onDownload(b) }, enabled = state.sdCard, modifier = Modifier.fillMaxWidth()) { Text("Download (resume)") }
        }
        is DownloadState.Ready -> ReadySection(offer, dl, state, actions)
    }
}

@Composable
private fun ReadySection(offer: Offer, ready: DownloadState.Ready, state: UiState, actions: UiActions) {
    var confirm by remember { mutableStateOf(false) }
    Text("Downloaded and verified: ${ready.saved.displayName} is in ${ready.saved.folder} on the microSD card.", style = MaterialTheme.typography.bodyMedium)
    Spacer(Modifier.height(12.dp))
    SectionHeader("Install from the recovery")
    GlassCard {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            InstallSteps.manual(ready.saved.displayName, ready.saved.folder, offer).forEachIndexed { i, step ->
                Row { Text("${i + 1}.", modifier = Modifier.width(24.dp), fontWeight = FontWeight.SemiBold); Text(step, style = MaterialTheme.typography.bodyMedium) }
            }
        }
    }
    Spacer(Modifier.height(12.dp))
    when (val inst = state.install) {
        is InstallState.Working -> Text(inst.step, style = MaterialTheme.typography.bodyMedium)
        is InstallState.Failed -> {
            Notice(Icons.Outlined.WarningAmber, "Automatic install didn't start", inst.message, error = true)
            TextButton(onClick = actions.onDismissInstall) { Text("OK") }
        }
        is InstallState.Queued -> {
            Notice(Icons.Outlined.WarningAmber, "Install queued in the recovery", inst.message, error = true)
            Spacer(Modifier.height(8.dp))
            OutlinedButton(onClick = actions.onCancelQueued, modifier = Modifier.fillMaxWidth()) { Text("Cancel the queued install") }
            TextButton(onClick = actions.onDismissInstall) { Text("Keep it queued") }
        }
        is InstallState.Info -> {
            Notice(Icons.Outlined.Info, "Done", inst.message)
            TextButton(onClick = actions.onDismissInstall) { Text("OK") }
        }
        InstallState.Idle -> if (state.suPath != null) {
            FilledTonalButton(onClick = { confirm = true }, modifier = Modifier.fillMaxWidth()) { Text("Install automatically (root)") }
            Text(
                "An su binary was found (${state.suPath}). Root access is asked for when you tap the button.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        } else {
            Text(
                "No root (su) on this system, so follow the steps above. Nothing else is needed.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
    // Manual install: the build is recorded as being installed only when the user says so.
    if (state.install !is InstallState.Working && state.install !is InstallState.Queued) {
        if (state.pendingBuild == offer.build.buildNumber) {
            Text(
                "Recorded: you are installing ${offer.build.buildNumber}. After the restart the updater counts it as installed.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        } else {
            OutlinedButton(onClick = { actions.onMarkInstalling(offer.build) }, modifier = Modifier.fillMaxWidth()) {
                Text("I'm installing it now from the recovery")
            }
            Text(
                "Tap this before you restart into the recovery, so the updater recognises the build afterwards.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
    TextButton(onClick = { actions.onDelete(ready) }) { Text("Delete the download") }
    if (confirm) {
        AlertDialog(
            onDismissRequest = { confirm = false },
            title = { Text("Install automatically?") },
            text = { Text(InstallSteps.automaticNote(offer) + (offer.eraseReason?.let { "\n\n$it" } ?: "")) },
            confirmButton = { TextButton(onClick = { confirm = false; actions.onInstallRoot(offer, ready.saved) }) { Text("Restart and install") } },
            dismissButton = { TextButton(onClick = { confirm = false }) { Text("Cancel") } },
        )
    }
}
