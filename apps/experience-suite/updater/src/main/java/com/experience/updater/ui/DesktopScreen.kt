package com.experience.updater.ui

import androidx.activity.compose.BackHandler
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
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Android
import androidx.compose.material.icons.outlined.Apps
import androidx.compose.material.icons.outlined.Computer
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.Layers
import androidx.compose.material.icons.automirrored.outlined.MenuBook
import androidx.compose.material.icons.outlined.NotificationsOff
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material.icons.outlined.Usb
import androidx.compose.material.icons.outlined.VerifiedUser
import androidx.compose.material.icons.outlined.WarningAmber
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.experience.design.components.ExperienceScaffold
import com.experience.design.components.GlassCard
import com.experience.design.components.GroupedRow
import com.experience.design.components.ScreenColumn
import com.experience.design.components.SectionHeader
import com.experience.design.components.SwitchRow
import com.experience.updater.desktop.DesktopCheckResult
import com.experience.updater.desktop.DesktopCheckState
import com.experience.updater.desktop.DesktopDownloadState
import com.experience.updater.desktop.DesktopGuide
import com.experience.updater.desktop.DesktopOs
import com.experience.updater.desktop.DesktopRelease
import com.experience.updater.desktop.DesktopSystem
import com.experience.updater.desktop.InstalledApp
import com.experience.updater.desktop.ReleaseNotes
import com.experience.updater.download.DownloadService
import java.text.DateFormat
import java.util.Date

data class DesktopUiState(
    val system: DesktopSystem,
    val android: String,
    val sdk: Int,
    val check: DesktopCheckState,
    val download: DesktopDownloadState,
    val apps: List<InstalledApp>,
    val autoCheck: Boolean,
    val notificationsAllowed: Boolean,
)

class DesktopUiActions(
    val onCheck: () -> Unit = {},
    val onDownload: (DesktopRelease) -> Unit = {},
    val onPause: () -> Unit = {},
    val onCancel: () -> Unit = {},
    val onDelete: (DesktopDownloadState.Verified) -> Unit = {},
    val onDismiss: () -> Unit = {},
    val onAutoCheck: (Boolean) -> Unit = {},
    val onNotificationSettings: () -> Unit = {},
)

