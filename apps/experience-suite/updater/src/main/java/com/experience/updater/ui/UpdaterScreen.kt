package com.experience.updater.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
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
import androidx.compose.material.icons.outlined.FolderZip
import androidx.compose.material.icons.outlined.NotificationsOff
import androidx.compose.material.icons.outlined.PhonelinkErase
import androidx.compose.material.icons.outlined.RestartAlt
import androidx.compose.material.icons.outlined.SdCard
import androidx.compose.material.icons.outlined.WarningAmber
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.experience.design.components.EmptyState
import com.experience.design.components.ExperienceScaffold
import com.experience.design.components.GlassCard
import com.experience.design.components.GroupedRow
import com.experience.design.components.SectionHeader
import com.experience.design.components.SwitchRow
import com.experience.design.theme.ExperienceShape
import com.experience.updater.CheckState
import com.experience.updater.InstallState
import com.experience.updater.LocalStage
import com.experience.updater.logic.AlturaBuild
import com.experience.updater.logic.AlturaEdition
import com.experience.updater.logic.AlturaState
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
    /** Local update: a user-picked .zip being copied/staged. */
    val localStage: LocalStage = LocalStage.Idle,
    /** The Altura Mobile shell the Altura lane shows. */
    val alturaEdition: AlturaEdition = AlturaEdition.Phosh,
    /** The Altura lane's fetched awareness of the latest published builds. */
    val altura: AlturaState = AlturaState.Idle,
    /** An su/phh-su path the owner forced (e.g. /data/local/tmp/phh-su), or null for auto-detect. */
    val customSuPath: String? = null,
    /** Privileged access (su OR Shizuku) is usable now: the install/reboot actions are offered. */
    val privileged: Boolean = false,
    /** A short human status for the Privileged-access UI, e.g. "su: /system/bin/su" or "Shizuku: running (root)". */
    val shizukuStatus: String = "not installed",
    /** Shizuku is running and this app's Shizuku permission is granted. */
    val shizukuGranted: Boolean = false,
    /** The owner's privileged-method preference: "auto", "su", or "shizuku". */
    val privilegeMethodPref: String = "auto",
)

class UiActions(
    val onCheck: () -> Unit = {},
    val onBeta: (Boolean) -> Unit = {},
    val onSwitchSource: () -> Unit = {},
    val onDownload: (OsBuild) -> Unit = {},
    val onPause: () -> Unit = {},
    val onDelete: (DownloadState.Ready) -> Unit = {},
    /** Install the downloaded zip via root: (offer, the downloaded build — delta or full, saved). */
    val onInstallRoot: (Offer, OsBuild, Saved) -> Unit = { _, _, _ -> },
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
    /** Local update: open a file picker to choose a .zip from storage. */
    val onPickLocalZip: () -> Unit = {},
    /** Install a staged local zip via root (reboot to recovery). */
    val onInstallLocalRoot: (Saved) -> Unit = {},
    val onClearLocal: () -> Unit = {},
    /** Reboot straight into the recovery (root). */
    val onRebootRecovery: () -> Unit = {},
    /** Choose the Altura shell shown in the Altura lane. */
    val onSetAlturaEdition: (AlturaEdition) -> Unit = {},
    /** (Re)load the Altura OTA manifest. */
    val onLoadAltura: () -> Unit = {},
    /** Download the whole Altura set (installer + rootfs + kernel) and flash it via Harmony Recovery. */
    val onInstallAltura: (AlturaBuild) -> Unit = {},
    /** Download the edition's Switch-to-Altura zip and flash it via Harmony Recovery. */
    val onSwitchToAltura: (AlturaBuild) -> Unit = {},
    /** Download the edition's Switch-to-Android (revert) zip and flash it via Harmony Recovery. */
    val onSwitchToAndroid: (AlturaBuild) -> Unit = {},
    /** Force the app to use a specific su/phh-su path; blank/trimmed-empty clears to auto-detect. */
    val onSetSuPath: (String) -> Unit = {},
    /** Ask the Shizuku app for permission (shows the Shizuku grant prompt). */
    val onRequestShizuku: () -> Unit = {},
    /** Set the privileged-method preference: "auto", "su", or "shizuku". */
    val onSetPrivilegeMethod: (String) -> Unit = {},
)

// Secondary ("drill-in") screens reached from the overflow or a Details affordance.
private const val DETAIL_NONE = ""
private const val DETAIL_INFO = "info"
private const val DETAIL_SOURCE = "source"
private const val DETAIL_ABOUT = "about"
private const val DETAIL_ALTURA = "altura"
private const val DETAIL_LOCAL = "local"

