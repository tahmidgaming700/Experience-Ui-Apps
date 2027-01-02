package com.experience.settings.ui.pages

import android.text.format.DateUtils
import android.text.format.Formatter
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.CloudOff
import androidx.compose.material.icons.outlined.ErrorOutline
import androidx.compose.material.icons.outlined.HourglassEmpty
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.SystemUpdate
import androidx.compose.material.icons.outlined.Warning
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import com.experience.design.components.SectionHeader
import com.experience.design.system.SystemInfo
import com.experience.design.theme.ExperienceShape
import com.experience.settings.earthos.EarthCheckState
import com.experience.settings.earthos.EarthDownloadState
import com.experience.settings.earthos.EarthInstallState
import com.experience.settings.earthos.EarthOsUpdate
import com.experience.settings.ui.Group
import com.experience.settings.ui.InfoRow
import com.experience.settings.ui.PageScaffold
import com.experience.settings.update.Root
import com.experience.updater.logic.CheckResult
import com.experience.updater.logic.Channels
import com.experience.updater.logic.InstallSteps
import com.experience.updater.logic.Offer
import com.experience.updater.logic.RecoveryPaths
import com.experience.updater.logic.Selection

/**
 * Settings > System > EarthOS Update. The same OTA flow the standalone EarthOS Updater runs —
 * check the Pixel Experience manifest, show the offer, download (multi-connection) and verify,
 * then hand the verified recovery zip to the recovery — driven through the shared :updater-core
 * ([EarthOsUpdate], which wraps Manifests / Selection / RecoveryPaths / Segmenter). Stateless
 * [EarthOsUpdateContent] so tests can render every state. boot_tested=false.
 */
@Composable
fun EarthOsUpdatePage(onBack: (() -> Unit)?) {
    val context = LocalContext.current
    var beta by remember { mutableStateOf(false) }
    val check by EarthOsUpdate.check.collectAsState()
    val download by EarthOsUpdate.download.collectAsState()
    val install by EarthOsUpdate.install.collectAsState()
    LaunchedEffect(beta) { EarthOsUpdate.check(beta) }
    EarthOsUpdateContent(
        onBack = onBack,
        beta = beta,
        onBeta = { beta = it },
        check = check,
        download = download,
        install = install,
        onCheck = { EarthOsUpdate.check(beta) },
    )
}

@Composable
internal fun EarthOsUpdateContent(
    onBack: (() -> Unit)?,
    beta: Boolean,
    onBeta: (Boolean) -> Unit,
    check: EarthCheckState,
    download: EarthDownloadState,
    install: EarthInstallState = EarthInstallState.Idle,
    onCheck: () -> Unit = {},
    rootHelp: String = Root.helpText(SystemInfo.prop("ro.experience.su")),
) {
    PageScaffold("EarthOS Update", onBack) {
        InstalledGroup()
        ChannelPicker(beta, onBeta)
        Spacer(Modifier.height(8.dp))
        StatusCard(check, onCheck)
        val offer = (check as? EarthCheckState.Done)?.result?.let { it as? CheckResult.Available }?.offer
        if (offer != null) {
            OfferGroup(offer)
            if (!offer.build.bootTested) {
                Notice(Icons.Outlined.Warning, "Not boot-tested", "The maintainers have not confirmed this build boots on real hardware yet. Keep a backup and a way to reflash.")
            }
            Spacer(Modifier.height(16.dp))
            DownloadSection(offer, download, install, rootHelp)
        }
    }
}

