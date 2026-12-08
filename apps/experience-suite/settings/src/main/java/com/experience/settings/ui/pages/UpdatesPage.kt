package com.experience.settings.ui.pages

import android.content.Context
import android.os.Build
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
import com.experience.design.tv.LocalIsTv
import com.experience.settings.ui.Group
import com.experience.settings.ui.InfoRow
import com.experience.settings.ui.PageScaffold
import com.experience.settings.update.ChannelBuild
import com.experience.settings.update.CheckState
import com.experience.settings.update.DownloadState
import com.experience.settings.update.InstallMethod
import com.experience.settings.update.InstallState
import com.experience.settings.update.Root
import com.experience.settings.update.UpdateLogic
import com.experience.settings.update.UpdateStatus
import com.experience.settings.update.Updater

private fun prefs(context: Context) = context.getSharedPreferences("updates", Context.MODE_PRIVATE)

/** Outcome of the last TWRP install, seen on the first visit after it. */
internal data class LastInstall(val installed: Boolean, val target: String)

/** Reads (and clears) the pending TWRP install recorded by [Updater.installWithTwrp]. */
private fun takeLastInstall(context: Context): LastInstall? {
    val p = prefs(context)
    val target = p.getString("pending_build", null) ?: return null
    p.edit().remove("pending_build").remove("pending_from").apply()
    return LastInstall(installed = Updater.installedBuild == target, target = target)
}

@Composable
fun UpdatesPage(onBack: (() -> Unit)?) {
    val context = LocalContext.current
    var channel by remember { mutableStateOf(prefs(context).getString("channel", null) ?: Updater.defaultChannel()) }
    var method by remember { mutableStateOf(InstallMethod.of(prefs(context).getString("method", null)) ?: Updater.defaultMethod()) }
    var lastInstall by remember { mutableStateOf(takeLastInstall(context)) }
    val check by Updater.check.collectAsState()
    val download by Updater.download.collectAsState()
    val install by Updater.install.collectAsState()
    LaunchedEffect(channel) { Updater.check(context, channel) }
    // A major upgrade (newer Android) installs with TWRP when the device can: the recovery zip
    // keeps apps and data. Not saved, and the user can still pick Fastboot (PC) for it.
    val offered = ((check as? CheckState.Done)?.status as? UpdateStatus.Available)?.build
    LaunchedEffect(offered?.buildNumber) {
        if (offered != null) method = UpdateLogic.preferredMethod(offered, Build.VERSION.SDK_INT, method, Updater.hasDynamicPartitions)
    }
    UpdatesContent(
        onBack = onBack,
        channel = channel,
        onChannel = { c -> channel = c; prefs(context).edit().putString("channel", c).apply() },
        check = check,
        download = download,
        onCheck = { Updater.check(context, channel) },
        method = method,
        onMethod = { m -> method = m; prefs(context).edit().putString("method", m.key).apply() },
        install = install,
        onInstallTwrp = { ready -> Updater.installWithTwrp(context, ready) },
        lastInstall = lastInstall,
        onDismissLastInstall = { lastInstall = null },
    )
}

/**
 * The System updates page for a given check and download state (stateless, so tests can
 * render every state).
 *
 * Phone and tablet: what is installed, the channel, then the result of the check.
 * TV: the two-pane layout leaves this pane about 370dp of height at 1080p, which the
 * Installed group and the channel picker fill on their own, so the result of the check
 * (checking / up to date / update available with version, size and the download) comes
 * first, where a TV user sees it without scrolling; Installed and the channel follow.
 */
@Composable
internal fun UpdatesContent(
    onBack: (() -> Unit)?,
    channel: String,
    onChannel: (String) -> Unit,
    check: CheckState,
    download: DownloadState,
    onCheck: () -> Unit,
    method: InstallMethod = InstallMethod.Fastboot,
    onMethod: (InstallMethod) -> Unit = {},
    install: InstallState = InstallState.Idle,
    onInstallTwrp: (DownloadState.Ready) -> Unit = {},
    lastInstall: LastInstall? = null,
    onDismissLastInstall: () -> Unit = {},
    deviceSdk: Int = Build.VERSION.SDK_INT,
    rootHelp: String = Root.helpText(SystemInfo.prop("ro.experience.su")),
) {
    val tv = LocalIsTv.current
    val actions = InstallActions(method, install, onInstallTwrp, deviceSdk, rootHelp)
    PageScaffold("System updates", onBack) {
        lastInstall?.let { LastInstallNotice(it, onDismissLastInstall) }
        if (tv) {
            CheckResult(channel, check, download, onCheck, tv = true, actions)
            InstalledGroup()
            ChannelPicker(channel, onChannel)
            MethodPicker(method, onMethod, download)
        } else {
            InstalledGroup()
            ChannelPicker(channel, onChannel)
            MethodPicker(method, onMethod, download)
            Spacer(Modifier.height(8.dp))
            CheckResult(channel, check, download, onCheck, tv = false, actions)
        }
    }
}

