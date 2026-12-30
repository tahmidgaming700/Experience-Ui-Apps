package com.experience.updater

import android.content.Context
import android.util.Log
import com.experience.updater.download.DownloadController
import com.experience.updater.download.DownloadState
import com.experience.updater.download.Downloader
import com.experience.updater.download.Saved
import com.experience.updater.logic.CheckResult
import com.experience.updater.logic.Channels
import com.experience.updater.logic.InstallRecords
import com.experience.updater.logic.Installed
import com.experience.updater.logic.ManifestException
import com.experience.updater.logic.Manifests
import com.experience.updater.logic.Offer
import com.experience.updater.logic.OsBuild
import com.experience.updater.logic.RecoveryPaths
import com.experience.updater.logic.Selection
import com.experience.updater.logic.Source
import com.experience.updater.system.DeviceInfo
import com.experience.updater.system.Root
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

sealed interface CheckState {
    data object Idle : CheckState
    data object Checking : CheckState
    data class Done(val result: CheckResult, val checkedAt: Long) : CheckState
}

sealed interface InstallState {
    data object Idle : InstallState
    data class Working(val step: String) : InstallState
    data class Failed(val message: String) : InstallState

    /**
     * The OpenRecoveryScript was written but the system did not restart: the next recovery start,
     * for any reason, installs [buildNumber] by itself unless the queued install is cancelled.
     */
    data class Queued(val message: String, val buildNumber: String) : InstallState

    /** A finished action with nothing to fix (e.g. the queued install was removed). */
    data class Info(val message: String) : InstallState
}

/** Checking for updates and the root ("Install automatically") path; app-wide state. */
object UpdaterModel {
    private const val TAG = "ExperienceUpdater"
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var checkJob: Job? = null
    private var installJob: Job? = null

    private val _check = MutableStateFlow<CheckState>(CheckState.Idle)
    val check: StateFlow<CheckState> = _check
    private val _install = MutableStateFlow<InstallState>(InstallState.Idle)
    val install: StateFlow<InstallState> = _install

    /** The running system as the updater sees it (records reconciled first). */
    fun installed(context: Context): Installed {
        val prefs = Prefs(context)
        val sdk = DeviceInfo.sdk
        val date = DeviceInfo.systemDateUtc
        val records = InstallRecords.reconcile(prefs.records, sdk, date)
        if (records != prefs.records) prefs.records = records
        return Installed(
            sdk = sdk,
            isExperienceUi = DeviceInfo.isExperienceUi,
            buildNumber = InstallRecords.installedBuild(DeviceInfo.experienceBuildNumber, records),
            systemDateUtc = date,
        )
    }

    fun resetCheck() { checkJob?.cancel(); _check.value = CheckState.Idle }

    fun check(context: Context) {
        // EarthOS S Desktop: phone manifests are never read there (DesktopModel checks its releases).
        if (DeviceInfo.desktop != null) return
        val app = context.applicationContext
        val prefs = Prefs(app)
        val source = prefs.source
        val channel = Channels.of(prefs.beta)
        checkJob?.cancel()
        _check.value = CheckState.Checking
        checkJob = scope.launch {
            val result = try {
                val device = installed(app)
                val url = Manifests.url(source, device.sdk)
                Log.i(TAG, "manifest $url (channel $channel)")
                val manifest = Manifests.parse(fetch(url), source)
                // Pure Pixel Experience has no build-number property: the Pixel Experience
                // manifest's system dates recognise its builds while EarthOS is chosen.
                val known = if (source != Source.PixelExperience && device.buildNumber == null && !device.isExperienceUi) {
                    runCatching { Manifests.parse(fetch(Manifests.url(Source.PixelExperience, device.sdk)), Source.PixelExperience).builds }.getOrDefault(emptyList())
                } else emptyList()
                Selection.evaluate(manifest, channel, device, known)
            } catch (e: CancellationException) {
                throw e
            } catch (e: ManifestException) {
                CheckResult.Error(e.message ?: "Invalid update manifest")
            } catch (e: IOException) {
                CheckResult.Error("Couldn't reach the update server (${e.message ?: e.javaClass.simpleName})")
            } catch (e: RuntimeException) {
                CheckResult.Error("The check failed (${e.message ?: e.javaClass.simpleName})")
            }
            Log.i(TAG, "result $result")
            if (result is CheckResult.Available) DownloadController.restore(app, result.offer.build)
            _check.value = CheckState.Done(result, System.currentTimeMillis())
        }
    }

