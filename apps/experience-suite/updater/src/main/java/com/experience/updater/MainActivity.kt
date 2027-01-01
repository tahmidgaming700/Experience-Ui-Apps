package com.experience.updater

import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.provider.Settings
import android.util.Log
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.experience.design.ExperienceActivity
import com.experience.updater.desktop.DesktopCheckJob
import com.experience.updater.desktop.DesktopCheckState
import com.experience.updater.desktop.DesktopDownloads
import com.experience.updater.desktop.DesktopModel
import com.experience.updater.desktop.DesktopSystem
import com.experience.updater.download.DownloadController
import com.experience.updater.download.Storage
import com.experience.updater.logic.OsLane
import com.experience.updater.logic.Source
import com.experience.updater.system.DeviceInfo
import com.experience.updater.ui.DesktopUiActions
import com.experience.updater.ui.DesktopUiState
import com.experience.updater.ui.DesktopUpdaterContent
import com.experience.updater.ui.SystemSummary
import com.experience.updater.ui.UiActions
import com.experience.updater.ui.UiState
import com.experience.updater.ui.UpdaterContent

class MainActivity : ExperienceActivity() {
    @Composable
    override fun Content() {
        // EarthOS S Desktop: its own screens; the phone gate, manifests and recovery steps are never used there.
        val desktop = remember { DeviceInfo.desktop }
        if (desktop != null) DesktopContent(desktop) else PhoneContent()
    }

    @Composable
    private fun DesktopContent(system: DesktopSystem) {
        val context = LocalContext.current
        val prefs = remember { Prefs(context) }
        var autoCheck by remember { mutableStateOf(prefs.desktopAutoCheck) }
        var resumed by remember { mutableIntStateOf(0) }
        LifecycleResumeEffect(Unit) { resumed++; onPauseOrDispose { } }
        val check by DesktopModel.check.collectAsState()
        val download by DesktopDownloads.state.collectAsState()
        val apps = remember(resumed) { DesktopModel.installedApps(context) }
        val notifications = remember(resumed) { DesktopModel.notificationsAllowed(context) }
        LaunchedEffect(Unit) {
            Log.i("ExperienceUpdater", "EarthOS S Desktop ${system.versionText} (${system.base})")
            if (DesktopModel.check.value is DesktopCheckState.Idle) DesktopModel.check(context, system)
        }
        DesktopUpdaterContent(
            DesktopUiState(system, DeviceInfo.androidVersion, DeviceInfo.sdk, check, download, apps, autoCheck, notifications),
            DesktopUiActions(
                onCheck = { DesktopModel.check(context, system) },
                onDownload = { DesktopDownloads.start(context, it) },
                onPause = { DesktopDownloads.pause(context) },
                onCancel = { DesktopDownloads.cancel(context) },
                onDelete = { DesktopDownloads.delete(context, it) },
                onDismiss = { DesktopDownloads.dismiss() },
                onAutoCheck = { autoCheck = it; prefs.desktopAutoCheck = it; DesktopCheckJob.sync(context) },
                onNotificationSettings = { openNotificationSettings() },
            ),
        )
    }

