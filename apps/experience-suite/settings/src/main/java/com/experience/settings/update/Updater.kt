package com.experience.settings.update

import android.content.Context
import android.os.Build
import android.os.Environment
import android.util.Log
import com.experience.design.system.SystemInfo
import com.experience.design.tv.Tv
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

sealed interface CheckState {
    data object Idle : CheckState
    data object Checking : CheckState
    data class Done(val status: UpdateStatus, val checkedAt: Long) : CheckState
}

sealed interface DownloadState {
    data object Idle : DownloadState
    data class Downloading(val done: Long, val total: Long) : DownloadState
    data object Verifying : DownloadState
    /** [sha256]: the verified checksum of [file] (the image's or the recovery zip's). */
    data class Ready(val file: File, val build: ChannelBuild, val sha256: String? = build.sha256) : DownloadState
    data class Failed(val message: String) : DownloadState
}

sealed interface InstallState {
    data object Idle : InstallState
    data class Working(val step: String) : InstallState
    /** No su, or su refused this app: show how to enable phh-su. */
    data class NeedsRoot(val reason: String) : InstallState
    data class Failed(val message: String) : InstallState
}

/**
 * The Experience "foundation" updater: fetches the OTA manifest, compares build
 * numbers and downloads + verifies the GSI image. It runs in an app-wide scope so a
 * download continues while the user leaves the screen (as long as the process lives).
 * It never writes partitions itself. Two install paths: the system image with fastbootd
 * steps for a computer, or the recovery zip handed to TWRP through OpenRecoveryScript
 * (root required, see [installWithTwrp]).
 */
object Updater {
    private const val TAG = "ExperienceUpdater"
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var checkJob: Job? = null
    private var downloadJob: Job? = null

    private val _check = MutableStateFlow<CheckState>(CheckState.Idle)
    val check: StateFlow<CheckState> = _check
    private val _download = MutableStateFlow<DownloadState>(DownloadState.Idle)
    val download: StateFlow<DownloadState> = _download
    private val _install = MutableStateFlow<InstallState>(InstallState.Idle)
    val install: StateFlow<InstallState> = _install
    private var installJob: Job? = null

    /**
     * The OTA manifest of this device ([UpdateLogic.selectManifestUrl]):
     * ro.experience.updater.uri, written into each image by the build (the TV GSI points it
     * at experience-ui-11-tv.json). Without it (not Experience UI, or an older build) a TV
     * build or a television device (leanback or the television UI mode) uses the TV
     * manifest, anything else the phone GSI manifest.
     */
    fun manifestUrl(context: Context): String = UpdateLogic.selectManifestUrl(
        updaterUri = SystemInfo.prop("ro.experience.updater.uri"),
        variant = SystemInfo.experienceVariant,
        characteristics = SystemInfo.prop("ro.build.characteristics"),
        deviceIsTv = Tv.isTv(context),
    )

    /** File name of [manifestUrl], shown as the update source. */
    fun manifestName(context: Context): String = manifestUrl(context).substringAfterLast('/').substringBefore('?')
    val installedBuild: String get() = SystemInfo.prop("ro.experience.build.number").ifBlank { "0" }

    fun defaultChannel(): String = SystemInfo.experienceReleaseChannel.lowercase().takeIf { it in UpdateLogic.CHANNELS } ?: "stable"

    fun check(context: Context, channel: String) {
        checkJob?.cancel()
        _check.value = CheckState.Checking
        val manifestUrl = manifestUrl(context.applicationContext)
        checkJob = scope.launch {
            Log.i(TAG, "manifest $manifestUrl")
            val status = try {
                val manifest = UpdateLogic.parse(fetch(manifestUrl))
                UpdateLogic.evaluate(manifest, channel, installedBuild, Build.VERSION.SDK_INT)
            } catch (e: CancellationException) {
                throw e
            } catch (e: ManifestException) {
                UpdateStatus.Error(e.message ?: "Invalid update manifest")
            } catch (e: IOException) {
                UpdateStatus.Error("Couldn't reach the update server (${e.message ?: e.javaClass.simpleName})")
            }
            // The outcome too, so a log shows what the page was given to display.
            Log.i(TAG, "result ${UpdateLogic.describe(status)} (channel $channel, installed $installedBuild)")
            _check.value = CheckState.Done(status, System.currentTimeMillis())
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
            if (code == 404) throw IOException("no manifest published at $url")
            if (code !in 200..299) throw IOException("HTTP $code")
            return conn.inputStream.bufferedReader().use { it.readText() }
        } finally {
            conn.disconnect()
        }
    }

    /**
     * Where updates are saved: Settings' folder on the microSD card when one is inserted
     * (/storage/<uuid>/Android/data/com.experience.settings/files/updates, no storage
     * permission needed), else internal storage. TWRP builds without FBE decryption, such as
     * the JKM ExperienceTWRP, can only read the zip from the microSD card.
     */
    fun downloadsDir(context: Context): File = sdCardDir(context) ?: internalDir(context)

    private fun internalDir(context: Context): File =
        (context.getExternalFilesDir("updates") ?: File(context.filesDir, "updates")).apply { mkdirs() }