@Composable
fun UpdaterContent(state: UiState, actions: UiActions) {
    var showEnroll by rememberSaveable { mutableStateOf(false) }
    var showAdmin by rememberSaveable { mutableStateOf(false) }
    var showReboot by rememberSaveable { mutableStateOf(false) }
    var showSuPath by rememberSaveable { mutableStateOf(false) }
    var detail by rememberSaveable { mutableStateOf(DETAIL_NONE) }

    if (showEnroll) {
        BetaEnrollmentScreen(
            onBack = { showEnroll = false },
            onEnrolled = { email, id -> actions.onEnrollBeta(email, id); showEnroll = false },
        )
        return
    }
    when (detail) {
        DETAIL_INFO -> { SoftwareInfoScreen(state, actions, onBack = { detail = DETAIL_NONE }); return }
        DETAIL_SOURCE -> {
            UpdateSourceScreen(state, actions, onEnroll = { detail = DETAIL_NONE; showEnroll = true }, onBack = { detail = DETAIL_NONE })
            return
        }
        DETAIL_ABOUT -> { AboutUpdatesScreen(onBack = { detail = DETAIL_NONE }); return }
        DETAIL_ALTURA -> { AlturaDetailsScreen(onBack = { detail = DETAIL_NONE }); return }
        DETAIL_LOCAL -> { LocalUpdateScreen(state, actions, onBack = { actions.onClearLocal(); detail = DETAIL_NONE }); return }
    }

    if (showAdmin) {
        AdminUnlockDialog(
            onDismiss = { showAdmin = false },
            onUnlock = { email, key -> actions.onUnlockAdmin(email, key); showAdmin = false },
        )
    }
    if (showReboot) {
        AlertDialog(
            onDismissRequest = { showReboot = false },
            shape = RoundedCornerShape(28.dp),
            icon = { Icon(Icons.Outlined.RestartAlt, contentDescription = null) },
            title = { Text("Reboot to recovery?") },
            text = {
                Text(
                    if (state.privileged) "The phone restarts into the recovery now. Unsaved work is lost."
                    else "No root (su) was found, so the updater can't reboot for you. Turn the phone off, then hold Power + Volume Up to reach the recovery.",
                )
            },
            confirmButton = {
                if (state.privileged) HarmonyPill("Reboot", onClick = { showReboot = false; actions.onRebootRecovery() })
            },
            dismissButton = { HarmonyTextAction(if (state.privileged) "Cancel" else "OK", onClick = { showReboot = false }) },
        )
    }
    if (showSuPath) {
        SuPathDialog(current = state.customSuPath, onDismiss = { showSuPath = false }, onSave = { actions.onSetSuPath(it); showSuPath = false })
    }
    ExperienceScaffold(
        title = "Software update",
        centered = true,
        flatBackdrop = true,
        actions = {
            OverflowMenu(state, actions, onEnroll = { showEnroll = true }, onAdmin = { showAdmin = true }, onReboot = { showReboot = true }, onSetSu = { showSuPath = true }, onDetail = { detail = it })
        },
    ) { padding ->
        when {
            // Admin mode lets the owner's own phone past the device gate (warnings stay intact).
            !state.gate.supported && !state.adminUnlocked -> UnsupportedFront(state, padding)
            state.osLane == OsLane.AlturaMobile -> AlturaLane(state, actions, padding, onDetails = { detail = DETAIL_ALTURA })
            else -> EarthOsLane(state, actions, padding)
        }
    }
}

/** The single HarmonyOS pill: a centred blue capsule that sizes to its label (never full-width). */
@Composable
internal fun HarmonyPill(text: String, onClick: () -> Unit, enabled: Boolean = true, modifier: Modifier = Modifier) {
    Box(
        modifier
            .heightIn(min = 52.dp)
            .clip(ExperienceShape.pill)
            .background(HarmonyBlue.copy(alpha = if (enabled) 1f else 0.38f))
            .then(if (enabled) Modifier.clickable(onClick = onClick) else Modifier)
            .padding(horizontal = 40.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(text, style = MaterialTheme.typography.titleSmall, color = Color.White)
    }
}

/** A bare centred text action (replaces secondary OutlinedButton / "cancel" controls). */
@Composable
private fun HarmonyTextAction(text: String, onClick: () -> Unit) {
    TextButton(onClick = onClick) { Text(text, color = HarmonyBlue) }
}

@Composable
private fun UnsupportedFront(state: UiState, padding: PaddingValues) {
    Box(Modifier.fillMaxSize().padding(padding), contentAlignment = Alignment.Center) {
        EmptyState(
            icon = Icons.Outlined.PhonelinkErase,
            title = DeviceGate.UNSUPPORTED,
            body = state.gate.message.removePrefix(DeviceGate.UNSUPPORTED).trimStart('.', ' ').ifEmpty { null },
        )
    }
}

@Composable
private fun OverflowMenu(state: UiState, actions: UiActions, onEnroll: () -> Unit, onAdmin: () -> Unit, onReboot: () -> Unit, onSetSu: () -> Unit, onDetail: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    IconButton(onClick = { open = true }) { Icon(Icons.Outlined.MoreVert, contentDescription = "More") }
    DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
        if (state.osLane == OsLane.EarthOS) {
            DropdownMenuItem(text = { Text("Software info") }, onClick = { open = false; onDetail(DETAIL_INFO) })
            DropdownMenuItem(text = { Text("Update source") }, onClick = { open = false; onDetail(DETAIL_SOURCE) })
            DropdownMenuItem(
                text = { Text("Local update") },
                leadingIcon = { Icon(Icons.Outlined.FolderZip, contentDescription = null) },
                onClick = { open = false; onDetail(DETAIL_LOCAL) },
            )
            DropdownMenuItem(
                text = { Text("Reboot to recovery") },
                leadingIcon = { Icon(Icons.Outlined.RestartAlt, contentDescription = null) },
                onClick = { open = false; onReboot() },
            )
            DropdownMenuItem(text = { Text("Set su path (advanced)") }, onClick = { open = false; onSetSu() })
            DropdownMenuItem(text = { Text("About updates") }, onClick = { open = false; onDetail(DETAIL_ABOUT) })
        }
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
        shape = RoundedCornerShape(28.dp),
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
            if (emailOk && BetaEnroll.canonical(key).isNotEmpty()) {
                HarmonyPill("Unlock", onClick = { if (BetaEnroll.adminMatches(key, email)) onUnlock(email.trim(), key.trim()) else error = true })
            }
        },
        dismissButton = { HarmonyTextAction("Cancel", onClick = onDismiss) },
    )
}