/** Experience Desktop OS mode: Desktop OS releases, the image download and the upgrade steps. */
@Composable
fun DesktopUpdaterContent(state: DesktopUiState, actions: DesktopUiActions, startWithGuide: Boolean = false) {
    var guide by rememberSaveable { mutableStateOf(startWithGuide) }
    if (guide) {
        BackHandler { guide = false }
        UpgradeGuide(state) { guide = false }
        return
    }
    ExperienceScaffold(title = "Experience Updater") { padding ->
        Column(Modifier.verticalScroll(rememberScrollState())) {
            ScreenColumn(padding) {
                ThisPc(state)
                Spacer(Modifier.height(20.dp))
                CheckArea(state, actions) { guide = true }
                Spacer(Modifier.height(20.dp))
                AppsSection(state.apps)
                Spacer(Modifier.height(20.dp))
                SettingsSection(state, actions)
                Spacer(Modifier.height(24.dp))
                Text(
                    "Releases come from github.com/tahmidgaming700/Experience-Ui-Apps and are checked against the release's SHA256SUMS. " +
                        "The updater only downloads: it never changes the running system and never asks for root.",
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
private fun ThisPc(state: DesktopUiState) {
    SectionHeader("This PC")
    val rows = listOf(
        Triple("System", "${DesktopOs.PRODUCT} ${state.system.versionText}", Icons.Outlined.Computer),
        Triple("Android version", "Android ${state.android} (API ${state.sdk})", Icons.Outlined.Android),
        Triple("Base", state.system.base.ifBlank { "Not reported" }, Icons.Outlined.Layers),
    )
    rows.forEachIndexed { i, (t, v, icon) -> GroupedRow(title = t, summary = v, icon = icon, index = i, count = rows.size) }
}

@Composable
private fun CheckArea(state: DesktopUiState, actions: DesktopUiActions, openGuide: () -> Unit) {
    val checking = state.check is DesktopCheckState.Checking
    Button(onClick = actions.onCheck, enabled = !checking, modifier = Modifier.fillMaxWidth()) {
        if (checking) {
            CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
            Spacer(Modifier.width(10.dp))
            Text("Checking…")
        } else Text("Check for updates")
    }
    val done = state.check as? DesktopCheckState.Done ?: return
    Spacer(Modifier.height(16.dp))
    when (val r = done.result) {
        is DesktopCheckResult.Available -> {
            ReleaseCard(r.latest, if (r.current == null) "Newest version (the installed version is not known)" else "Update available", state.system)
            Spacer(Modifier.height(12.dp))
            DownloadArea(r.latest, state, actions, openGuide)
        }
        is DesktopCheckResult.UpToDate -> GlassCard {
            Column {
                Text("Up to date", style = MaterialTheme.typography.titleMedium)
                Text(
                    "${DesktopOs.PRODUCT} ${state.system.versionText} is the newest version" +
                        (r.latest?.let { " (newest published: ${it.version})." } ?: "."),
                    style = MaterialTheme.typography.bodyMedium,
                )
                r.keptImage?.let {
                    Text(
                        "$it, downloaded earlier, is still in Downloads. Delete it with Files when you no longer need it.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
        DesktopCheckResult.NoRelease -> GlassCard { Text("No ${DesktopOs.PRODUCT} release with an installation image is published yet.", style = MaterialTheme.typography.bodyMedium) }
        is DesktopCheckResult.Error -> GlassCard {
            Column {
                Text("Couldn't check", style = MaterialTheme.typography.titleMedium)
                Text(r.message, style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
    Spacer(Modifier.height(8.dp))
    Text(
        "Last checked ${DateFormat.getTimeInstance(DateFormat.SHORT).format(Date(done.checkedAt))}",
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(horizontal = 8.dp),
    )
}

@Composable
private fun ReleaseCard(r: DesktopRelease, label: String, system: DesktopSystem) {
    var all by rememberSaveable { mutableStateOf(false) }
    // the notes' own title repeats the card's
    val notes = ReleaseNotes.lines(r.notes).let { l ->
        if (l.firstOrNull()?.let { it.kind == ReleaseNotes.Kind.Heading && it.text.startsWith("${DesktopOs.PRODUCT} ${r.version}") } == true) l.drop(1).dropWhile { it.kind == ReleaseNotes.Kind.Blank } else l
    }
    val shown = if (all) notes else notes.take(NOTES_PREVIEW_LINES)
    GlassCard {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(label, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
            Text("${DesktopOs.PRODUCT} ${r.version}", style = MaterialTheme.typography.titleLarge)
            val facts = listOfNotNull(
                "Installed: ${system.versionText}",
                r.publishedAt.takeIf { it > 0 }?.let { "Published ${DateFormat.getDateInstance(DateFormat.MEDIUM).format(Date(it))}" },
                "Image ${DownloadService.formatSize(r.image.size)}" + if (r.image.files.size > 1) " in ${r.image.files.size} parts" else "",
                if (r.prerelease) "Pre-release" else null,
            )
            Text(facts.joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (shown.isNotEmpty()) Spacer(Modifier.height(4.dp))
            shown.forEach { NoteLine(it) }
            if (notes.size > NOTES_PREVIEW_LINES) {
                TextButton(onClick = { all = !all }) { Text(if (all) "Show less" else "Show all release notes") }
            }
        }
    }
}

private const val NOTES_PREVIEW_LINES = 14

@Composable
private fun NoteLine(l: ReleaseNotes.Line) {
    when (l.kind) {
        ReleaseNotes.Kind.Heading -> Text(l.text, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(top = 4.dp))
        ReleaseNotes.Kind.Bullet -> Row {
            Text("•", modifier = Modifier.width(16.dp), style = MaterialTheme.typography.bodyMedium)
            Text(l.text, style = MaterialTheme.typography.bodyMedium)
        }
        ReleaseNotes.Kind.Text -> Text(l.text, style = MaterialTheme.typography.bodyMedium)
        ReleaseNotes.Kind.Blank -> Spacer(Modifier.height(4.dp))
    }
}

@Composable
private fun DownloadArea(r: DesktopRelease, state: DesktopUiState, actions: DesktopUiActions, openGuide: () -> Unit) {
    val dl = state.download.takeIf { it.release?.tag == r.tag } ?: DesktopDownloadState.Idle
    val other = state.download.release?.takeIf { it.tag != r.tag && state.download !is DesktopDownloadState.Verified }
    if (other != null && state.download !is DesktopDownloadState.Failed && state.download !is DesktopDownloadState.Paused) {
        Notice(Icons.Outlined.Info, "Another download is running", "${DesktopOs.PRODUCT} ${other.version} is being downloaded or checked.")
        return
    }
    fun pct(done: Long, total: Long) = if (total > 0) done.toFloat() / total else 0f
    when (dl) {
        DesktopDownloadState.Idle -> {
            Button(onClick = { actions.onDownload(r) }, modifier = Modifier.fillMaxWidth()) { Text("Download to Downloads") }
            Text(
                "Saves ${r.image.isoName} (${DownloadService.formatSize(r.image.size)}) in the Downloads folder" +
                    (if (r.image.files.size > 1) ", joining its ${r.image.files.size} parts" else "") +
                    ", then checks it against the release's SHA256SUMS.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(top = 6.dp),
            )
        }
        is DesktopDownloadState.Preparing -> {
            LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
            Text("Reading the release's checksums…", style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = 6.dp))
        }
        is DesktopDownloadState.Running -> {
            LinearProgressIndicator(progress = { pct(dl.done, dl.total) }, modifier = Modifier.fillMaxWidth())
            Text("${DownloadService.formatSize(dl.done)} of ${DownloadService.formatSize(dl.total)}", style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = 6.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = actions.onPause, modifier = Modifier.weight(1f)) { Text("Pause") }
                OutlinedButton(onClick = actions.onCancel, modifier = Modifier.weight(1f)) { Text("Cancel") }
            }
        }
        is DesktopDownloadState.Paused -> {
            LinearProgressIndicator(progress = { pct(dl.done, dl.total) }, modifier = Modifier.fillMaxWidth())
            Text("Paused at ${DownloadService.formatSize(dl.done)} of ${DownloadService.formatSize(dl.total)}", style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = 6.dp))
            // MediaStore removes unfinished (pending) files after about a week
            Text(
                "Android may delete a download that stays paused for about a week; it then starts again from the beginning.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = { actions.onDownload(r) }, modifier = Modifier.weight(1f)) { Text("Resume") }
                OutlinedButton(onClick = actions.onCancel, modifier = Modifier.weight(1f)) { Text("Cancel") }
            }
        }
        is DesktopDownloadState.Verifying -> {
            LinearProgressIndicator(progress = { pct(dl.done, dl.total) }, modifier = Modifier.fillMaxWidth())
            Text("Reading the file back and checking its SHA-256…", style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = 6.dp))
        }
        is DesktopDownloadState.Failed -> {
            Notice(Icons.Outlined.WarningAmber, "Download not verified", dl.message, error = true)
            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = { actions.onDismiss(); actions.onDownload(r) }, modifier = Modifier.weight(1f)) { Text(if (dl.canResume) "Resume" else "Download again") }
                OutlinedButton(onClick = actions.onDismiss, modifier = Modifier.weight(1f)) { Text("Dismiss") }
            }
        }
        is DesktopDownloadState.Verified -> {
            Notice(Icons.Outlined.VerifiedUser, "Downloaded and verified", "${dl.saved.displayName} is in ${dl.saved.path.substringBeforeLast('/')} and matches the release's SHA256SUMS.")
            Spacer(Modifier.height(8.dp))
            FilledTonalButton(onClick = openGuide, modifier = Modifier.fillMaxWidth()) { Text("How to upgrade") }
            TextButton(onClick = { actions.onDelete(dl) }) { Text("Delete the download") }
        }
    }
    if (dl !is DesktopDownloadState.Verified) {
        TextButton(onClick = openGuide) { Text("How to upgrade") }
    }
}

@Composable
private fun AppsSection(apps: List<InstalledApp>) {
    SectionHeader("Experience apps on this PC")
    apps.forEachIndexed { i, a ->
        GroupedRow(title = a.name, summary = a.version?.let { "Version $it" } ?: "Not installed", icon = Icons.Outlined.Apps, index = i, count = apps.size)
    }
    Text(
        "For information: these apps are updated together with ${DesktopOs.PRODUCT}.",
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(horizontal = 8.dp, vertical = 6.dp),
    )
}

@Composable
private fun SettingsSection(state: DesktopUiState, actions: DesktopUiActions) {
    SectionHeader("Settings")
    SwitchRow(
        title = "Check automatically",
        summary = if (state.autoCheck) "Once a day; a notification when a newer ${DesktopOs.PRODUCT} is published" else "Off: check by hand",
        checked = state.autoCheck, onCheckedChange = actions.onAutoCheck, icon = Icons.Outlined.Schedule, index = 0, count = 1,
    )
    if (!state.notificationsAllowed) {
        Spacer(Modifier.height(12.dp))
        Notice(
            Icons.Outlined.NotificationsOff, "Notifications are off",
            "Automatic checks and started downloads still run, but nothing tells you about a new version or a finished download.",
            action = "Turn on" to actions.onNotificationSettings,
        )
    }
}

@Composable
private fun UpgradeGuide(state: DesktopUiState, onBack: () -> Unit) {
    val r = (state.check as? DesktopCheckState.Done)?.result.let { (it as? DesktopCheckResult.Available)?.latest }
    val version = r?.version?.toString() ?: "<version>"
    val iso = r?.image?.isoName ?: "the downloaded ISO"
    ExperienceScaffold(title = "How to upgrade", onBack = onBack) { padding ->
        Column(Modifier.verticalScroll(rememberScrollState())) {
            ScreenColumn(padding) {
                Notice(Icons.Outlined.WarningAmber, "Back up your data first", DesktopGuide.caveats.joinToString("\n\n"), error = true)
                Spacer(Modifier.height(16.dp))
                SectionHeader("Steps")
                GlassCard {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        DesktopGuide.upgradeSteps(iso, version).forEachIndexed { i, step ->
                            Row {
                                Text("${i + 1}.", modifier = Modifier.width(28.dp), fontWeight = FontWeight.SemiBold)
                                Text(step, style = MaterialTheme.typography.bodyMedium)
                            }
                        }
                    }
                }
                Spacer(Modifier.height(16.dp))
                Notice(
                    Icons.Outlined.Usb, "The updater does not install anything",
                    "It never writes to the system or to a USB stick. The steps above are done by you, with the installer on the stick.",
                )
                Spacer(Modifier.height(12.dp))
                Notice(
                    Icons.AutoMirrored.Outlined.MenuBook, "Where these steps come from",
                    "They follow the installer's own script (install/scripts/1-install of the base's installer, pinned in desktop-os/base.lock).",
                )
                Spacer(Modifier.height(32.dp))
            }
        }
    }
}