@Composable
private fun InstalledGroup() {
    Group("Installed") {
        row { i, n -> InfoRow("Current version", SystemInfo.experienceDisplayVersion, i, n) }
        row { i, n -> InfoRow("Build number", SystemInfo.experienceBuildNumber, i, n) }
        row { i, n -> InfoRow("Android security patch", SystemInfo.securityPatch.ifBlank { "Not reported" }, i, n) }
        row { i, n -> InfoRow("Update source", EarthOsUpdate.manifestName(), i, n) }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ChannelPicker(beta: Boolean, onBeta: (Boolean) -> Unit) {
    SectionHeader("Update channel")
    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
        Channels.ALL.forEachIndexed { i, c ->
            SegmentedButton(
                selected = (c == Channels.BETA) == beta,
                onClick = { onBeta(c == Channels.BETA) },
                shape = SegmentedButtonDefaults.itemShape(i, Channels.ALL.size),
                label = { Text(c.replaceFirstChar { it.uppercase() }) },
            )
        }
    }
    Text(
        if (beta) "Beta builds arrive sooner and may have bugs." else "Stable builds are recommended for everyday use.",
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
    )
}

@Composable
private fun StatusCard(check: EarthCheckState, onCheck: () -> Unit) {
    val (icon, title, body) = when (check) {
        EarthCheckState.Idle, EarthCheckState.Checking -> Triple(Icons.Outlined.HourglassEmpty, "Checking for updates…", "Contacting ${java.net.URI(EarthOsUpdate.manifestUrl()).host ?: "the update server"}")
        is EarthCheckState.Done -> when (val r = check.result) {
            is CheckResult.Available -> Triple(Icons.Outlined.SystemUpdate, "Update available", "${r.offer.build.label} (build ${r.offer.build.buildNumber}) is ready to download.")
            is CheckResult.UpToDate -> Triple(Icons.Outlined.CheckCircle, "Your system is up to date", r.note)
            is CheckResult.NotPublished -> Triple(Icons.Outlined.CloudOff, "No build published yet", "No ${r.channel} build is published for download yet.")
            is CheckResult.Error -> Triple(Icons.Outlined.ErrorOutline, "Couldn't check for updates", r.message)
        }
    }
    Surface(shape = ExperienceShape.hero, color = MaterialTheme.colorScheme.primaryContainer, contentColor = MaterialTheme.colorScheme.onPrimaryContainer, modifier = Modifier.fillMaxWidth().animateContentSize()) {
        Column(Modifier.padding(24.dp).semantics { liveRegion = LiveRegionMode.Polite }) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (check is EarthCheckState.Checking || check is EarthCheckState.Idle) CircularProgressIndicator(Modifier.size(32.dp))
                else Icon(icon, contentDescription = null, modifier = Modifier.size(32.dp))
                Spacer(Modifier.size(16.dp))
                Text(title, style = MaterialTheme.typography.headlineSmall)
            }
            Spacer(Modifier.height(8.dp))
            Text(body, style = MaterialTheme.typography.bodyMedium)
            if (check is EarthCheckState.Done) {
                Text("Last checked " + DateUtils.getRelativeTimeSpanString(check.checkedAt), style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = 4.dp))
                Spacer(Modifier.height(12.dp))
                OutlinedButton(onClick = onCheck) { Text("Check again") }
            }
        }
    }
}

@Composable
private fun OfferGroup(offer: Offer) {
    val context = LocalContext.current
    val b = offer.build
    Group("What's new") {
        row { i, n -> InfoRow(b.label, "${Selection.androidName(b)} · build ${b.buildNumber}" + (if (b.date.isNotBlank()) " · ${b.date}" else ""), i, n) }
        if (b.size > 0) row { i, n -> InfoRow("Download size", Formatter.formatFileSize(context, b.size), i, n) }
        if (b.changelog.isNotBlank()) row { i, n -> InfoRow("Changelog", b.changelog, i, n) }
    }
    if (offer.eraseReason != null) {
        Notice(Icons.Outlined.Warning, "This erases the phone", offer.eraseReason!!)
    }
}