/** Install method, TWRP state and the TWRP action, passed down to the download section. */
private class InstallActions(
    val method: InstallMethod,
    val install: InstallState,
    val onInstallTwrp: (DownloadState.Ready) -> Unit,
    val deviceSdk: Int,
    val rootHelp: String,
)

@Composable
private fun LastInstallNotice(last: LastInstall, onDismiss: () -> Unit) {
    if (last.installed) {
        Notice(Icons.Outlined.CheckCircle, "Update installed", "TWRP installed build ${last.target}.")
    } else {
        Notice(
            Icons.Outlined.Warning, "The TWRP install didn't change the system",
            "This is still build ${Updater.installedBuild}. TWRP may have stopped with a message: devices with dynamic partitions " +
                "must flash the image from fastbootd, and a recovery other than TWRP ignores OpenRecoveryScript. " +
                "You can install the zip from TWRP's Install menu, or switch the install method to Fastboot (PC).",
        )
    }
    TextButton(onClick = onDismiss) { Text("Dismiss") }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun MethodPicker(method: InstallMethod, onMethod: (InstallMethod) -> Unit, download: DownloadState) {
    // Switching mid-download would mislabel the file being fetched.
    val busy = download is DownloadState.Downloading || download is DownloadState.Verifying
    SectionHeader("Install method")
    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
        InstallMethod.entries.forEachIndexed { i, m ->
            SegmentedButton(
                selected = method == m,
                enabled = !busy,
                onClick = { onMethod(m) },
                shape = SegmentedButtonDefaults.itemShape(i, InstallMethod.entries.size),
                label = { Text(m.label) },
            )
        }
    }
    val text = when (method) {
        InstallMethod.Twrp -> "Downloads the recovery zip and installs it with TWRP automatically (OpenRecoveryScript). " +
            "Needs TWRP as your recovery and root: Experience UI includes phh-su for this, Magisk isn't needed." +
            (if (Updater.hasDynamicPartitions) " This device uses dynamic partitions, so the zip can't write the system partition: use Fastboot (PC)." else "")
        InstallMethod.Fastboot -> "Downloads the system image; you flash it from a computer in fastbootd."
    }
    Text(
        text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
    )
}

