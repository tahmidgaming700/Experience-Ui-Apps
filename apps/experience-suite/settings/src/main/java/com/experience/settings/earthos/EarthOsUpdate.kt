package com.experience.settings.earthos

import android.content.Context
import android.os.Build
import android.util.Log
import com.experience.design.system.SystemInfo
import com.experience.settings.update.Root
import com.experience.settings.update.Updater
import com.experience.updater.download.Segmenter
import com.experience.updater.logic.CheckResult
import com.experience.updater.logic.Channels
import com.experience.updater.logic.Installed
import com.experience.updater.logic.ManifestException
import com.experience.updater.logic.Manifests
import com.experience.updater.logic.Offer
import com.experience.updater.logic.OsBuild
import com.experience.updater.logic.RecoveryPaths
import com.experience.updater.logic.Selection
import com.experience.updater.logic.Source
import com.experience.updater.logic.toHex
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import java.io.File
import java.io.FilterInputStream
import java.io.IOException
import java.io.InputStream
import java.io.RandomAccessFile
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

sealed interface EarthCheckState {
    data object Idle : EarthCheckState
    data object Checking : EarthCheckState
    data class Done(val result: CheckResult, val checkedAt: Long) : EarthCheckState
}

sealed interface EarthDownloadState {
    data object Idle : EarthDownloadState
    /** [connections] > 1 while the aria2c-style multi-connection (segmented) download runs. */
    data class Downloading(val done: Long, val total: Long, val connections: Int) : EarthDownloadState
    data object Verifying : EarthDownloadState
    data class Ready(val file: File, val build: OsBuild) : EarthDownloadState
    data class Failed(val message: String) : EarthDownloadState
}

sealed interface EarthInstallState {
    data object Idle : EarthInstallState
    data class Working(val step: String) : EarthInstallState
    data class NeedsRoot(val reason: String) : EarthInstallState
    /** OpenRecoveryScript written but the system did not restart: the next recovery boot installs it. */
    data class Queued(val message: String) : EarthInstallState
    data class Failed(val message: String) : EarthInstallState
}

/**
 * The "EarthOS Update" section of EarthOS Settings: the same OTA flow the standalone EarthOS
 * Updater app runs, driven entirely through the shared :updater-core ([Manifests], [Selection],
 * [Offer]/[OsBuild], [RecoveryPaths] and the segmented [Segmenter]) rather than a second copy of
 * the logic. It reads the owner's Pixel Experience manifest (pixel-experience-jkm-lx2.json, schema
 * 2), classifies the offer against the running system, downloads the recovery zip with several
 * connections, verifies its SHA-256, and — with root — writes the recovery's install command and
 * restarts into recovery. It never flashes a partition itself; the recovery (and its signature
 * check) does the install. boot_tested=false.
 *
 * App-wide scope so a download survives leaving the screen. Privileged access reuses Settings' own
 * [Root] (phh-su); storage reuses Settings' [Updater.downloadsDir] (the microSD card when present,
 * which the JKM-LX2's recovery can read — internal storage is encrypted).
 */
object EarthOsUpdate {
    private const val TAG = "EarthOsUpdate"
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var checkJob: Job? = null
    private var downloadJob: Job? = null
    private var installJob: Job? = null

    private val _check = MutableStateFlow<EarthCheckState>(EarthCheckState.Idle)
    val check: StateFlow<EarthCheckState> = _check
    private val _download = MutableStateFlow<EarthDownloadState>(EarthDownloadState.Idle)
    val download: StateFlow<EarthDownloadState> = _download
    private val _install = MutableStateFlow<EarthInstallState>(EarthInstallState.Idle)
    val install: StateFlow<EarthInstallState> = _install

    /** How many parallel connections a large download may use (the shared engine caps by size). */
    const val MAX_SEGMENTS = Segmenter.DEFAULT_SEGMENTS

    /** The running system as the shared [Selection] sees it. */
    fun installed(): Installed = Installed(
        sdk = Build.VERSION.SDK_INT,
        isExperienceUi = SystemInfo.prop("ro.experience.version").isNotBlank(),
        buildNumber = SystemInfo.prop("ro.experience.build.number").ifBlank { null },
        systemDateUtc = SystemInfo.prop("ro.system.build.date.utc").toLongOrNull()
            ?: SystemInfo.prop("ro.build.date.utc").toLongOrNull()
            ?: (Build.TIME / 1000).takeIf { it > 0 } ?: 0L,
    )

    /** The Pixel Experience manifest URL for this device (the owner's main ROM reads this one). */
    fun manifestUrl(): String = Manifests.url(Source.PixelExperience, installed().sdk)
    fun manifestName(): String = Manifests.PE_MANIFEST

    /**
     * Which recovery the running build ships, so the root install writes the right queue file:
     * Harmony Recovery on EarthOS/Harmony, otherwise the legacy ExperienceTWRP OpenRecoveryScript.
     * Same rule as the updater's DeviceInfo.recoveryKindFor.
     */
    fun recoveryKind(): RecoveryPaths.Kind =
        if (SystemInfo.prop("ro.harmony.manufacturer").trim().equals("Harmony", ignoreCase = true) ||
            SystemInfo.prop("ro.harmony.recovery").trim() == "1"
        ) RecoveryPaths.Kind.HARMONY else RecoveryPaths.Kind.TWRP

