package com.experience.settings.ui.pages

import android.content.ClipData
import android.content.ClipboardManager
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.OpenInNew
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.outlined.DeleteSweep
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.VerifiedUser
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.experience.design.components.EmptyState
import com.experience.design.components.GroupedRow
import com.experience.design.system.SystemInfo
import com.experience.settings.system.PlayProtect
import com.experience.settings.system.PlayProtect.AppState
import com.experience.settings.system.PlayProtect.ClearMethod
import com.experience.settings.system.PlayProtect.ClearResult
import com.experience.settings.system.PlayProtect.GsfId
import com.experience.settings.ui.Group
import com.experience.settings.ui.InfoRow
import com.experience.settings.ui.LocalMessenger
import com.experience.settings.ui.PageScaffold
import com.experience.settings.ui.rememberSystemValue
import com.experience.settings.ui.startSafely
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** What the Play Protect page shows; [gsfId] is null while it is being read. */
data class PlayProtectUi(
    val apps: PlayProtect.GoogleApps,
    val gsfId: GsfId?,
    val clear: ClearMethod,
    /** ro.experience.base: "pe12" on 2.0 selects the Pixel Experience identity disclosure ([PlayProtect.identityNote]). */
    val base: String = "",
)

/** The page's side effects, so the content can be rendered and tested without a device. */
class PlayProtectActions(
    val copy: (String) -> Unit,
    /** Opens Google's registration form; false when no browser can open it. */
    val register: () -> Boolean,
    /** Clears Play Store's data (off the main thread) or opens its App info. */
    val clear: suspend () -> ClearResult,
    val retry: () -> Unit,
)

@Composable
fun PlayProtectPage(onBack: (() -> Unit)?) {
    val context = LocalContext.current
    val apps = rememberSystemValue { PlayProtect.googleApps(context) }
    val holdsClear = remember { PlayProtect.holdsClearPermission(context) }
    var attempt by remember { mutableIntStateOf(0) }
    var gsfId by remember { mutableStateOf<GsfId?>(null) }
    val hasGms = apps.value.hasGms
    LaunchedEffect(attempt, hasGms) {
        if (!hasGms) return@LaunchedEffect
        gsfId = null
        // A binder call into GSF (which may have to start): off the main thread.
        gsfId = withContext(Dispatchers.IO) { PlayProtect.readAndroidId(context.contentResolver) }
    }
    val actions = remember(context) {
        PlayProtectActions(
            copy = { id ->
                context.getSystemService(ClipboardManager::class.java)?.setPrimaryClip(ClipData.newPlainText("GSF Android ID", id))
            },
            register = { context.startSafely(PlayProtect.registerIntent()) },
            clear = {
                // PackageManager and ActivityManager binder calls: off the main thread.
                // Opening App info stays on it.
                val method = withContext(Dispatchers.IO) {
                    PlayProtect.clearMethod(PlayProtect.googleApps(context).playStore, holdsClear)
                }
                PlayProtect.clearWithFallback(
                    method,
                    clear = { withContext(Dispatchers.IO) { PlayProtect.clearPlayStoreData(context) } },
                    openAppInfo = { context.startSafely(PlayProtect.appInfoIntent()) },
                )
            },
            retry = { attempt++ },
        )
    }
    val base = remember { SystemInfo.prop("ro.experience.base") }
    PlayProtectContent(PlayProtectUi(apps.value, gsfId, PlayProtect.clearMethod(apps.value.playStore, holdsClear), base), actions, onBack)
}

/** Shown under the steps: what to do if it still warns, and what makes the registration stop matching. */
internal const val REGISTER_AGAIN =
    "If Play Store still warns later, clear its data and restart again. The registration belongs to this ID: " +
        "clearing Google Services Framework's data, a factory reset or reinstalling the ROM with a wipe gives the device " +
        "a new ID, and you'll need to register again."

private fun AppState.label() = when (this) {
    AppState.INSTALLED -> "Installed"
    AppState.DISABLED -> "Installed, but disabled"
    AppState.MISSING -> "Not installed"
}

@Composable
fun PlayProtectContent(ui: PlayProtectUi, actions: PlayProtectActions, onBack: (() -> Unit)?) {
    // "Play Protect certification" doesn't fit the large title on a phone.
    PageScaffold("Play Protect", onBack) {
        if (!ui.apps.hasGms) {
            EmptyState(
                Icons.Outlined.VerifiedUser,
                "No Google apps on this build",
                "Play Protect certification only applies to builds with Google Play services and Google Services Framework. " +
                    "This build has no Google apps, so there is nothing to register.",
            )
            Apps(ui.apps)
            return@PageScaffold
        }
        Note(
            "Google apps warn that “this device isn't Play Protect certified” on custom ROMs. " +
                "Google lets you register a custom ROM device for personal use by giving Google this device's " +
                "Google Services Framework (GSF) Android ID. Google decides whether to accept the registration; " +
                "once it has, the warnings usually stop.",
        )
        IdGroup(ui.gsfId, actions)
        ActionsGroup(ui, actions)
        Group("How it works") {
            val steps = listOf(
                "Copy the ID" to "Tap Copy GSF Android ID above (the decimal number).",
                "Register it with Google" to "Tap Register this device with Google, sign in with the Google Account you use on this device, paste the ID and submit.",
                "Clear Google Play Store data" to "Only Play Store's. Don't clear Google Services Framework's data: that gives the device a new ID and the registration no longer matches.",
                "Restart the device" to "Hold the power button, then tap Restart.",
                // Row summaries show 3 lines at most: keep this short; the follow-up advice is in the note below.
                "Wait" to "Google decides whether to accept it. It usually takes from a few minutes to several hours, sometimes longer.",
            )
            steps.forEachIndexed { n, (title, body) -> row { i, c -> GroupedRow("${n + 1}. $title", i, c, summary = body) } }
        }
        Note(REGISTER_AGAIN)
        Apps(ui.apps)
        Note(PlayProtect.identityNote(ui.base))
    }
}