    /** Settings' updates folder on a mounted, writable microSD card, or null. */
    fun sdCardDir(context: Context): File? = context.getExternalFilesDirs("updates").asSequence()
        .filterNotNull()
        .filter { runCatching { Environment.isExternalStorageRemovable(it) && Environment.getExternalStorageState(it) == Environment.MEDIA_MOUNTED }.getOrDefault(false) }
        .firstOrNull { it.mkdirs() || it.isDirectory }

    /**
     * /data is encrypted, so a TWRP without decryption (most builds for GSI phones, including
     * the JKM ExperienceTWRP) can't read internal storage: the zip must be on the microSD card.
     */
    private val dataEncrypted: Boolean get() = SystemInfo.prop("ro.crypto.state") == "encrypted"

    fun isOnSdCard(file: File): Boolean = OpenRecovery.removableRelative(file.absolutePath) != null

    /**
     * Moves a verified update from internal storage to the microSD card: copies it next to
     * the card's copy as .part, checks the copy's SHA-256, renames it and deletes the
     * original. Returns the file to use (the original if there's no card or it fails).
     */
    private fun moveToSdCard(context: Context, file: File, expectedSha: String?): File {
        if (isOnSdCard(file)) return file
        val dir = sdCardDir(context) ?: return file
        val target = File(dir, file.name)
        val part = File(dir, "${file.name}.part")
        try {
            if (dir.usableSpace < file.length() + (16L shl 20)) {
                Log.w(TAG, "microSD has ${dir.usableSpace} bytes free, need ${file.length()}")
                return file
            }
            file.inputStream().use { input -> part.outputStream().use { input.copyTo(it, 256 * 1024) } }
            if (part.length() != file.length() || (expectedSha != null && sha256(part) != expectedSha)) {
                part.delete(); Log.w(TAG, "copy of ${file.name} to microSD didn't verify"); return file
            }
            target.delete()
            if (!part.renameTo(target)) { part.delete(); return file }
            file.delete()
            Log.i(TAG, "moved ${file.name} to ${target.absolutePath}")
            return target
        } catch (e: IOException) {
            part.delete(); Log.w(TAG, "moving ${file.name} to microSD failed", e); return file
        }
    }

    /**
     * Devices whose system lives in a dynamic "super" partition can't have it written by a
     * recovery zip; they install with fastbootd.
     */
    val hasDynamicPartitions: Boolean get() = SystemInfo.prop("ro.boot.dynamic_partitions") == "true"

    fun defaultMethod(): InstallMethod = if (hasDynamicPartitions) InstallMethod.Fastboot else InstallMethod.Twrp

    /** The recovery zip of [build]: from the manifest, else the .zip published next to the image. */
    private fun resolveRecoveryZip(build: ChannelBuild): Artifact {
        build.recoveryZip?.let { return it }
        val url = UpdateLogic.siblingZipUrl(build.url) ?: throw IOException("this build has no recovery zip")
        val sha = try {
            UpdateLogic.parseSha256File(fetch("$url.sha256"))
        } catch (e: IOException) {
            throw IOException("no recovery zip is published for build ${build.buildNumber}")
        } ?: throw IOException("the recovery zip's checksum file is malformed")
        return Artifact(url, sha, 0L)
    }

    fun startDownload(context: Context, build: ChannelBuild, method: InstallMethod = InstallMethod.Fastboot) {
        if (downloadJob?.isActive == true) return
        if (build.url == null || build.sha256 == null) return
        val appContext = context.applicationContext
        val dir = downloadsDir(appContext)
        _install.value = InstallState.Idle
        downloadJob = scope.launch {
            var part: File? = null
            try {
                _download.value = DownloadState.Downloading(0, if (method == InstallMethod.Fastboot) build.size else 0)
                val art = if (method == InstallMethod.Twrp) resolveRecoveryZip(build) else build.image!!
                val expected = art.sha256
                val target = File(dir, art.fileName)
                part = File(dir, "${art.fileName}.part")
                // Reuse a previously verified download (moving one saved on internal storage
                // before a microSD card was used to the card).
                if (target.isFile && sha256(target) == expected) {
                    _download.value = DownloadState.Ready(target, build, expected); return@launch
                }
                val old = File(internalDir(appContext), art.fileName)
                if (old != target && old.isFile && sha256(old) == expected) {
                    _download.value = DownloadState.Verifying
                    _download.value = DownloadState.Ready(moveToSdCard(appContext, old, expected), build, expected); return@launch
                }
                _download.value = DownloadState.Downloading(0, art.size)
                val digest = MessageDigest.getInstance("SHA-256")
                val conn = (URL(art.url).openConnection() as HttpURLConnection).apply { connectTimeout = 15_000; readTimeout = 30_000 }
                try {
                    if (conn.responseCode !in 200..299) throw IOException("HTTP ${conn.responseCode}")
                    val total = conn.contentLengthLong.takeIf { it > 0 } ?: art.size
                    conn.inputStream.use { input ->
                        part!!.outputStream().use { out ->
                            val buf = ByteArray(256 * 1024)
                            var done = 0L
                            var lastEmit = 0L
                            while (true) {
                                ensureActive()
                                val n = input.read(buf)
                                if (n < 0) break
                                out.write(buf, 0, n)
                                digest.update(buf, 0, n)
                                done += n
                                if (done - lastEmit > 512 * 1024) { lastEmit = done; _download.value = DownloadState.Downloading(done, total) }
                            }
                        }
                    }
                } finally {
                    conn.disconnect()
                }
                _download.value = DownloadState.Verifying
                val actual = UpdateLogic.hex(digest.digest())
                if (actual != expected) {
                    part!!.delete()
                    _download.value = DownloadState.Failed("Checksum mismatch: the downloaded file is corrupt or was tampered with, so it was deleted.")
                    return@launch
                }
                target.delete()
                if (!part!!.renameTo(target)) throw IOException("couldn't save ${target.name}")
                _download.value = DownloadState.Ready(target, build, expected)
            } catch (e: CancellationException) {
                part?.delete()
                _download.value = DownloadState.Idle
                throw e
            } catch (e: IOException) {
                part?.delete()
                _download.value = DownloadState.Failed("Download failed: ${e.message ?: e.javaClass.simpleName}")
            }
        }
    }