/** Force a specific su/phh-su path (e.g. /data/local/tmp/phh-su); blank = auto-detect. */
@Composable
private fun SuPathDialog(current: String?, onDismiss: () -> Unit, onSave: (String) -> Unit) {
    var path by rememberSaveable { mutableStateOf(current ?: "") }
    AlertDialog(
        onDismissRequest = onDismiss,
        shape = RoundedCornerShape(28.dp),
        title = { Text("Set su path") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(
                    "Force the updater to use a specific su or phh-su binary. Leave blank to auto-detect.",
                    style = MaterialTheme.typography.bodyMedium,
                )
                OutlinedTextField(
                    value = path, onValueChange = { path = it }, singleLine = true,
                    label = { Text("su path") }, placeholder = { Text("/data/local/tmp/phh-su") },
                    modifier = Modifier.fillMaxWidth(),
                )
                Text(
                    "A normal app often cannot run an su in /data/local/tmp (SELinux); the reliable root is the " +
                        "rooted ROM, where su is in /system/bin. This override just makes the app try the path you set.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        },
        confirmButton = { HarmonyPill("Save", onClick = { onSave(path) }) },
        dismissButton = { HarmonyTextAction("Use auto-detect", onClick = { onSave("") }) },
    )
}

@Composable
private fun AdminPanel(state: UiState, actions: UiActions) {
    var showSu by rememberSaveable { mutableStateOf(false) }
    if (showSu) {
        SuPathDialog(current = state.customSuPath, onDismiss = { showSu = false }, onSave = { actions.onSetSuPath(it); showSu = false })
    }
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
                "su override" to (state.customSuPath ?: "auto-detect"),
                "Shizuku" to state.shizukuStatus,
                "Privileged method" to state.privilegeMethodPref,
                "Pending build" to (state.pendingBuild ?: "—"),
                "Installed build" to (state.system.installedBuild ?: "unknown"),
            )
            lines.forEach { (k, v) ->
                Row { Text("$k: ", fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodySmall); Text(v, style = MaterialTheme.typography.bodySmall) }
            }
            Text(
                "Shizuku must be installed and started (as root for installs; ADB/shell is enough for reboot-to-recovery). A su in /data/local/tmp can't be used by apps (SELinux) — Shizuku or a rooted ROM is the way.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                HarmonyTextAction("Set su path", onClick = { showSu = true })
                if (!state.shizukuGranted) HarmonyTextAction("Grant Shizuku", onClick = actions.onRequestShizuku)
                HarmonyTextAction("Method: ${state.privilegeMethodPref}", onClick = {
                    actions.onSetPrivilegeMethod(when (state.privilegeMethodPref) { "auto" -> "su"; "su" -> "shizuku"; else -> "auto" })
                })
            }
            HarmonyTextAction("Lock admin access", onClick = actions.onLockAdmin)
        }
    }
}

// ── The EarthOS front (hero + at most one primary pill) ─────────────────────────────