    private fun fetch(url: String): String {
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 15_000; readTimeout = 20_000
            setRequestProperty("Accept", "application/json")
            setRequestProperty("Cache-Control", "no-cache")
        }
        try {
            val code = conn.responseCode
            if (code == 404) throw IOException("no manifest is published at ${url.substringAfterLast('/')} yet")
            if (code !in 200..299) throw IOException("HTTP $code")
            return conn.inputStream.bufferedReader().use { it.readText() }
        } finally {
            conn.disconnect()
        }
    }

    /** Whether an `su` binary exists (not whether root is granted: that is asked on install). */
    fun suPath(): String? = Root.findSu()

    /**
     * "Install automatically" (root only): re-verifies the zip, writes the OpenRecoveryScript
     * `install /external_sd/...` and reboots to recovery. The script never wipes; an erase step
     * stays the user's (shown in the steps).
     */
    fun installWithRoot(context: Context, offer: Offer, saved: Saved) {
        if (installJob?.isActive == true) return
        if (DeviceInfo.desktop != null) return // never root, never recovery on EarthOS S Desktop
        val app = context.applicationContext
        installJob = scope.launch {
            if (Root.findSu() == null) {
                _install.value = InstallState.Failed("This phone has no su (root), so the updater can't start the install. Use the steps below.")
                return@launch
            }
            if (!RecoveryPaths.readableByRecovery(saved.androidPath)) {
                _install.value = InstallState.Failed("The update isn't on the microSD card, so the recovery can't read it.")
                return@launch
            }
            _install.value = InstallState.Working("Asking for root access…")
            if (!Root.isGranted()) {
                _install.value = InstallState.Failed("Root access was denied or not answered. Use the steps below, or allow EarthOS Updater in your root app and try again.")
                return@launch
            }
            _install.value = InstallState.Working("Checking the download again…")
            val sha = runCatching { Downloader.sha256(app, saved) }.getOrNull()
            if (sha != offer.build.sha256) {
                _install.value = InstallState.Failed("The download no longer matches its checksum. Delete it and download again.")
                return@launch
            }
            _install.value = InstallState.Working("Writing the install command and restarting into recovery…")
            val prefs = Prefs(app)
            prefs.records = prefs.records.copy(pending = InstallRecords.Pending(offer.build.buildNumber, offer.build.sdk, DeviceInfo.systemDateUtc))
            val kind = DeviceInfo.recoveryKind()
            val ok = RecoveryPaths.okMarker(kind)
            val r = Root.run(RecoveryPaths.rootScriptFor(kind, saved.recoveryPath, zipAndroidPath = saved.androidPath))
            Log.i(TAG, "recovery queue exit ${r.exitCode}: ${r.output}")
            _install.value = when {
                r.exitCode == 6 && r.output.contains(ok) -> InstallState.Queued(
                    "The install is queued, but the system refused to restart into recovery. Turn the phone off, then hold Power + Volume Up: " +
                        "the recovery installs the update by itself. Until then ANY start of the recovery installs it; cancel the queued install if you don't want that.",
                    offer.build.buildNumber,
                )
                !r.ok || !r.output.contains(ok) -> InstallState.Failed(
                    "Couldn't prepare the recovery (exit ${r.exitCode}): ${r.output.lines().lastOrNull { it.isNotBlank() } ?: "no output"}",
                )
                else -> InstallState.Working("Restarting into recovery…")
            }
        }
    }

    /** Removes a queued OpenRecoveryScript (root), so the recovery installs nothing by itself. */
    fun cancelQueued(context: Context) {
        if (installJob?.isActive == true) return
        val queued = _install.value as? InstallState.Queued
        val app = context.applicationContext
        installJob = scope.launch {
            _install.value = InstallState.Working("Removing the queued install…")
            val kind = DeviceInfo.recoveryKind()
            val r = Root.run(RecoveryPaths.cancelScriptFor(kind))
            Log.i(TAG, "recovery cancel exit ${r.exitCode}: ${r.output}")
            _install.value = if (r.ok && r.output.contains(RecoveryPaths.cancelledMarker(kind))) {
                val prefs = Prefs(app)
                if (queued != null && prefs.records.pending?.buildNumber == queued.buildNumber) prefs.records = prefs.records.copy(pending = null)
                InstallState.Info("The queued install was removed: the recovery will not install anything by itself.")
            } else {
                InstallState.Queued(
                    "Couldn't remove the queued install (exit ${r.exitCode}): ${r.output.lines().lastOrNull { it.isNotBlank() } ?: "no output"}. " +
                        "The next start of the recovery may still install the update by itself.",
                    queued?.buildNumber ?: "",
                )
            }
        }
    }

    /**
     * The user is about to install [build] by hand from the recovery: record it as pending, so
     * after the restart (a new system date at that Android version) it counts as installed and is
     * not offered again (InstallRecords). Not recorded at download time: a downloaded zip may
     * never be installed, or another zip may be picked in the recovery.
     */
    fun markInstalling(context: Context, build: OsBuild) {
        val prefs = Prefs(context.applicationContext)
        prefs.records = prefs.records.copy(pending = InstallRecords.Pending(build.buildNumber, build.sdk, DeviceInfo.systemDateUtc))
    }

    /** The build number recorded as being installed (pending), if any. */
    fun pendingBuild(context: Context): String? = Prefs(context.applicationContext).records.pending?.buildNumber

    fun dismissInstall() { _install.value = InstallState.Idle }

    /** True when the download state belongs to [build]. */
    fun isFor(state: DownloadState, build: OsBuild): Boolean = when (state) {
        is DownloadState.Running -> state.build.sha256 == build.sha256
        is DownloadState.Verifying -> state.build.sha256 == build.sha256
        is DownloadState.Ready -> state.build.sha256 == build.sha256
        is DownloadState.Failed -> state.build.sha256 == build.sha256
        DownloadState.Idle -> false
    }
}