    fun cancelDownload() { downloadJob?.cancel() }

    fun deleteDownload(file: File) {
        file.delete()
        _download.value = DownloadState.Idle
        _install.value = InstallState.Idle
    }

    /**
     * Hands a verified recovery zip to TWRP: asks su for root, writes
     * /cache/recovery/openrecoveryscript (or /data/cache/... on devices without a cache
     * partition) with "install <zip>", then reboots to recovery. TWRP installs the zip on
     * boot and stays on its result screen. Needs TWRP (stock or Lineage recovery ignore ORS).
     */
    fun installWithTwrp(context: Context, ready: DownloadState.Ready) {
        if (installJob?.isActive == true) return
        val appContext = context.applicationContext
        val prefs = appContext.getSharedPreferences("updates", Context.MODE_PRIVATE)
        installJob = scope.launch {
            if (Root.findSu() == null) {
                _install.value = InstallState.NeedsRoot("This device has no su binary, so the updater can't hand the zip to TWRP.")
                return@launch
            }
            _install.value = InstallState.Working("Requesting root access (${Root.providerName()})…")
            if (!Root.isGranted()) {
                _install.value = InstallState.NeedsRoot("Root access was denied or not answered. Settings needs root to write TWRP's OpenRecoveryScript.")
                return@launch
            }
            _install.value = InstallState.Working("Verifying the download again…")
            if (sha256(ready.file) != ready.sha256) {
                _install.value = InstallState.Failed("The downloaded file no longer matches its checksum. Delete it and download again.")
                return@launch
            }
            var file = ready.file
            if (!isOnSdCard(file) && sdCardDir(appContext) != null) {
                _install.value = InstallState.Working("Moving the update to the microSD card…")
                file = moveToSdCard(appContext, file, ready.sha256)
                if (file != ready.file) _download.value = ready.copy(file = file)
            }
            if (OpenRecovery.needsDataDecryption(file.absolutePath) && dataEncrypted) {
                _install.value = InstallState.Failed(
                    if (sdCardDir(appContext) == null)
                        "Insert a microSD card and try again. This phone's storage is encrypted and TWRP can't read it, so the update has to be on the microSD card."
                    else
                        "Couldn't move the update to the microSD card (is it full?). TWRP can't read this phone's encrypted storage. Free some space on the card and try again."
                )
                return@launch
            }
            _install.value = InstallState.Working("Writing OpenRecoveryScript and rebooting to TWRP…")
            prefs.edit().putString("pending_build", ready.build.buildNumber).putString("pending_from", installedBuild).commit()
            val zip = OpenRecovery.recoveryPath(file.absolutePath)
            val r = Root.run(OpenRecovery.rootScript(zip, zipAndroidPath = file.absolutePath))
            Log.i(TAG, "ORS exit ${r.exitCode}: ${r.output}")
            // On success the device is rebooting; we only get here to report a failure.
            if (r.exitCode == 6 && r.output.contains("ORS_OK")) {
                // Script written, but the system wouldn't reboot. TWRP still picks it up.
                _install.value = InstallState.Failed(
                    "The install is queued, but the system refused to reboot to recovery. " +
                        "Power off, then hold Volume Up + Power to start TWRP; it will install the update automatically."
                )
            } else if (!r.ok || !r.output.contains("ORS_OK")) {
                prefs.edit().remove("pending_build").remove("pending_from").apply()
                _install.value = InstallState.Failed("Couldn't prepare TWRP (exit ${r.exitCode}): ${r.output.lines().lastOrNull { it.isNotBlank() } ?: "no output"}")
            }
        }
    }

    fun dismissInstallError() { _install.value = InstallState.Idle }

    private fun sha256(file: File): String {
        val md = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buf = ByteArray(256 * 1024)
            while (true) { val n = input.read(buf); if (n < 0) break; md.update(buf, 0, n) }
        }
        return UpdateLogic.hex(md.digest())
    }
}