@Composable
private fun EarthOsLane(state: UiState, actions: UiActions, padding: PaddingValues) {
    val done = state.check as? CheckState.Done
    val offer = (done?.result as? CheckResult.Available)?.offer
    // The build actually downloaded/installed: the incremental delta when it applies to this phone
    // and the user hasn't fallen back, else the full zip. preferDelta resets per offered build.
    var preferDelta by rememberSaveable(offer?.build?.buildNumber ?: "") { mutableStateOf(offer?.deltaApplicable == true) }
    val deltaBuild = offer?.let { if (it.deltaApplicable) it.build.asDelta() else null }
    val target = if (preferDelta && deltaBuild != null) deltaBuild else offer?.build
    val dl = if (target != null) state.download.takeIf { com.experience.updater.UpdaterModel.isFor(it, target) } ?: DownloadState.Idle else DownloadState.Idle
    val versionLine = "EarthOS · ${state.system.base} · " + (state.system.installedBuild ?: "Android ${state.system.android}")
    val checking = state.check is CheckState.Checking

    // Hero status is a STATE carried by colour, not an instruction; verifying/checking carry no sentence.
    val ringFraction: Float?
    val ringCenter: String?
    val status: String
    val emphasis: Boolean
    when {
        dl is DownloadState.Running -> {
            val frac = if (dl.total > 0) dl.done.toFloat() / dl.total else 0f
            ringFraction = frac; ringCenter = "${(frac * 100).toInt()}%"
            status = if (dl.connections > 1) "Downloading · ${dl.connections} connections" else "Downloading…"; emphasis = false
        }
        dl is DownloadState.Verifying -> { ringFraction = null; ringCenter = "✓"; status = ""; emphasis = false }
        dl is DownloadState.Ready -> { ringFraction = null; ringCenter = null; status = "Ready to install"; emphasis = true }
        offer != null -> { ringFraction = null; ringCenter = null; status = "Update available"; emphasis = true }
        done?.result is CheckResult.UpToDate -> { ringFraction = null; ringCenter = null; status = "Your software is up to date"; emphasis = true }
        checking -> { ringFraction = null; ringCenter = null; status = "Checking for updates"; emphasis = true }
        else -> { ringFraction = null; ringCenter = null; status = ""; emphasis = false }
    }

    if (offer != null) {
        // Rich states (an offer or a download in flight): scrollable, honesty sits next to the action.
        Column(
            Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(horizontal = 24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            UpdateHero("EarthOS", "OS", versionLine, status, emphasis, ringFraction, ringCenter, checking = checking, modifier = Modifier.fillMaxWidth().height(400.dp))
            Spacer(Modifier.height(16.dp))
            if (!state.sdCard) {
                Notice(Icons.Outlined.SdCard, "No microSD card", "Insert a microSD card before downloading.")
                Spacer(Modifier.height(12.dp))
            }
            if (!state.notificationsAllowed) {
                Notice(Icons.Outlined.NotificationsOff, "Notifications are off", "Progress shows only here.", action = "Turn on" to actions.onNotificationSettings)
                Spacer(Modifier.height(12.dp))
            }
            OfferCard(offer, target ?: offer.build, isDelta = preferDelta && deltaBuild != null, dl, state, actions, onFallbackToFull = { preferDelta = false })
            Spacer(Modifier.height(32.dp))
        }
    } else {
        // Sparse front: hero owns the screen, one pill anchored near the bottom.
        Column(
            Modifier.fillMaxSize().padding(padding).padding(horizontal = 24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            UpdateHero("EarthOS", "OS", versionLine, status, emphasis, ringFraction, ringCenter, checking = checking, modifier = Modifier.fillMaxWidth().weight(1f))
            val r = done?.result
            if (r is CheckResult.NotPublished) {
                Text(
                    "No ${Selection.channelName(r.channel)} build of ${state.source.title} is published yet.",
                    style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Center, modifier = Modifier.padding(bottom = 16.dp),
                )
            } else if (r is CheckResult.Error) {
                Text(
                    "Couldn't check: ${r.message}",
                    style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error,
                    textAlign = TextAlign.Center, modifier = Modifier.padding(bottom = 16.dp),
                )
            }
            HarmonyPill(if (checking) "Checking…" else "Check for updates", onClick = actions.onCheck, enabled = !checking)
            Spacer(Modifier.height(32.dp))
        }
    }
}

// ── Altura (Linux) front ────────────────────────────────────────────────────────────

@Composable
private fun AlturaLane(state: UiState, actions: UiActions, padding: PaddingValues, onDetails: () -> Unit) {
    LaunchedEffect(Unit) { actions.onLoadAltura() }
    val edition = state.alturaEdition
    val build = (state.altura as? AlturaState.Loaded)?.builds?.get(edition)
    val status = when (val a = state.altura) {
        is AlturaState.Loaded -> if (build != null) "Latest: ${build.version}" else "No ${edition.display} build yet"
        AlturaState.NotPublished -> "No build published yet"
        is AlturaState.Error -> "Couldn't check"
        AlturaState.Loading -> "Checking…"
        AlturaState.Idle -> "A full Linux phone OS"
    }
    Column(
        Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(horizontal = 24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        UpdateHero(
            "Altura OS Mobile", "Mobile",
            "Debian 13 · Droidian · ${edition.display}",
            status,
            statusEmphasis = true,
            modifier = Modifier.fillMaxWidth().height(340.dp),
        )
        Spacer(Modifier.height(8.dp))
        EditionToggle(edition, actions.onSetAlturaEdition)
        Spacer(Modifier.height(16.dp))
        Notice(
            Icons.Outlined.WarningAmber, "Replaces Android (erases the phone)",
            "Altura OS Mobile is a full Linux OS. Installing it ERASES Android and your data. The updater downloads the signed set here, then Harmony Recovery flashes it — a guided install, not a silent over-the-air update. Internet Recovery is not used. Nothing here is boot-tested.",
            error = true,
        )
        Spacer(Modifier.height(16.dp))
        if (build != null) {
            GlassCard {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Altura OS Mobile ${build.version} · ${edition.display}", style = MaterialTheme.typography.titleMedium)
                    if (build.date.isNotBlank()) {
                        Text(build.date, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Spacer(Modifier.height(2.dp))
                    Text("What gets flashed", style = MaterialTheme.typography.labelLarge, color = HarmonyBlue)
                    // Installer + every rootfs part (part 2 is present for Plasma) + the kernel.
                    val items = buildList {
                        add("Installer" to build.installerSize)
                        build.rootfs.forEach { add(it.label to it.size) }
                        build.kernel?.let { add("Kernel ${it.release}" to it.size) }
                    }
                    items.forEach { (label, size) -> FlashItemRow(label, size) }
                }
            }
            Spacer(Modifier.height(12.dp))
            AlturaActions(build, state, actions)
            Spacer(Modifier.height(12.dp))
        } else if (state.altura is AlturaState.Error) {
            Notice(Icons.Outlined.Info, "Couldn't check for Altura builds", (state.altura as AlturaState.Error).message)
            Spacer(Modifier.height(12.dp))
        } else if (state.altura is AlturaState.NotPublished || state.altura is AlturaState.Loaded) {
            Text(
                "No ${edition.display} build is published yet.",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center,
            )
            Spacer(Modifier.height(12.dp))
        }
        HarmonyPill("How to install", onClick = onDetails)
        Spacer(Modifier.height(32.dp))
    }
}

@Composable
private fun EditionToggle(current: AlturaEdition, onSet: (AlturaEdition) -> Unit) {
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        AlturaEdition.entries.forEach { ed ->
            val selected = ed == current
            Box(
                Modifier.clip(ExperienceShape.pill)
                    .background(if (selected) HarmonyBlue else MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.4f))
                    .clickable { onSet(ed) }
                    .padding(horizontal = 20.dp, vertical = 8.dp),
            ) {
                Text(
                    ed.display,
                    color = if (selected) Color.White else MaterialTheme.colorScheme.onSurface,
                    style = MaterialTheme.typography.labelLarge,
                )
            }
        }
    }
}

/** One "what gets flashed" line: a label on the left, its human size on the right. */
@Composable
private fun FlashItemRow(label: String, size: Long) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
        Text(label, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
        Text(
            if (size > 0) DownloadService.formatSize(size) else "—",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

/**
 * The Altura install actions: "Install all" (the whole set), and the explicit "Switch to Altura" /
 * "Switch to Android" (revert) zips — all gated on privileged access exactly like EarthOS installs,
 * each downloading the signed set to the card, then triggering a guided flash by the normal
 * Harmony Recovery (this app downloads and triggers only; it flashes nothing itself).
 */
@Composable
private fun AlturaActions(build: AlturaBuild, state: UiState, actions: UiActions) {
    when (val inst = state.install) {
        is InstallState.Working -> Text(inst.step, style = MaterialTheme.typography.bodyMedium)
        is InstallState.Failed -> {
            Notice(Icons.Outlined.WarningAmber, "Install didn't start", inst.message, error = true)
            HarmonyTextAction("OK", onClick = actions.onDismissInstall)
        }
        is InstallState.Queued -> {
            Notice(Icons.Outlined.WarningAmber, "Queued in the recovery", inst.message, error = true)
            HarmonyTextAction("OK", onClick = actions.onDismissInstall)
        }
        is InstallState.Info -> {
            Notice(Icons.Outlined.Info, "Done", inst.message)
            HarmonyTextAction("OK", onClick = actions.onDismissInstall)
        }
        InstallState.Idle -> if (state.privileged) {
            Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
                HarmonyPill("Download and install", onClick = { actions.onInstallAltura(build) })
                Text(
                    "Downloads the whole signed set to the microSD card (installer, all rootfs parts and the kernel), then reboots into Harmony Recovery to flash the zips — not Internet Recovery. The kernel image is written by the installer zip. This app flashes nothing itself; nothing here is boot-tested.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center,
                )
                if (build.toAlturaUrl != null || build.toAndroidUrl != null) {
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        if (build.toAlturaUrl != null) HarmonyTextAction("Switch to Altura", onClick = { actions.onSwitchToAltura(build) })
                        if (build.toAndroidUrl != null) HarmonyTextAction("Switch to Android", onClick = { actions.onSwitchToAndroid(build) })
                    }
                } else {
                    Text(
                        "This build publishes no separate Switch zips; use Install all.",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center,
                    )
                }
            }
        } else {
            Text(
                "No privileged access (su or Shizuku) detected — flash Harmony Recovery and follow How to install below.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center,
            )
        }
    }
}

// ── Local update (pick a .zip from the card and install it) ──────────────────────────

@Composable
private fun LocalUpdateScreen(state: UiState, actions: UiActions, onBack: () -> Unit) {
    ExperienceScaffold(title = "Local update", centered = true, flatBackdrop = true, onBack = onBack) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(8.dp))
            Text(
                "Install an update package (.zip) you already have — pick it from the microSD card. It is copied to the card where the recovery can read it, then installed.",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(12.dp))
            Notice(
                Icons.Outlined.WarningAmber, "Only zips you trust",
                "A locally picked zip is NOT checked against a channel manifest. It must still be a Harmony-signed / recovery-acceptable package, or the recovery rejects it. Nothing here is boot-tested.",
            )
            Spacer(Modifier.height(16.dp))
            when (val ls = state.localStage) {
                LocalStage.Idle -> HarmonyPill("Choose a .zip", onClick = actions.onPickLocalZip, enabled = state.sdCard)
                LocalStage.Staging -> Text("Copying to the microSD card…", style = MaterialTheme.typography.bodyMedium)
                is LocalStage.Failed -> {
                    Notice(Icons.Outlined.WarningAmber, "Couldn't stage the zip", ls.message, error = true)
                    Spacer(Modifier.height(12.dp))
                    HarmonyPill("Choose a .zip", onClick = actions.onPickLocalZip, enabled = state.sdCard)
                }
                is LocalStage.Staged -> LocalStagedSection(ls.saved, state, actions)
            }
            if (!state.sdCard) {
                Spacer(Modifier.height(12.dp))
                Notice(Icons.Outlined.SdCard, "No microSD card", "Insert a microSD card first; the recovery can't read the phone's encrypted internal storage.")
            }
            Spacer(Modifier.height(32.dp))
        }
    }
}