@Composable
private fun InstalledGroup() {
    val context = LocalContext.current
    Group("Installed") {
        row { i, n -> InfoRow("Current version", SystemInfo.experienceDisplayVersion, i, n) }
        row { i, n -> InfoRow("Build number", SystemInfo.experienceBuildNumber, i, n) }
        row { i, n -> InfoRow("Android security patch", SystemInfo.securityPatch.ifBlank { "Not reported" }, i, n) }
        row { i, n -> InfoRow("Update source", Updater.manifestName(context), i, n) }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ChannelPicker(channel: String, onChannel: (String) -> Unit) {
    SectionHeader("Update channel")
    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
        UpdateLogic.CHANNELS.forEachIndexed { i, c ->
            SegmentedButton(
                selected = channel == c,
                onClick = { onChannel(c) },
                shape = SegmentedButtonDefaults.itemShape(i, UpdateLogic.CHANNELS.size),
                label = { Text(c.replaceFirstChar { it.uppercase() }) },
            )
        }
    }
    Text(
        if (channel == "beta") "Beta builds arrive sooner and may have bugs." else "Stable builds are recommended for everyday use.",
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
    )
}

/**
 * The status card, then the offered build and its download. On TV the offer and its
 * action share the first screen of the pane: the card carries the version, the size and
 * the Download button, download progress follows right under it, then the build details.
 */
@Composable
private fun CheckResult(channel: String, check: CheckState, download: DownloadState, onCheck: () -> Unit, tv: Boolean, actions: InstallActions) {
    val context = LocalContext.current
    val available = (check as? CheckState.Done)?.status as? UpdateStatus.Available
    val downloadBuild = available?.build ?: (download as? DownloadState.Ready)?.build
    if (tv) Spacer(Modifier.height(12.dp))
    StatusCard(
        check, onCheck, tv,
        onDownload = if (tv && available != null && download is DownloadState.Idle) ({ Updater.startDownload(context, available.build, actions.method) }) else null,
    )

    val build = when (val c = check) {
        is CheckState.Done -> when (val s = c.status) {
            is UpdateStatus.Available -> s.build
            is UpdateStatus.UpToDate -> s.build
            is UpdateStatus.NotPublished -> s.build
            is UpdateStatus.Error -> null
        }
        else -> null
    }
    // A newer Android than the device runs: say so before anything is downloaded or installed.
    // Its notice carries the boot-tested warning, so the generic one is not repeated.
    val major = (available?.build ?: downloadBuild)?.takeIf { UpdateLogic.isMajorUpgrade(it, actions.deviceSdk) }
    val untested = major == null && build != null && !build.bootTested && build.url != null
    @Composable fun untestedNotice() =
        Notice(Icons.Outlined.Warning, "Not boot-tested", "The maintainers have not confirmed this build boots on real hardware yet. Keep a backup and a way to reflash.")
    if (major != null) {
        Notice(Icons.Outlined.Warning, "Major upgrade", UpdateLogic.majorUpgradeNotice(major, viaTwrp = actions.method == InstallMethod.Twrp))
    }

    // TV: the warning belongs next to the Download button in the card.
    if (tv && untested) untestedNotice()
    if (tv && downloadBuild != null && download !is DownloadState.Idle) {
        Spacer(Modifier.height(12.dp))
        DownloadSection(context, downloadBuild, download, actions)
    }

    if (build != null) {
        Group(if (available != null) "What's new" else "Latest $channel build") {
            row { i, n -> InfoRow(build.display, "Version ${build.version} · build ${build.buildNumber}" + (if (build.date.isNotBlank()) " · ${build.date}" else ""), i, n) }
            if (build.variant.isNotBlank()) row { i, n -> InfoRow("Variant", build.variant, i, n) }
            if (build.size > 0) row { i, n -> InfoRow("Download size", Formatter.formatFileSize(context, build.size), i, n) }
            if (build.changelog.isNotBlank()) row { i, n -> InfoRow("Changelog", build.changelog, i, n) }
        }
        if (!tv && untested) untestedNotice()
    }

    if (!tv && downloadBuild != null) {
        Spacer(Modifier.height(16.dp))
        DownloadSection(context, downloadBuild, download, actions)
    }
}

@Composable
private fun StatusCard(check: CheckState, onCheck: () -> Unit, tv: Boolean, onDownload: (() -> Unit)? = null) {
    val context = LocalContext.current
    val (icon, title, body) = when (check) {
        CheckState.Idle, CheckState.Checking -> Triple(Icons.Outlined.HourglassEmpty, "Checking for updates…", "Contacting ${java.net.URI(Updater.manifestUrl(context)).host ?: "the update server"}")
        is CheckState.Done -> when (val s = check.status) {
            is UpdateStatus.UpToDate -> Triple(Icons.Outlined.CheckCircle, "Your system is up to date", "Build ${s.build.buildNumber} is the latest on this channel.")
            is UpdateStatus.Available -> Triple(Icons.Outlined.SystemUpdate, "Update available", "${s.build.display} (build ${s.build.buildNumber}) is ready to download.")
            is UpdateStatus.NotPublished -> Triple(Icons.Outlined.CloudOff, "No build published yet", "${s.build.display} is announced on this channel, but no image has been published for download.")
            is UpdateStatus.Error -> Triple(Icons.Outlined.ErrorOutline, "Couldn't check for updates", s.message)
        }
    }
    Surface(shape = ExperienceShape.hero, color = MaterialTheme.colorScheme.primaryContainer, contentColor = MaterialTheme.colorScheme.onPrimaryContainer, modifier = Modifier.fillMaxWidth().animateContentSize()) {
        Column(Modifier.padding(24.dp).semantics { liveRegion = LiveRegionMode.Polite }) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (check is CheckState.Checking || check is CheckState.Idle) CircularProgressIndicator(Modifier.size(32.dp))
                else Icon(icon, contentDescription = null, modifier = Modifier.size(32.dp))
                Spacer(Modifier.size(16.dp))
                Text(title, style = MaterialTheme.typography.headlineSmall)
            }
            Spacer(Modifier.height(8.dp))
            Text(body, style = MaterialTheme.typography.bodyMedium)
            // TV: version and size in the card itself, the first thing on the pane.
            val offered = ((check as? CheckState.Done)?.status as? UpdateStatus.Available)?.build
            if (tv && offered != null) {
                Text(
                    "Version ${offered.version}" + (if (offered.size > 0) " · " + Formatter.formatFileSize(context, offered.size) + " download" else ""),
                    style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 4.dp),
                )
            }
            if (check is CheckState.Done) {
                Text("Last checked " + DateUtils.getRelativeTimeSpanString(check.checkedAt), style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = 4.dp))
                Spacer(Modifier.height(12.dp))
                if (onDownload != null) {
                    // TV: the download is the first action of the pane.
                    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        Button(onClick = onDownload) { Text("Download") }
                        OutlinedButton(onClick = onCheck) { Text("Check again") }
                    }
                    Text(
                        "Saved to this app's storage and verified with SHA-256 before use.",
                        style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = 8.dp),
                    )
                } else {
                    OutlinedButton(onClick = onCheck) { Text("Check again") }
                }
            }
        }
    }
}

