package com.experience.updater

import android.content.Context
import android.net.Uri
import android.util.Log
import com.experience.updater.download.DownloadController
import com.experience.updater.download.DownloadState
import com.experience.updater.download.Downloader
import com.experience.updater.download.NoSdCardException
import com.experience.updater.download.Saved
import com.experience.updater.download.Storage
import com.experience.updater.logic.AlturaArtifact
import com.experience.updater.logic.AlturaBuild
import com.experience.updater.logic.AlturaReleases
import com.experience.updater.logic.AlturaState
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
import com.experience.updater.system.PrivilegedShell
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
/** A user-picked local update .zip as it moves from picked to on the microSD card. */
sealed interface LocalStage {
    data object Idle : LocalStage
    data object Staging : LocalStage
    data class Staged(val saved: Saved) : LocalStage
    data class Failed(val message: String) : LocalStage
}

object UpdaterModel {
    private const val TAG = "ExperienceUpdater"
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var checkJob: Job? = null
    private var installJob: Job? = null

    private val _check = MutableStateFlow<CheckState>(CheckState.Idle)
    val check: StateFlow<CheckState> = _check
    private val _install = MutableStateFlow<InstallState>(InstallState.Idle)
    val install: StateFlow<InstallState> = _install

    /** Local update: a user-picked .zip being copied to the card, staged, or failed. */
    private val _localStage = MutableStateFlow<LocalStage>(LocalStage.Idle)
    val localStage: StateFlow<LocalStage> = _localStage

    /** Altura Mobile lane awareness (per-edition latest build), fetched from the Altura manifest. */
    private val _altura = MutableStateFlow<AlturaState>(AlturaState.Idle)
    val altura: StateFlow<AlturaState> = _altura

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
            if (result is CheckResult.Available) {
                // Restore the build the offer downloads by default: the incremental delta when it
                // applies to this phone, else the full zip (the UI can still fall back to the full).
                val o = result.offer
                val restoreBuild = (if (o.deltaApplicable) o.build.asDelta() else null) ?: o.build
                DownloadController.restore(app, restoreBuild)
            }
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
    fun suPath(context: Context): String? {
        Root.customPath = Prefs(context).customSuPath
        return Root.findSu()
    }

    /** The owner's preferred privileged mechanism, or null for auto (su first, then Shizuku). */
    private fun preferredMethod(context: Context): PrivilegedShell.Method? = when (Prefs(context).privilegeMethod) {
        "su" -> PrivilegedShell.Method.SU
        "shizuku" -> PrivilegedShell.Method.SHIZUKU
        else -> null
    }

    /**
     * What privileged access is usable right now (su or Shizuku) - the UI shows the automatic
     * install / reboot-to-recovery actions when this is not NONE. Sets [Root.customPath] first.
     */
    fun privileged(context: Context): PrivilegedShell.Method {
        Root.customPath = Prefs(context).customSuPath
        return PrivilegedShell.available(preferredMethod(context))
    }