@Composable
private fun LocalStagedSection(saved: Saved, state: UiState, actions: UiActions) {
    Text("Staged: ${saved.displayName}", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
    Text("On the card in ${saved.folder}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    Spacer(Modifier.height(12.dp))
    SectionHeader("Install from the recovery")
    GlassCard {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf(
                "Turn the phone off, then hold Power + Volume Up until the recovery opens.",
                "Choose Apply update from SD card, open ${saved.folder}, pick ${saved.displayName} and confirm.",
                "Choose Reboot system now when it finishes.",
            ).forEachIndexed { i, step ->
                Row { Text("${i + 1}.", modifier = Modifier.width(24.dp), fontWeight = FontWeight.SemiBold); Text(step, style = MaterialTheme.typography.bodyMedium) }
            }
        }
    }
    Spacer(Modifier.height(16.dp))
    when (val inst = state.install) {
        is InstallState.Working -> Text(inst.step, style = MaterialTheme.typography.bodyMedium)
        is InstallState.Failed -> { Notice(Icons.Outlined.WarningAmber, "Install didn't start", inst.message, error = true); HarmonyTextAction("OK", onClick = actions.onDismissInstall) }
        is InstallState.Queued -> { Notice(Icons.Outlined.WarningAmber, "Queued in the recovery", inst.message, error = true); HarmonyTextAction("OK", onClick = actions.onDismissInstall) }
        is InstallState.Info -> { Notice(Icons.Outlined.Info, "Done", inst.message); HarmonyTextAction("OK", onClick = actions.onDismissInstall) }
        InstallState.Idle -> if (state.privileged) {
            HarmonyPill("Install (reboot to recovery)", onClick = { actions.onInstallLocalRoot(saved) })
        } else {
            Text("No root detected — install from the recovery with the steps above.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
    Spacer(Modifier.height(8.dp))
    HarmonyTextAction("Pick a different zip", onClick = actions.onClearLocal)
}

@Composable
private fun AlturaDetailsScreen(onBack: () -> Unit) {
    ExperienceScaffold(title = "Altura OS Mobile", centered = true, flatBackdrop = true, onBack = onBack) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(8.dp))
            Notice(
                Icons.Outlined.Info, "Not over the air",
                "Altura replaces Android with Linux. The updater downloads the signed set here, then the normal Harmony Recovery flashes it — Internet Recovery is not used.",
            )
            Spacer(Modifier.height(16.dp))
            SectionHeader("Install steps")
            GlassCard {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(
                        "Insert a microSD card (the set is downloaded there, where the recovery can read it).",
                        "Pick Phosh or Plasma Mobile, then Download and install.",
                        "The updater downloads and verifies the signed set (installer, rootfs parts, kernel, Switch-to-Altura), then reboots into Harmony Recovery — the normal recovery, not Internet Recovery.",
                        "Harmony Recovery flashes the zips in order (the installer zip writes the kernel), replacing Android.",
                        "No root? Flash Harmony Recovery and install the downloaded zips by hand from the card.",
                        "Nothing here is boot-tested; keep a stable EarthOS build to return to.",
                    ).forEachIndexed { i, step ->
                        Row { Text("${i + 1}.", modifier = Modifier.width(24.dp), fontWeight = FontWeight.SemiBold); Text(step, style = MaterialTheme.typography.bodyMedium) }
                    }
                }
            }
            Spacer(Modifier.height(32.dp))
        }
    }
}