@Composable
private fun ColumnScope.Note(text: String) {
    Text(
        text,
        style = MaterialTheme.typography.bodyMedium,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(horizontal = 8.dp, vertical = 8.dp),
    )
}

@Composable
private fun Apps(apps: PlayProtect.GoogleApps) {
    Group("Google apps on this device") {
        row { i, n -> InfoRow("Google Play services", apps.playServices.label(), i, n) }
        row { i, n -> InfoRow("Google Services Framework", apps.gsf.label(), i, n) }
        row { i, n -> InfoRow("Google Play Store", apps.playStore.label(), i, n) }
    }
}

@Composable
private fun IdGroup(id: GsfId?, actions: PlayProtectActions) {
    val msg = LocalMessenger.current
    Group("Device ID") {
        when (id) {
            null -> row { i, n ->
                GroupedRow(
                    "GSF Android ID", i, n, summary = "Reading…",
                    trailing = { CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp) },
                )
            }
            is GsfId.Available -> {
                row { i, n -> InfoRow("GSF Android ID (decimal)", id.decimal, i, n) }
                row { i, n -> InfoRow("Same ID in hex", id.hex, i, n) }
                row { i, n ->
                    GroupedRow(
                        "Copy GSF Android ID", i, n, summary = "The decimal number, as Google's form asks for it",
                        icon = Icons.Outlined.ContentCopy,
                        onClick = { actions.copy(id.decimal); msg("GSF Android ID copied") },
                    )
                }
            }
            is GsfId.Unavailable -> {
                row { i, n -> GroupedRow("GSF Android ID", i, n, summary = PlayProtect.unavailableText(id.reason)) }
                row { i, n -> GroupedRow("Retry", i, n, icon = Icons.Outlined.Refresh, onClick = actions.retry) }
            }
        }
    }
}

@Composable
private fun ActionsGroup(ui: PlayProtectUi, actions: PlayProtectActions) {
    val msg = LocalMessenger.current
    val scope = rememberCoroutineScope()
    var confirm by remember { mutableStateOf(false) }
    Group("Fix it") {
        row { i, n ->
            GroupedRow(
                "Register this device with Google", i, n,
                summary = "Opens google.com/android/uncertified in your browser",
                icon = Icons.Outlined.VerifiedUser,
                onClick = {
                    if (!actions.register()) msg("No browser installed. Open google.com/android/uncertified on another device and enter the ID there.")
                },
                trailing = { Icon(Icons.AutoMirrored.Outlined.OpenInNew, contentDescription = "Opens in your browser", tint = MaterialTheme.colorScheme.onSurfaceVariant) },
            )
        }
        row { i, n ->
            GroupedRow(
                "Clear Google Play Store data", i, n,
                summary = when (ui.clear) {
                    ClearMethod.DIRECT -> "After registering. Google Services Framework isn't touched"
                    ClearMethod.APP_INFO -> "After registering. Opens Play Store's App info: Storage > Clear storage"
                    ClearMethod.UNAVAILABLE -> "Google Play Store isn't installed"
                },
                icon = Icons.Outlined.DeleteSweep,
                onClick = if (ui.clear == ClearMethod.UNAVAILABLE) null else ({ confirm = true }),
            )
        }
    }
    if (confirm) {
        AlertDialog(
            onDismissRequest = { confirm = false },
            title = { Text("Clear Google Play Store data?") },
            text = {
                Column {
                    Text(
                        "This clears Google Play Store's settings, cache and search history so it checks this device's " +
                            "certification again. Your installed apps, your Google Account and Google Services Framework " +
                            "are not touched (clearing Google Services Framework would change the device ID and undo the registration).",
                    )
                    if (ui.clear == ClearMethod.APP_INFO) Text(
                        "Play Store's App info opens: tap Storage, then Clear storage.",
                        modifier = Modifier.padding(top = 8.dp),
                    )
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    confirm = false
                    scope.launch {
                        when (actions.clear()) {
                            ClearResult.CLEARED -> msg("Play Store data cleared. Now restart the device: hold the power button, then tap Restart.")
                            ClearResult.OPENED_APP_INFO -> msg("Tap Storage, then Clear storage. Then restart the device.")
                            ClearResult.FAILED -> msg("Couldn't open Play Store's App info. Clear its storage in Settings > Apps.")
                        }
                    }
                }) { Text(if (ui.clear == ClearMethod.DIRECT) "Clear data" else "Open App info") }
            },
            dismissButton = { TextButton(onClick = { confirm = false }) { Text("Cancel") } },
        )
    }
}