@Composable
private fun DownloadSection(context: Context, build: ChannelBuild, state: DownloadState, actions: InstallActions) {
    Surface(shape = ExperienceShape.listSingle, color = MaterialTheme.colorScheme.surfaceContainer, modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(20.dp).semantics { liveRegion = LiveRegionMode.Polite }, verticalArrangement = Arrangement.spacedBy(8.dp)) {
            when (state) {
                DownloadState.Idle -> {
                    Text(
                        (if (actions.method == InstallMethod.Twrp) "Downloads the recovery zip" else "Downloads the system image") +
                            " to this app's storage and verifies it with SHA-256 before use.",
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    Button(onClick = { Updater.startDownload(context, build, actions.method) }) { Text("Download") }
                }
                is DownloadState.Downloading -> {
                    val fraction = if (state.total > 0) (state.done.toFloat() / state.total).coerceIn(0f, 1f) else null
                    Text("Downloading… " + Formatter.formatShortFileSize(context, state.done) + (if (state.total > 0) " of " + Formatter.formatShortFileSize(context, state.total) else ""))
                    if (fraction != null) LinearProgressIndicator(progress = { fraction }, modifier = Modifier.fillMaxWidth()) else LinearProgressIndicator(Modifier.fillMaxWidth())
                    TextButton(onClick = Updater::cancelDownload) { Text("Cancel") }
                }
                DownloadState.Verifying -> {
                    Text("Verifying checksum…")
                    LinearProgressIndicator(Modifier.fillMaxWidth())
                }
                is DownloadState.Failed -> {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Outlined.ErrorOutline, contentDescription = null, tint = MaterialTheme.colorScheme.error)
                        Spacer(Modifier.size(8.dp))
                        Text(state.message, color = MaterialTheme.colorScheme.error)
                    }
                    Button(onClick = { Updater.startDownload(context, build, actions.method) }) { Text("Try again") }
                }
                is DownloadState.Ready -> InstallInstructions(state, actions)
            }
        }
    }
}

@Composable
private fun InstallInstructions(state: DownloadState.Ready, actions: InstallActions) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Icon(Icons.Outlined.CheckCircle, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
        Spacer(Modifier.size(8.dp))
        Text("Downloaded and verified", style = MaterialTheme.typography.titleMedium)
    }
    val zip = state.file.name.endsWith(".zip")
    if (zip) TwrpInstall(state, actions)
    Text(
        if (zip) "Or install it yourself from recovery:"
        else "Experience UI is a generic system image: it is installed by flashing from a computer. This app never flashes the device itself.",
        style = MaterialTheme.typography.bodyMedium,
    )
    SelectionContainer {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("File: ${state.file.absolutePath}", style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace)
            state.sha256?.let { Text("SHA-256: $it", style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace) }
            UpdateLogic.installSteps(state.file.name, state.file.parentFile?.absolutePath).forEachIndexed { i, step ->
                Text("${i + 1}. $step", style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
    TextButton(onClick = { Updater.deleteDownload(state.file) }) { Text("Delete download") }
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

/** "Install with TWRP now": root check, OpenRecoveryScript, reboot to recovery. */
@Composable
private fun TwrpInstall(state: DownloadState.Ready, actions: InstallActions) {
    when (val i = actions.install) {
        InstallState.Idle -> {
            Text(
                "Settings will ask for root, move the zip to the microSD card if it isn't there yet (TWRP can't read encrypted " +
                    "internal storage), tell TWRP to install it (OpenRecoveryScript) and reboot into recovery. " +
                    "When TWRP shows the result, tap Reboot System.",
                style = MaterialTheme.typography.bodyMedium,
            )
            Button(onClick = { actions.onInstallTwrp(state) }) { Text("Install with TWRP now") }
        }
        is InstallState.Working -> {
            Text(i.step)
            LinearProgressIndicator(Modifier.fillMaxWidth())
        }
        is InstallState.NeedsRoot -> {
            Text(i.reason, color = MaterialTheme.colorScheme.error)
            RootHelp(actions.rootHelp)
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Button(onClick = { actions.onInstallTwrp(state) }) { Text("Try again") }
                TextButton(onClick = Updater::dismissInstallError) { Text("Dismiss") }
            }
        }
        is InstallState.Failed -> {
            Text(i.message, color = MaterialTheme.colorScheme.error)
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Button(onClick = { actions.onInstallTwrp(state) }) { Text("Try again") }
                TextButton(onClick = Updater::dismissInstallError) { Text("Dismiss") }
            }
        }
    }
}

/** How to turn on root with the phh-su in the image ([Root.helpText]: 1.x arm64_bgS or 2.0). */
@Composable
private fun RootHelp(text: String) {
    Notice(Icons.Outlined.Info, "Turning on root (phh-su)", text)
}