@Composable
private fun DownloadSection(offer: Offer, state: EarthDownloadState, install: EarthInstallState, rootHelp: String) {
    val context = LocalContext.current
    Surface(shape = ExperienceShape.listSingle, color = MaterialTheme.colorScheme.surfaceContainer, modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(20.dp).semantics { liveRegion = LiveRegionMode.Polite }, verticalArrangement = Arrangement.spacedBy(8.dp)) {
            when (state) {
                EarthDownloadState.Idle -> {
                    Text(
                        "Downloads the recovery zip to " + (if (EarthOsUpdate.recoveryKind() == RecoveryPaths.Kind.HARMONY) "the microSD card" else "storage") +
                            " with several connections and verifies it with SHA-256 before use.",
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    Button(onClick = { EarthOsUpdate.startDownload(context, offer.build) }) { Text("Download") }
                }
                is EarthDownloadState.Downloading -> {
                    val fraction = if (state.total > 0) (state.done.toFloat() / state.total).coerceIn(0f, 1f) else null
                    val conns = if (state.connections > 1) " · ${state.connections} connections" else ""
                    Text("Downloading… " + Formatter.formatShortFileSize(context, state.done) + (if (state.total > 0) " of " + Formatter.formatShortFileSize(context, state.total) else "") + conns)
                    if (fraction != null) LinearProgressIndicator(progress = { fraction }, modifier = Modifier.fillMaxWidth()) else LinearProgressIndicator(Modifier.fillMaxWidth())
                    TextButton(onClick = EarthOsUpdate::cancelDownload) { Text("Cancel") }
                }
                EarthDownloadState.Verifying -> {
                    Text("Verifying checksum…")
                    LinearProgressIndicator(Modifier.fillMaxWidth())
                }
                is EarthDownloadState.Failed -> {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Outlined.ErrorOutline, contentDescription = null, tint = MaterialTheme.colorScheme.error)
                        Spacer(Modifier.size(8.dp))
                        Text(state.message, color = MaterialTheme.colorScheme.error)
                    }
                    Button(onClick = { EarthOsUpdate.startDownload(context, offer.build) }) { Text("Try again") }
                }
                is EarthDownloadState.Ready -> ReadySection(offer, state, install, rootHelp)
            }
        }
    }
}

@Composable
private fun ReadySection(offer: Offer, ready: EarthDownloadState.Ready, install: EarthInstallState, rootHelp: String) {
    val context = LocalContext.current
    Row(verticalAlignment = Alignment.CenterVertically) {
        Icon(Icons.Outlined.CheckCircle, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
        Spacer(Modifier.size(8.dp))
        Text("Downloaded and verified", style = MaterialTheme.typography.titleMedium)
    }
    Text(InstallSteps.automaticNote(offer), style = MaterialTheme.typography.bodyMedium)
    when (val i = install) {
        EarthInstallState.Idle -> Button(onClick = { EarthOsUpdate.installWithRecovery(context, ready) }) { Text("Install now") }
        is EarthInstallState.Working -> {
            Text(i.step)
            LinearProgressIndicator(Modifier.fillMaxWidth())
        }
        is EarthInstallState.Queued -> Text(i.message, color = MaterialTheme.colorScheme.error)
        is EarthInstallState.NeedsRoot -> {
            Text(i.reason, color = MaterialTheme.colorScheme.error)
            Notice(Icons.Outlined.Info, "Turning on root (phh-su)", rootHelp)
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Button(onClick = { EarthOsUpdate.installWithRecovery(context, ready) }) { Text("Try again") }
                TextButton(onClick = EarthOsUpdate::dismissInstall) { Text("Dismiss") }
            }
        }
        is EarthInstallState.Failed -> {
            Text(i.message, color = MaterialTheme.colorScheme.error)
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Button(onClick = { EarthOsUpdate.installWithRecovery(context, ready) }) { Text("Try again") }
                TextButton(onClick = EarthOsUpdate::dismissInstall) { Text("Dismiss") }
            }
        }
    }
    Text("Or install it yourself from recovery:", style = MaterialTheme.typography.bodyMedium)
    SelectionContainer {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("File: ${ready.file.absolutePath}", style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace)
            Text("SHA-256: ${ready.build.sha256}", style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace)
            InstallSteps.manual(ready.file.name, ready.file.parentFile?.name ?: "the download folder", offer).forEachIndexed { idx, step ->
                Text("${idx + 1}. $step", style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
    TextButton(onClick = { EarthOsUpdate.deleteDownload(ready.file) }) { Text("Delete download") }
}

@Composable
private fun Notice(icon: ImageVector, title: String, body: String) {
    Surface(shape = ExperienceShape.listSingle, color = MaterialTheme.colorScheme.tertiaryContainer, contentColor = MaterialTheme.colorScheme.onTertiaryContainer, modifier = Modifier.fillMaxWidth().padding(top = 12.dp)) {
        Row(Modifier.padding(16.dp)) {
            Icon(icon, contentDescription = null)
            Spacer(Modifier.size(12.dp))
            Column {
                Text(title, style = MaterialTheme.typography.titleMedium)
                Text(body, style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
}