// ── Secondary screens: software info, update source, about ───────────────────────────

@Composable
internal fun SoftwareInfoScreen(state: UiState, actions: UiActions, onBack: () -> Unit) {
    ExperienceScaffold(title = "Software info", centered = true, flatBackdrop = true, onBack = onBack) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(8.dp))
            SystemSection(state.system)
            if (state.adminUnlocked) {
                Spacer(Modifier.height(20.dp))
                AdminPanel(state, actions)
            }
            Spacer(Modifier.height(32.dp))
        }
    }
}

@Composable
private fun UpdateSourceScreen(state: UiState, actions: UiActions, onEnroll: () -> Unit, onBack: () -> Unit) {
    ExperienceScaffold(title = "Update source", centered = true, flatBackdrop = true, onBack = onBack) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(8.dp))
            SourceSection(state, actions)
            Spacer(Modifier.height(20.dp))
            BetaBanner(enrolled = state.betaEnrolled, onClick = { if (state.betaEnrolled) actions.onLeaveBeta() else onEnroll() })
            Spacer(Modifier.height(32.dp))
        }
    }
}

@Composable
private fun AboutUpdatesScreen(onBack: () -> Unit) {
    ExperienceScaffold(title = "About updates", centered = true, flatBackdrop = true, onBack = onBack) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
            Spacer(Modifier.height(8.dp))
            Text(
                "Builds come from github.com/tahmidgaming700/Experience-Ui-Apps and are checked against the manifest's SHA-256 before use. " +
                    "Pixel Experience reports a Pixel identity to some Google apps (PixelPropsUtils, upstream); this updater adds nothing of the kind.",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Text(
                "The updater can't always tell which build is installed, so when in doubt it offers the newest one.",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Text(
                "Downloads are saved to a microSD card because the recovery can't read the phone's encrypted storage.",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Text(
                "Nothing here is boot-tested: no build has been confirmed to start on a real phone.",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(32.dp))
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
        Triple("Installed build", s.installedBuild ?: "Unknown", Icons.Outlined.Info),
    )
    // Plain HarmonyOS text rows: no vivid per-row IconBadge discs.
    rows.forEachIndexed { i, (t, v, _) -> GroupedRow(title = t, summary = v, icon = null, index = i, count = rows.size) }
}

@Composable
private fun SourceSection(state: UiState, actions: UiActions) {
    SectionHeader("Update source")
    val other = if (state.source == Source.PixelExperience) Source.ExperienceUi else Source.PixelExperience
    GroupedRow(
        title = state.source.title,
        summary = "Channel: ${if (state.beta) "beta" else "stable"}",
        icon = null,
        index = 0, count = 3,
    )
    SwitchRow(
        title = "Beta channel",
        summary = if (state.beta) "Beta builds of ${state.source.title}" else "Off: stable builds only",
        checked = state.beta, onCheckedChange = actions.onBeta, icon = null, index = 1, count = 3,
    )
    GroupedRow(
        title = "Switch to ${other.title}",
        summary = if (other == Source.ExperienceUi) "EarthOS 2.0 · Android 12L" else "Pixel Experience builds for this phone",
        icon = null,
        index = 2, count = 3,
        onClick = actions.onSwitchSource,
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

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ColumnScope.OfferCard(
    offer: Offer,
    /** The build whose zip is downloaded/installed: the incremental delta when [isDelta], else the full build. */
    target: OsBuild,
    isDelta: Boolean,
    dl: DownloadState,
    state: UiState,
    actions: UiActions,
    /** Switch from the delta to the full zip (after a delta failure, or the user's choice). */
    onFallbackToFull: () -> Unit,
) {
    // Labels, changelog, erase warnings and install steps come from the full build; only the
    // download (url/size/sha256) is the delta's when [isDelta].
    val b = offer.build
    var showChangelog by remember { mutableStateOf(false) }
    GlassCard {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(kindText(offer), style = MaterialTheme.typography.labelLarge, color = HarmonyBlue)
            Text(b.label, style = MaterialTheme.typography.titleLarge)
            Text(
                "${Selection.androidName(b)} · ${b.buildNumber}" + (if (target.size > 0) " · ${DownloadService.formatSize(target.size)}" else ""),
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (isDelta) {
                // A small delta, with the full zip named as the fallback.
                Text(
                    "Delta update" + (if (target.size > 0) " · ${DownloadService.formatSize(target.size)}" else "") +
                        " — only the change from your installed build." +
                        (if (b.size > 0) " Full update ${DownloadService.formatSize(b.size)} is used if the delta can't be applied." else ""),
                    style = MaterialTheme.typography.bodySmall, color = HarmonyBlue,
                )
            }
            // Per-build honesty, kept next to the install action.
            if (!b.bootTested) Text("Not boot-tested: nobody has confirmed this build starts on a phone.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            if (offer.installedUnknown) Text("The updater can't tell which build is installed, so it offers the newest one.", style = MaterialTheme.typography.bodySmall)
            if (b.changelog.isNotBlank()) HarmonyTextAction("Changelog", onClick = { showChangelog = true })
        }
    }
    if (offer.eraseData) {
        Spacer(Modifier.height(12.dp))
        Notice(Icons.Outlined.WarningAmber, "This erases the phone", offer.eraseReason ?: "", error = true)
    }
    Spacer(Modifier.height(16.dp))

    // A download (or its check) of another build is running: one at a time.
    val busyOther = state.download.takeIf { !com.experience.updater.UpdaterModel.isFor(it, target) }?.let {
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
            Spacer(Modifier.height(12.dp))
            HarmonyPill("Pause the other download", onClick = actions.onPause)
        }
        if (showChangelog) ChangelogSheet(b.changelog) { showChangelog = false }
        return
    }

    when (dl) {
        DownloadState.Idle -> HarmonyPill(if (isDelta) "Download delta" else "Download", onClick = { actions.onDownload(target) }, enabled = state.sdCard)
        is DownloadState.Running -> {
            // The hero ring shows progress; here just the size and one cancel.
            Text("Size: ${DownloadService.formatSize(dl.total)}", style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(bottom = 10.dp))
            HarmonyPill("Cancel", onClick = actions.onPause)
        }
        is DownloadState.Verifying -> Text("Verifying…", style = MaterialTheme.typography.bodyMedium)
        is DownloadState.Failed -> {
            Notice(Icons.Outlined.WarningAmber, if (dl.noSdCard) "microSD card required" else "Download stopped", dl.message, error = true)
            Spacer(Modifier.height(12.dp))
            if (isDelta) {
                // Fall back to the full zip when the delta can't be downloaded/verified.
                Text("Couldn't get the delta. The full update installs the same build.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.height(8.dp))
                HarmonyPill("Download full update", onClick = { actions.onDismissDownload(); onFallbackToFull(); actions.onDownload(b) }, enabled = state.sdCard)
                HarmonyTextAction("Retry delta", onClick = { actions.onDismissDownload(); actions.onDownload(target) })
            } else {
                HarmonyPill("Resume", onClick = { actions.onDismissDownload(); actions.onDownload(target) }, enabled = state.sdCard)
            }
        }
        is DownloadState.Ready -> ReadySection(offer, dl, state, actions)
    }
    if (showChangelog) ChangelogSheet(b.changelog) { showChangelog = false }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ChangelogSheet(changelog: String, onDismiss: () -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 24.dp)) {
            Text("Changelog", style = MaterialTheme.typography.titleMedium)
            Spacer(Modifier.height(10.dp))
            Text(changelog, style = MaterialTheme.typography.bodyMedium)
            Spacer(Modifier.height(32.dp))
        }
    }
}

@Composable
private fun ColumnScope.ReadySection(offer: Offer, ready: DownloadState.Ready, state: UiState, actions: UiActions) {
    var confirm by remember { mutableStateOf(false) }
    Text("Downloaded and verified.", style = MaterialTheme.typography.bodyMedium)
    Spacer(Modifier.height(12.dp))
    SectionHeader("Install from the recovery")
    GlassCard {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            InstallSteps.manual(ready.saved.displayName, ready.saved.folder, offer).forEachIndexed { i, step ->
                Row { Text("${i + 1}.", modifier = Modifier.width(24.dp), fontWeight = FontWeight.SemiBold); Text(step, style = MaterialTheme.typography.bodyMedium) }
            }
        }
    }
    Spacer(Modifier.height(16.dp))
    when (val inst = state.install) {
        is InstallState.Working -> Text(inst.step, style = MaterialTheme.typography.bodyMedium)
        is InstallState.Failed -> {
            Notice(Icons.Outlined.WarningAmber, "Automatic install didn't start", inst.message, error = true)
            HarmonyTextAction("OK", onClick = actions.onDismissInstall)
        }
        is InstallState.Queued -> {
            Notice(Icons.Outlined.WarningAmber, "Install queued in the recovery", inst.message, error = true)
            Spacer(Modifier.height(12.dp))
            HarmonyPill("Cancel the queued install", onClick = actions.onCancelQueued)
            HarmonyTextAction("Keep it queued", onClick = actions.onDismissInstall)
        }
        is InstallState.Info -> {
            Notice(Icons.Outlined.Info, "Done", inst.message)
            HarmonyTextAction("OK", onClick = actions.onDismissInstall)
        }
        InstallState.Idle -> if (state.privileged) {
            HarmonyPill("Install", onClick = { confirm = true })
        } else {
            Text("No root detected — install from recovery.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
    // Manual install: the build is recorded as being installed only when the user says so.
    if (state.install !is InstallState.Working && state.install !is InstallState.Queued) {
        Spacer(Modifier.height(8.dp))
        if (state.pendingBuild == offer.build.buildNumber) {
            Text("Installing ${offer.build.buildNumber} — restart to finish.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        } else {
            HarmonyTextAction("Mark as installing", onClick = { actions.onMarkInstalling(offer.build) })
        }
    }
    HarmonyTextAction("Delete the download", onClick = { actions.onDelete(ready) })
    if (confirm) {
        AlertDialog(
            onDismissRequest = { confirm = false },
            shape = RoundedCornerShape(28.dp),
            title = { Text("Install automatically?") },
            text = { Text(InstallSteps.automaticNote(offer) + (offer.eraseReason?.let { "\n\n$it" } ?: "")) },
            confirmButton = { HarmonyPill("Restart and install", onClick = { confirm = false; actions.onInstallRoot(offer, ready.build, ready.saved) }) },
            dismissButton = { HarmonyTextAction("Cancel", onClick = { confirm = false }) },
        )
    }
}