    /**
     * "Install automatically" (root only): re-verifies the zip, writes the OpenRecoveryScript
     * `install /external_sd/...` and reboots to recovery. The script never wipes; an erase step
     * stays the user's (shown in the steps).
     *
     * [downloaded] is the build whose zip is on the card — the incremental delta when the offer
     * routed the delta, else the full build ([offer.build]). The file is verified against its
     * checksum, but the install is recorded under the offer's (final) build number either way,
     * because flashing the delta produces the same final build.
     */
    fun installWithRoot(context: Context, offer: Offer, downloaded: OsBuild, saved: Saved) {
        if (installJob?.isActive == true) return
        if (DeviceInfo.desktop != null) return // never root, never recovery on EarthOS S Desktop
        val app = context.applicationContext
        Root.customPath = Prefs(app).customSuPath
        val pref = preferredMethod(app)
        installJob = scope.launch {
            val method = PrivilegedShell.available(pref)
            if (method == PrivilegedShell.Method.NONE) {
                _install.value = InstallState.Failed("No privileged access (no su, and Shizuku isn't running/granted), so the updater can't start the install. Use the steps below, grant Shizuku, or Set su path. Note: writing the recovery command needs ROOT, so Shizuku must be root-started.")
                return@launch
            }
            if (!RecoveryPaths.readableByRecovery(saved.androidPath)) {
                _install.value = InstallState.Failed("The update isn't on the microSD card, so the recovery can't read it.")
                return@launch
            }
            _install.value = InstallState.Working("Asking for privileged access…")
            if (!PrivilegedShell.isGranted(method)) {
                _install.value = InstallState.Failed("Privileged access was denied or not answered. Use the steps below, or allow EarthOS Updater in your root app / Shizuku, and try again.")
                return@launch
            }
            _install.value = InstallState.Working("Checking the download again…")
            val sha = runCatching { Downloader.sha256(app, saved) }.getOrNull()
            if (sha != downloaded.sha256) {
                _install.value = InstallState.Failed("The download no longer matches its checksum. Delete it and download again.")
                return@launch
            }
            _install.value = InstallState.Working("Writing the install command and restarting into recovery…")
            val prefs = Prefs(app)
            prefs.records = prefs.records.copy(pending = InstallRecords.Pending(offer.build.buildNumber, offer.build.sdk, DeviceInfo.systemDateUtc))
            val kind = DeviceInfo.recoveryKind()
            val ok = RecoveryPaths.okMarker(kind)
            val r = PrivilegedShell.runScript(RecoveryPaths.rootScriptFor(kind, saved.recoveryPath, zipAndroidPath = saved.androidPath), method = method)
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
        Root.customPath = Prefs(app).customSuPath
        val method = PrivilegedShell.available(preferredMethod(app))
        installJob = scope.launch {
            _install.value = InstallState.Working("Removing the queued install…")
            val kind = DeviceInfo.recoveryKind()
            val r = PrivilegedShell.runScript(RecoveryPaths.cancelScriptFor(kind), method = method)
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

    // ── Reboot to recovery (root) ──────────────────────────────────────────────────────

    /** Reboot straight into the recovery (root). The phone restarts, so there is no success UI. */
    fun rebootToRecovery(context: Context) {
        if (DeviceInfo.desktop != null) return
        Root.customPath = Prefs(context).customSuPath
        val pref = preferredMethod(context)
        scope.launch {
            val method = PrivilegedShell.available(pref)
            if (method == PrivilegedShell.Method.NONE) {
                _install.value = InstallState.Failed("No privileged access (no su, and Shizuku isn't running/granted), so the updater can't reboot to recovery. Turn the phone off, then hold Power + Volume Up. (Reboot-to-recovery works even with ADB/shell Shizuku.)")
                return@launch
            }
            _install.value = InstallState.Working("Rebooting into recovery…")
            val r = PrivilegedShell.runScript(RecoveryPaths.rebootRecoveryScript(), timeoutSeconds = 20, method = method)
            if (!r.ok && !r.output.contains("RB_OK")) {
                _install.value = InstallState.Failed("Couldn't reboot to recovery (exit ${r.exitCode}). Turn the phone off, then hold Power + Volume Up.")
            }
        }
    }

    // ── Local update (MIUI/HyperOS style): install a user-picked .zip ──────────────────

    /** Copies a picked .zip to the microSD card (the recovery reads it there), then stages it. */
    fun stageLocalZip(context: Context, uri: Uri) {
        val app = context.applicationContext
        _localStage.value = LocalStage.Staging
        scope.launch {
            _localStage.value = try {
                val name = Storage.displayName(app, uri)?.takeIf { it.endsWith(".zip", ignoreCase = true) } ?: "local-update.zip"
                LocalStage.Staged(Storage.copyToCard(app, uri, name))
            } catch (e: Exception) {
                LocalStage.Failed(e.message ?: "Couldn't copy the zip to the microSD card.")
            }
        }
    }

    fun clearLocal() { _localStage.value = LocalStage.Idle }

    /**
     * Install a staged local zip via root: writes the recovery's install command for [saved] and
     * reboots to recovery. No manifest/sha check — the zip is whatever the user chose, so the
     * recovery's own signature check is the only gate (use a Harmony-signed / recovery-acceptable zip).
     */
    fun installLocalWithRoot(context: Context, saved: Saved) {
        if (installJob?.isActive == true) return
        if (DeviceInfo.desktop != null) return
        Root.customPath = Prefs(context).customSuPath
        val pref = preferredMethod(context)
        installJob = scope.launch {
            val method = PrivilegedShell.available(pref)
            if (method == PrivilegedShell.Method.NONE) {
                _install.value = InstallState.Failed("No privileged access (no su, and Shizuku isn't running/granted), so install it by hand from the recovery. Writing the recovery command needs ROOT (so Shizuku must be root-started).")
                return@launch
            }
            if (!RecoveryPaths.readableByRecovery(saved.androidPath)) {
                _install.value = InstallState.Failed("The zip isn't on the microSD card, so the recovery can't read it.")
                return@launch
            }
            _install.value = InstallState.Working("Asking for privileged access…")
            if (!PrivilegedShell.isGranted(method)) {
                _install.value = InstallState.Failed("Privileged access was denied or not answered.")
                return@launch
            }
            _install.value = InstallState.Working("Writing the install command and restarting into recovery…")
            val kind = DeviceInfo.recoveryKind()
            val ok = RecoveryPaths.okMarker(kind)
            val r = PrivilegedShell.runScript(RecoveryPaths.rootScriptFor(kind, saved.recoveryPath, zipAndroidPath = saved.androidPath), method = method)
            Log.i(TAG, "local recovery queue exit ${r.exitCode}: ${r.output}")
            _install.value = when {
                r.exitCode == 6 && r.output.contains(ok) -> InstallState.Queued(
                    "The install is queued, but the system refused to restart into recovery. Turn the phone off, then hold Power + Volume Up to install it.", "",
                )
                !r.ok || !r.output.contains(ok) -> InstallState.Failed(
                    "Couldn't prepare the recovery (exit ${r.exitCode}): ${r.output.lines().lastOrNull { it.isNotBlank() } ?: "no output"}",
                )
                else -> InstallState.Working("Restarting into recovery…")
            }
        }
    }

    // ── Altura Mobile lane ─────────────────────────────────────────────────────────────

    /** Fetch the Altura OTA manifest (both editions' latest). Graceful when it isn't published. */
    fun loadAltura() {
        if (_altura.value is AlturaState.Loading) return
        _altura.value = AlturaState.Loading
        scope.launch {
            _altura.value = try {
                val builds = AlturaReleases.parse(fetch(AlturaReleases.url()))
                if (builds.isEmpty()) AlturaState.NotPublished else AlturaState.Loaded(builds)
            } catch (e: IOException) {
                if ((e.message ?: "").contains("no manifest is published")) AlturaState.NotPublished
                else AlturaState.Error(e.message ?: "Couldn't reach the Altura manifest.")
            } catch (e: Exception) {
                AlturaState.Error(e.message ?: "Couldn't read the Altura manifest.")
            }
        }
    }

    /**
     * "Install all": download the whole Altura set for the chosen edition to the microSD card
     * (installer, every rootfs part, the kernel image and the Switch-to-Altura zip), each verified
     * against its sha256, then flash the zips through the NORMAL Harmony Recovery's `install`
     * OpenRecoveryScript, in order, and reboot — the same recovery path the PE/EarthOS install
     * uses, never Internet Recovery. The kernel .img rides along on the card; the installer /
     * to-altura zip writes it to the kernel partition (the recovery's zip install can't flash a raw
     * .img). This app downloads and triggers only; the recovery checks each Harmony signature and
     * flashes. Nothing here is boot-tested.
     */
    fun installAltura(context: Context, build: AlturaBuild) =
        downloadThenFlash(context, build.downloadSet(), build.flashZips(), "Altura OS Mobile ${build.version} · ${build.edition.display}")

    /** "Switch to Altura": download the edition's to_altura zip and flash it via Harmony Recovery. */
    fun switchToAltura(context: Context, build: AlturaBuild) {
        val a = build.toAltura
        if (a == null) { _install.value = InstallState.Failed("This Altura build publishes no Switch-to-Altura zip."); return }
        downloadThenFlash(context, listOf(a), listOf(a), "Switch to Altura (${build.edition.display})")
    }

    /** "Switch to Android" (revert): download the edition's to_android zip and flash it via Harmony Recovery. */
    fun switchToAndroid(context: Context, build: AlturaBuild) {
        val a = build.toAndroid
        if (a == null) { _install.value = InstallState.Failed("This Altura build publishes no Switch-to-Android (revert) zip."); return }
        downloadThenFlash(context, listOf(a), listOf(a), "Switch to Android (revert)")
    }

    /**
     * Shared Altura flow: download every artifact in [downloadSet] to the card (sha256-verified,
     * multi-connection), then queue [flashZips] for the NORMAL recovery with one `install`
     * OpenRecoveryScript and reboot — exactly the recovery path the PE/EarthOS install uses, never
     * Internet Recovery. Root is needed only to write the recovery command and reboot, not to
     * download; the recovery checks each Harmony signature and flashes. Nothing here is boot-tested.
     */
    private fun downloadThenFlash(context: Context, downloadSet: List<AlturaArtifact>, flashZips: List<AlturaArtifact>, label: String) {
        if (installJob?.isActive == true) return
        if (DeviceInfo.desktop != null) return
        val app = context.applicationContext
        Root.customPath = Prefs(app).customSuPath
        val pref = preferredMethod(app)
        installJob = scope.launch {
            if (!Storage.hasSdCard(app)) {
                _install.value = InstallState.Failed(NoSdCardException.NO_SD_CARD)
                return@launch
            }
            // 1) Download every part to the card, verifying each against its sha256. Other parts stay.
            val savedByUrl = HashMap<String, Saved>()
            for ((i, art) in downloadSet.withIndex()) {
                val human = "${art.label} (${i + 1}/${downloadSet.size})"
                _install.value = InstallState.Working("Downloading $human…")
                val saved = try {
                    Downloader.downloadArtifact(
                        app, art.url, art.size, art.sha256, Downloader.artifactFileName(art.url),
                        progress = { done, total, conns ->
                            val pct = if (total > 0) (done * 100 / total).toInt() else 0
                            val c = if (conns > 1) " · $conns connections" else ""
                            _install.value = InstallState.Working("Downloading $human — $pct%$c")
                        },
                        verifying = { _install.value = InstallState.Working("Verifying $human…") },
                    )
                } catch (e: CancellationException) {
                    throw e
                } catch (e: IOException) {
                    _install.value = InstallState.Failed("Couldn't download ${art.label}: ${e.message ?: e.javaClass.simpleName}. Check the connection and the microSD card, then try again.")
                    return@launch
                }
                if (!RecoveryPaths.readableByRecovery(saved.androidPath)) {
                    _install.value = InstallState.Failed("${art.label} didn't land on the microSD card, so the recovery can't read it.")
                    return@launch
                }
                savedByUrl[art.url] = saved
            }
            // 2) Gate privileged access, write the normal recovery's multi-install ORS and reboot.
            val method = PrivilegedShell.available(pref)
            if (method == PrivilegedShell.Method.NONE) {
                _install.value = InstallState.Failed("The set is on the microSD card, but there's no privileged access (no su, and Shizuku isn't running/granted) to start the install. Flash Harmony Recovery and use How to install, or grant root / a root-started Shizuku, then try again.")
                return@launch
            }
            _install.value = InstallState.Working("Asking for privileged access…")
            if (!PrivilegedShell.isGranted(method)) {
                _install.value = InstallState.Failed("Privileged access was denied or not answered. Allow EarthOS Updater in your root app / Shizuku, or use How to install.")
                return@launch
            }
            val flashSaved = flashZips.mapNotNull { savedByUrl[it.url] }
            if (flashSaved.size != flashZips.size) {
                _install.value = InstallState.Failed("A zip to flash is missing after the download, so the install wasn't queued. Try again.")
                return@launch
            }
            _install.value = InstallState.Working("Writing the install command and restarting into recovery…")
            val kind = DeviceInfo.recoveryKind()
            val ok = RecoveryPaths.okMarker(kind)
            val script = RecoveryPaths.rootScriptMultiFor(kind, flashSaved.map { it.recoveryPath }, flashSaved.map { it.androidPath })
            val r = PrivilegedShell.runScript(script, method = method)
            Log.i(TAG, "altura recovery queue ($label) exit ${r.exitCode}: ${r.output}")
            _install.value = when {
                r.exitCode == 6 && r.output.contains(ok) -> InstallState.Queued(
                    "$label is downloaded and queued for Harmony Recovery, but the system refused to restart into recovery. Turn the phone off, then hold Power + Volume Up: the recovery installs the signed set by itself. Until then ANY start of the recovery installs it. Nothing here is boot-tested.",
                    "",
                )
                !r.ok || !r.output.contains(ok) -> InstallState.Failed(
                    "Couldn't prepare the recovery (exit ${r.exitCode}): ${r.output.lines().lastOrNull { it.isNotBlank() } ?: "no output"}",
                )
                else -> InstallState.Working("Restarting into recovery…")
            }
        }
    }

    /** True when the download state belongs to [build]. */
    fun isFor(state: DownloadState, build: OsBuild): Boolean = when (state) {
        is DownloadState.Running -> state.build.sha256 == build.sha256
        is DownloadState.Verifying -> state.build.sha256 == build.sha256
        is DownloadState.Ready -> state.build.sha256 == build.sha256
        is DownloadState.Failed -> state.build.sha256 == build.sha256
        DownloadState.Idle -> false
    }
}