    fun check(beta: Boolean) {
        checkJob?.cancel()
        _check.value = EarthCheckState.Checking
        val channel = Channels.of(beta)
        checkJob = scope.launch {
            val result = try {
                val device = installed()
                val url = Manifests.url(Source.PixelExperience, device.sdk)
                Log.i(TAG, "manifest $url (channel $channel)")
                val manifest = Manifests.parse(fetch(url), Source.PixelExperience)
                Selection.evaluate(manifest, channel, device)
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
            _check.value = EarthCheckState.Done(result, System.currentTimeMillis())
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

    /** A safe file name for [build]'s zip on the card ("<build number>-<asset name>"). */
    fun targetName(build: OsBuild): String {
        val safe = Regex("[^A-Za-z0-9._-]")
        val number = build.buildNumber.replace(safe, "_").trim('.', '_').ifEmpty { "build" }
        val file = build.fileName.replace(safe, "_").ifEmpty { "update.zip" }
        return if (file.startsWith("$number-")) file else "$number-$file"
    }

    fun startDownload(context: Context, build: OsBuild) {
        if (downloadJob?.isActive == true) return
        val appContext = context.applicationContext
        _install.value = EarthInstallState.Idle
        downloadJob = scope.launch {
            val dir = Updater.downloadsDir(appContext)
            val target = File(dir, targetName(build))
            try {
                // Reuse a previously verified download of the same build.
                if (target.isFile && build.size > 0 && target.length() == build.size && sha256(target) == build.sha256) {
                    _download.value = EarthDownloadState.Ready(target, build); return@launch
                }
                _download.value = EarthDownloadState.Downloading(0, build.size, 1)
                // Multi-connection (segmented) download when the file is big enough and the server
                // serves byte ranges; otherwise a single stream — the shared engine's own policy.
                val segmented = build.size > 0 && Segmenter.shouldSegment(build.size, MAX_SEGMENTS) &&
                    runCatching { downloadSegmented(build, target) }.getOrElse {
                        if (it is CancellationException) throw it
                        Log.w(TAG, "segmented download failed (${it.message}); single stream"); false
                    }
                if (!segmented) downloadSingle(build, target)

                _download.value = EarthDownloadState.Verifying
                val actual = sha256(target)
                if ((build.size > 0 && target.length() != build.size) || actual != build.sha256) {
                    target.delete()
                    _download.value = EarthDownloadState.Failed(
                        "Checksum mismatch: the downloaded file is corrupt or was tampered with, so it was deleted. Try again.",
                    )
                    return@launch
                }
                _download.value = EarthDownloadState.Ready(target, build)
            } catch (e: CancellationException) {
                _download.value = EarthDownloadState.Idle
                throw e
            } catch (e: IOException) {
                _download.value = EarthDownloadState.Failed("Download failed: ${e.message ?: e.javaClass.simpleName}")
            }
        }
    }

    /** aria2c-style multi-connection download via the shared [Segmenter]; false when ranges aren't served. */
    private suspend fun downloadSegmented(build: OsBuild, target: File): Boolean {
        val probe = runCatching { probeRanges(build.url) }.getOrNull() ?: return false
        if (!probe.first) return false
        if (probe.second > 0 && probe.second != build.size) return false
        val segments = Segmenter.plan(build.size, MAX_SEGMENTS)
        if (segments.size <= 1) return false
        target.parentFile?.mkdirs()
        RandomAccessFile(target, "rw").use { raf -> raf.setLength(build.size) }
        val done = LongArray(segments.size)
        val sink = object : Segmenter.RandomAccessSink {
            private val raf = RandomAccessFile(target, "rw")
            private val lock = Any()
            override fun writeAt(position: Long, buf: ByteArray, off: Int, len: Int) {
                synchronized(lock) { raf.seek(position); raf.write(buf, off, len) }
            }
            override fun sync() { runCatching { raf.fd.sync() } }
            override fun close() { runCatching { raf.close() } }
        }
        try {
            Segmenter.fetch(
                segments,
                fetcher = { start, end -> openRange(build.url, start, end) },
                sink = sink,
                done = done,
                onProgress = { total -> _download.value = EarthDownloadState.Downloading(total, build.size, segments.size) },
            )
        } finally {
            runCatching { sink.close() }
        }
        return true
    }

    /** Single-stream download of [build] into [target]. */
    private suspend fun downloadSingle(build: OsBuild, target: File) {
        target.parentFile?.mkdirs()
        val conn = (URL(build.url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 20_000; readTimeout = 60_000; instanceFollowRedirects = true
        }
        try {
            if (conn.responseCode !in 200..299) throw IOException("HTTP ${conn.responseCode}")
            val total = if (build.size > 0) build.size else conn.contentLengthLong.coerceAtLeast(0)
            var done = 0L
            var lastEmit = 0L
            conn.inputStream.use { input ->
                target.outputStream().use { out ->
                    val buf = ByteArray(256 * 1024)
                    while (true) {
                        currentCoroutineContext().ensureActive()
                        val n = input.read(buf)
                        if (n < 0) break
                        out.write(buf, 0, n)
                        done += n
                        if (done - lastEmit >= 1L shl 20) {
                            lastEmit = done
                            _download.value = EarthDownloadState.Downloading(done, total, 1)
                        }
                    }
                    out.flush()
                }
            }
            _download.value = EarthDownloadState.Downloading(done, total, 1)
        } finally {
            conn.disconnect()
        }
    }

    /** Asks the server (1-byte Range GET) whether it serves ranges, and the total size. */
    private fun probeRanges(url: String): Pair<Boolean, Long> {
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 20_000; readTimeout = 60_000; instanceFollowRedirects = true
            setRequestProperty("Range", "bytes=0-0")
        }
        try {
            return when (val code = conn.responseCode) {
                206 -> true to (conn.getHeaderField("Content-Range")?.substringAfterLast('/')?.trim()?.toLongOrNull() ?: -1L)
                in 200..299 -> false to conn.contentLengthLong
                else -> throw IOException("HTTP $code")
            }
        } finally {
            conn.disconnect()
        }
    }

    /** Opens the inclusive byte range [start]-[end] of [url]; the stream closes its connection. */
    private fun openRange(url: String, start: Long, end: Long): InputStream {
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 20_000; readTimeout = 60_000; instanceFollowRedirects = true
            setRequestProperty("Range", "bytes=$start-$end")
        }
        val code = try { conn.responseCode } catch (e: IOException) { conn.disconnect(); throw e }
        if (code != 206) { conn.disconnect(); throw IOException("expected HTTP 206 for a range request, got $code") }
        return object : FilterInputStream(conn.inputStream) {
            override fun close() { runCatching { super.close() }; conn.disconnect() }
        }
    }

    fun cancelDownload() { downloadJob?.cancel() }

    fun deleteDownload(file: File) {
        file.delete()
        _download.value = EarthDownloadState.Idle
        _install.value = EarthInstallState.Idle
    }

    /**
     * "Install now" (root): re-verifies the zip, writes the recovery's install command through the
     * shared [RecoveryPaths] (OpenRecoveryScript for TWRP, /cache/recovery/command for Harmony
     * Recovery) and restarts into recovery. The script never wipes; an erase step stays the user's.
     */
    fun installWithRecovery(context: Context, ready: EarthDownloadState.Ready) {
        if (installJob?.isActive == true) return
        val appContext = context.applicationContext
        installJob = scope.launch {
            if (Root.findSu() == null) {
                _install.value = EarthInstallState.NeedsRoot("This device has no su binary, so Settings can't hand the zip to the recovery.")
                return@launch
            }
            if (!RecoveryPaths.readableByRecovery(ready.file.absolutePath)) {
                _install.value = EarthInstallState.Failed(
                    "The update isn't on the microSD card, so the recovery can't read it (this phone's storage is encrypted). Insert a microSD card and download again.",
                )
                return@launch
            }
            _install.value = EarthInstallState.Working("Requesting root access (${Root.providerName()})…")
            if (!Root.isGranted()) {
                _install.value = EarthInstallState.NeedsRoot("Root access was denied or not answered. Settings needs root to write the recovery's install command.")
                return@launch
            }
            _install.value = EarthInstallState.Working("Verifying the download again…")
            if (sha256(ready.file) != ready.build.sha256) {
                _install.value = EarthInstallState.Failed("The downloaded file no longer matches its checksum. Delete it and download again.")
                return@launch
            }
            _install.value = EarthInstallState.Working("Writing the install command and restarting into recovery…")
            val kind = recoveryKind()
            val ok = RecoveryPaths.okMarker(kind)
            val script = RecoveryPaths.rootScriptFor(kind, RecoveryPaths.recoveryPath(ready.file.absolutePath), zipAndroidPath = ready.file.absolutePath)
            val r = Root.run(script)
            Log.i(TAG, "recovery queue exit ${r.exitCode}: ${r.output}")
            _install.value = when {
                r.exitCode == 6 && r.output.contains(ok) -> EarthInstallState.Queued(
                    "The install is queued, but the system refused to restart into recovery. Turn the phone off, then hold Power + Volume Up: " +
                        "the recovery installs the update by itself.",
                )
                !r.ok || !r.output.contains(ok) -> EarthInstallState.Failed(
                    "Couldn't prepare the recovery (exit ${r.exitCode}): ${r.output.lines().lastOrNull { it.isNotBlank() } ?: "no output"}",
                )
                else -> EarthInstallState.Working("Restarting into recovery…")
            }
        }
    }

    fun dismissInstall() { _install.value = EarthInstallState.Idle }

    private fun sha256(file: File): String {
        val md = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buf = ByteArray(256 * 1024)
            while (true) { val n = input.read(buf); if (n < 0) break; md.update(buf, 0, n) }
        }
        return md.digest().toHex()
    }
}