    private fun openNotificationSettings() {
        runCatching {
            startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName))
        }
    }

    @Composable
    private fun PhoneContent() {
        val context = LocalContext.current
        val prefs = remember { Prefs(context) }
        val gate = remember { DeviceInfo.gate().also { Log.i("ExperienceUpdater", "device gate: ${it.supported} ${it.message}; ${it.evidence}") } }
        var source by remember { mutableStateOf(prefs.source) }
        var beta by remember { mutableStateOf(prefs.beta) }
        var osLane by remember { mutableStateOf(prefs.osLane) }
        var betaEnrolled by remember { mutableStateOf(prefs.betaEnrolled) }
        var adminUnlocked by remember { mutableStateOf(prefs.adminUnlocked) }
        var alturaEdition by remember { mutableStateOf(prefs.alturaEdition) }
        var customSuPath by remember { mutableStateOf(prefs.customSuPath) }
        var privMethod by remember { mutableStateOf(prefs.privilegeMethod) }
        var shizukuTick by remember { mutableIntStateOf(0) }
        var resumed by remember { mutableIntStateOf(0) }
        var marked by remember { mutableIntStateOf(0) }
        LifecycleResumeEffect(Unit) { resumed++; onPauseOrDispose { } }
        // Shizuku: re-evaluate the privileged state when its binder arrives/dies or a permission
        // result comes back, so the Privileged-access UI updates without a manual refresh.
        androidx.compose.runtime.DisposableEffect(Unit) {
            val perm = rikka.shizuku.Shizuku.OnRequestPermissionResultListener { _, _ -> shizukuTick++ }
            val recv = rikka.shizuku.Shizuku.OnBinderReceivedListener { shizukuTick++ }
            val dead = rikka.shizuku.Shizuku.OnBinderDeadListener { shizukuTick++ }
            runCatching {
                rikka.shizuku.Shizuku.addRequestPermissionResultListener(perm)
                rikka.shizuku.Shizuku.addBinderReceivedListenerSticky(recv)
                rikka.shizuku.Shizuku.addBinderDeadListener(dead)
            }
            onDispose {
                runCatching {
                    rikka.shizuku.Shizuku.removeRequestPermissionResultListener(perm)
                    rikka.shizuku.Shizuku.removeBinderReceivedListener(recv)
                    rikka.shizuku.Shizuku.removeBinderDeadListener(dead)
                }
            }
        }
        val check by UpdaterModel.check.collectAsState()
        val download by DownloadController.state.collectAsState()
        val install by UpdaterModel.install.collectAsState()
        val localStage by UpdaterModel.localStage.collectAsState()
        val altura by UpdaterModel.altura.collectAsState()
        val pickZip = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
            if (uri != null) UpdaterModel.stageLocalZip(context, uri)
        }
        // Re-read on every resume: a card may have been inserted, a permission changed.
        val env = remember(resumed, check, marked, install, customSuPath, privMethod, shizukuTick) {
            val installed = UpdaterModel.installed(context)
            Env(
                system = SystemSummary(DeviceInfo.androidVersion, DeviceInfo.sdk, DeviceInfo.buildName, DeviceInfo.base, installed.buildNumber),
                suPath = UpdaterModel.suPath(context),
                sdCard = Storage.hasSdCard(context),
                notifications = Build.VERSION.SDK_INT < 33 ||
                    context.checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED,
                pendingBuild = UpdaterModel.pendingBuild(context),
                privileged = UpdaterModel.privileged(context) != com.experience.updater.system.PrivilegedShell.Method.NONE,
                shizukuStatus = com.experience.updater.system.PrivilegedShell.status(context),
                shizukuGranted = com.experience.updater.system.PrivilegedShell.shizukuReady(),
            )
        }
        val state = UiState(
            // Admin mode forces the beta channel on.
            gate, env.system, source, beta || adminUnlocked, check, download, install, env.suPath, env.sdCard, env.notifications, env.pendingBuild,
            osLane = osLane, betaEnrolled = betaEnrolled, betaEmail = prefs.betaEmail, betaId = prefs.betaId,
            adminUnlocked = adminUnlocked, adminEmail = prefs.adminEmail,
            localStage = localStage, alturaEdition = alturaEdition, altura = altura,
            customSuPath = customSuPath,
            privileged = env.privileged, shizukuStatus = env.shizukuStatus,
            shizukuGranted = env.shizukuGranted, privilegeMethodPref = privMethod,
        )
        UpdaterContent(
            state,
            UiActions(
                // Admin mode lets the owner's own phone check past an unsupported device gate.
                onCheck = { if (gate.supported || adminUnlocked) UpdaterModel.check(context) },
                onBeta = { beta = it; prefs.beta = it; UpdaterModel.resetCheck() },
                onSwitchLane = { osLane = it; prefs.osLane = it },
                onEnrollBeta = { emailAddr, id ->
                    prefs.betaEmail = emailAddr; prefs.betaId = id; prefs.betaEnrolled = true; prefs.beta = true
                    betaEnrolled = true; beta = true
                    UpdaterModel.resetCheck()
                },
                onLeaveBeta = {
                    prefs.betaEnrolled = false; prefs.beta = false
                    betaEnrolled = false; beta = false
                    UpdaterModel.resetCheck()
                },
                onUnlockAdmin = { emailAddr, keyEntered ->
                    if (com.experience.updater.logic.BetaEnroll.adminMatches(keyEntered, emailAddr)) {
                        prefs.adminUnlocked = true; prefs.adminEmail = emailAddr; prefs.beta = true
                        adminUnlocked = true; beta = true
                        UpdaterModel.resetCheck()
                    }
                },
                onLockAdmin = {
                    prefs.adminUnlocked = false
                    adminUnlocked = false
                    UpdaterModel.resetCheck()
                },
                onSwitchSource = {
                    source = if (source == Source.PixelExperience) Source.ExperienceUi else Source.PixelExperience
                    prefs.source = source
                    UpdaterModel.check(context)
                },
                onDownload = { DownloadController.start(context, it) },
                onPause = { DownloadController.cancel(context) },
                onDelete = { DownloadController.delete(context, it) },
                onInstallRoot = { offer, downloaded, saved -> UpdaterModel.installWithRoot(context, offer, downloaded, saved) },
                onDismissInstall = { UpdaterModel.dismissInstall() },
                onDismissDownload = { DownloadController.dismiss() },
                onCancelQueued = { UpdaterModel.cancelQueued(context) },
                onMarkInstalling = { UpdaterModel.markInstalling(context, it); marked++ },
                onNotificationSettings = { openNotificationSettings() },
                onPickLocalZip = { pickZip.launch(arrayOf("application/zip")) },
                onInstallLocalRoot = { UpdaterModel.installLocalWithRoot(context, it) },
                onClearLocal = { UpdaterModel.clearLocal() },
                onRebootRecovery = { UpdaterModel.rebootToRecovery(context) },
                onSetAlturaEdition = { alturaEdition = it; prefs.alturaEdition = it },
                onLoadAltura = { UpdaterModel.loadAltura() },
                onInstallAltura = { build -> UpdaterModel.installAltura(context, build) },
                onSwitchToAltura = { build -> UpdaterModel.switchToAltura(context, build) },
                onSwitchToAndroid = { build -> UpdaterModel.switchToAndroid(context, build) },
                onSetSuPath = { path ->
                    val v = path.trim().ifBlank { null }
                    prefs.customSuPath = v
                    com.experience.updater.system.Root.customPath = v
                    customSuPath = v
                    UpdaterModel.resetCheck()
                },
                onRequestShizuku = { runCatching { rikka.shizuku.Shizuku.requestPermission(4001) } },
                onSetPrivilegeMethod = { m ->
                    prefs.privilegeMethod = m
                    privMethod = m
                    UpdaterModel.resetCheck()
                },
            ),
        )
    }

    private data class Env(
        val system: SystemSummary,
        val suPath: String?,
        val sdCard: Boolean,
        val notifications: Boolean,
        val pendingBuild: String?,
        val privileged: Boolean,
        val shizukuStatus: String,
        val shizukuGranted: Boolean,
    )
}
