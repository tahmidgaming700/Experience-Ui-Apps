package com.experience.updater.download

import android.content.Context
import android.util.Log
import com.experience.updater.Prefs
import com.experience.updater.logic.OsBuild
import com.experience.updater.logic.toHex
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import org.json.JSONArray
import org.json.JSONObject
import java.io.FileOutputStream
import java.io.FilterInputStream
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

class VerificationException(message: String) : IOException(message)

/**
 * Downloads a build's zip to the microSD card with resume: the partial file is kept (MediaStore
 * item still pending, or <name>.part) and recorded in [Prefs.download]; the next attempt hashes
 * what is there and asks the server for the rest (HTTP Range). The finished file must match the
 * manifest's size and SHA-256, otherwise it is deleted.
 *
 * One update zip on the card at a time: starting the download of another build deletes the file
 * of the previous one (partial or verified), so the card never collects stale 1+ GB zips the app
 * no longer knows about. The file is named [targetName] (build number + release asset name):
 * release assets keep one name across builds, and the recovery's file list must tell them apart.
 *
 * "Verified" means the file as stored: after the last byte the file is synced, and the whole file
 * is read back and hashed before it is shown as verified (Android may serve that read from its
 * page cache; an app cannot drop it). A verified file found after the app restarted is read back
 * again ([DownloadController.restore]) before it is shown.
 *
 * Downloading does not record the build as being installed: that happens when the user starts the
 * install ([com.experience.updater.UpdaterModel.markInstalling], or the root install).
 */
object Downloader {
    private const val TAG = "ExperienceUpdater"

    /** Pure: the byte offset to resume from, given what is on the card and the expected size. */
    fun resumeOffset(existing: Long, expectedSize: Long): Long = when {
        existing <= 0 -> 0
        expectedSize > 0 && existing > expectedSize -> 0
        else -> existing
    }

    /**
     * Pure: whether a response to a Range request from [offset] continues the file. A 206 must
     * start at [offset] ("bytes <offset>-<end>/<total>"); a 200 is the whole file again.
     */
    fun continuesAt(code: Int, contentRange: String?, offset: Long): Boolean {
        if (offset == 0L) return true
        if (code != 206) return false
        val start = contentRange?.trim()?.removePrefix("bytes")?.trim()?.substringBefore('-')?.toLongOrNull()
        return start == offset
    }

    /** Pure: the file name on the card, "<build number>-<release asset name>" (unsafe characters as '_'). */
    fun targetName(build: OsBuild): String {
        val safe = Regex("[^A-Za-z0-9._-]")
        val number = build.buildNumber.replace(safe, "_").trim('.', '_').ifEmpty { "build" }
        val file = build.fileName.replace(safe, "_").ifEmpty { "update.zip" }
        return if (file.startsWith("$number-")) file else "$number-$file"
    }

    /**
     * The download of [build] recorded as verified and still on the card with the right size, or
     * null. A recorded file that is gone is forgotten; one with the wrong size is deleted (so a new
     * download does not end up beside it as "<name> (1).zip"). Without a card nothing is changed.
     */
    fun existing(context: Context, build: OsBuild): Saved? {
        val prefs = Prefs(context)
        val rec = prefs.download ?: return null
        if (rec.optString("sha256") != build.sha256 || !rec.optBoolean("ready")) return null
        if (!Storage.hasSdCard(context)) return null
        val t = Storage.restore(context, rec.optString("id"))
        if (t == null) {
            prefs.download = null
            return null
        }
        val length = runCatching { t.length() }.getOrDefault(-1L)
        if (length < 0) return null // unreadable right now: leave it
        if (build.size > 0 && length != build.size) {
            Log.w(TAG, "verified download has $length bytes, expected ${build.size}: deleting it")
            runCatching { t.delete() }
            prefs.download = null
            return null
        }
        return Saved(rec.optString("id"), rec.optString("name"), rec.optString("path"))
    }

    /** How many parallel connections a large download uses (aria2c-style), capped by size. */
    const val MAX_SEGMENTS = Segmenter.DEFAULT_SEGMENTS

    /**
     * Downloads (or resumes) [build]; [progress] gets (done, total, connections). Returns the
     * verified file. A large file whose server supports byte ranges is fetched with several
     * connections at once ([downloadSegmented]); anything else, or any range problem, uses the
     * single-stream path below.
     */
    suspend fun download(context: Context, build: OsBuild, progress: (Long, Long, Int) -> Unit, verifying: () -> Unit): Saved {
        existing(context, build)?.let { saved ->
            verifying()
            if (runCatching { sha256(context, saved) }.getOrNull() == build.sha256) return saved
            Log.w(TAG, "recorded download no longer matches its SHA-256: deleting it")
            delete(context, saved)
        }
        val prefs = Prefs(context)
        val target = openTarget(context, prefs, build)

        // Multi-connection download first when the file is big enough to split. On success it
        // returns the verified file; it returns null (and resets) when ranges aren't supported, so
        // the proven single-stream path below runs. A mid-download error propagates as a resumable
        // failure (per-segment progress is kept, so the next attempt resumes each segment).
        if (build.size > 0 && Segmenter.shouldSegment(build.size, MAX_SEGMENTS)) {
            downloadSegmented(context, prefs, build, target, progress, verifying)?.let { return it }
        }

        val digest = MessageDigest.getInstance("SHA-256")
        var offset = resumeOffset(runCatching { target.length() }.getOrDefault(0L), build.size)
        if (offset == 0L) target.reset() else offset = hashExisting(target, offset, digest)

        if (build.size <= 0 || offset < build.size) {
            val conn = (URL(build.url).openConnection() as HttpURLConnection).apply {
                connectTimeout = 20_000; readTimeout = 60_000
                instanceFollowRedirects = true
                if (offset > 0) setRequestProperty("Range", "bytes=$offset-")
            }
            try {
                val code = conn.responseCode
                if (code == 416 && build.size > 0 && offset == build.size) {
                    // Already complete.
                } else {
                    if (code !in 200..299) throw IOException("HTTP $code")
                    if (!continuesAt(code, conn.getHeaderField("Content-Range"), offset)) {
                        Log.i(TAG, "server ignored the range (HTTP $code); restarting from 0")
                        target.reset(); digest.reset(); offset = 0
                    }
                    val total = if (build.size > 0) build.size else offset + conn.contentLengthLong.coerceAtLeast(0)
                    var done = offset
                    progress(done, total, 1)
                    conn.inputStream.use { input ->
                        target.openAppend().use { out ->
                            val buf = ByteArray(256 * 1024)
                            var lastEmit = 0L
                            while (true) {
                                currentCoroutineContext().ensureActive()
                                val n = input.read(buf)
                                if (n < 0) break
                                out.write(buf, 0, n)
                                digest.update(buf, 0, n)
                                done += n
                                if (build.size > 0 && done > build.size) throw VerificationException("The server sent more data than the manifest's size.")
                                if (done - lastEmit >= 1L shl 20) { lastEmit = done; progress(done, total, 1) }
                            }
                            // Onto the card before the file is checked and published.
                            out.flush()
                            (out as? FileOutputStream)?.fd?.sync()
                        }
                    }
                    progress(done, total, 1)
                }
            } finally {
                conn.disconnect()
            }
        }

        verifying()
        val length = target.length()
        val sha = digest.digest().toHex()
        if ((build.size > 0 && length != build.size) || sha != build.sha256) {
            target.delete()
            prefs.download = null
            throw VerificationException(
                if (build.size > 0 && length != build.size) "The download has $length bytes, the manifest says ${build.size}. It was deleted; try again."
                else "Checksum mismatch: the download is corrupt or was tampered with, so it was deleted. Try again.",
            )
        }
        // The network stream matched; now the file as stored on the card, read back in full.
        val stored = target.openRead().use { hashStream(it) }
        if (stored != build.sha256) {
            target.delete()
            prefs.download = null
            throw VerificationException(
                "The file written to the microSD card does not match the manifest's SHA-256 (the card may be failing). It was deleted; try again, or use another card.",
            )
        }
        val saved = target.finish()
        prefs.download = JSONObject().put("sha256", build.sha256).put("build", build.buildNumber).put("id", saved.id)
            .put("ready", true).put("name", saved.displayName).put("path", saved.androidPath)
        return saved
    }

    /**
     * The target to write [build] to: the recorded partial of this same build (to resume), or a
     * fresh one. A record for another build, or this build's already-verified file, is deleted
     * first - one update zip on the card at a time.
     */
    private fun openTarget(context: Context, prefs: Prefs, build: OsBuild): SaveTarget {
        val rec = prefs.download
        if (rec != null) {
            val old = Storage.restore(context, rec.optString("id"))
            if (rec.optString("sha256") == build.sha256 && !rec.optBoolean("ready")) {
                if (old != null) return old
            } else {
                old?.let { runCatching { it.delete() } }
            }
            prefs.download = null
        }
        val target = Storage.create(context, targetName(build))
        prefs.download = JSONObject().put("sha256", build.sha256).put("build", build.buildNumber).put("id", target.id).put("ready", false)
        return target
    }

    /**
     * aria2c-style multi-connection download: splits the file into segments and fetches them at
     * once, writing each at its own offset (resumable per segment via [Prefs.download]'s "seg"
     * array). Returns the verified file on success, or null when byte ranges aren't supported (the
     * caller then resets and uses the single-stream path). A mid-download IOException propagates so
     * the service shows a resumable failure with the per-segment progress kept.
     */
    private suspend fun downloadSegmented(
        context: Context,
        prefs: Prefs,
        build: OsBuild,
        target: SaveTarget,
        progress: (Long, Long, Int) -> Unit,
        verifying: () -> Unit,
    ): Saved? {
        val probe = runCatching { probeRanges(build.url) }.getOrNull() ?: return fallBack(target, prefs, build)
        if (!probe.acceptsRanges) return fallBack(target, prefs, build)
        if (probe.total > 0 && probe.total != build.size) return fallBack(target, prefs, build)

        val segments = Segmenter.plan(build.size, MAX_SEGMENTS)
        if (segments.size <= 1) return fallBack(target, prefs, build)

        val done = LongArray(segments.size)
        val rec = prefs.download
        val seg = if (rec != null && rec.optString("sha256") == build.sha256 && !rec.optBoolean("ready")) rec.optJSONArray("seg") else null
        if (seg != null && seg.length() == segments.size) {
            for (i in segments.indices) done[i] = seg.optLong(i, 0L).coerceIn(0L, segments[i].size)
        } else {
            target.reset()
        }

        val sink = target.openRandomAccess() ?: return fallBack(target, prefs, build)
        try {
            saveSeg(prefs, build, target, done)
            var lastPersist = 0L
            Segmenter.fetch(
                segments,
                fetcher = { start, end -> openRange(build.url, start, end) },
                sink = sink,
                done = done,
                onProgress = { total ->
                    progress(total, build.size, segments.size)
                    val now = System.nanoTime()
                    if (now - lastPersist >= 500_000_000L) { lastPersist = now; saveSeg(prefs, build, target, done) }
                },
            )
        } finally {
            runCatching { sink.close() }
        }
        saveSeg(prefs, build, target, done)

        verifying()
        return verifyAndFinish(prefs, build, target)
    }

    /** Resets the target and its record, and returns null, so [download] runs the single-stream path. */
    private fun fallBack(target: SaveTarget, prefs: Prefs, build: OsBuild): Saved? {
        runCatching { target.reset() }
        prefs.download = JSONObject().put("sha256", build.sha256).put("build", build.buildNumber).put("id", target.id).put("ready", false)
        return null
    }

    /** Records per-segment progress so a dropped/paused multi-connection download resumes each segment. */
    private fun saveSeg(prefs: Prefs, build: OsBuild, target: SaveTarget, done: LongArray) {
        val arr = JSONArray()
        for (d in done) arr.put(d)
        prefs.download = JSONObject().put("sha256", build.sha256).put("build", build.buildNumber)
            .put("id", target.id).put("ready", false).put("seg", arr)
    }

    private class RangeProbe(val acceptsRanges: Boolean, val total: Long)

    /** Asks the server (via a 1-byte Range GET) whether it serves byte ranges, and the total size. */
    private fun probeRanges(url: String): RangeProbe {
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 20_000; readTimeout = 60_000
            instanceFollowRedirects = true
            setRequestProperty("Range", "bytes=0-0")
        }
        try {
            return when (val code = conn.responseCode) {
                206 -> {
                    val total = conn.getHeaderField("Content-Range")?.substringAfterLast('/')?.trim()?.toLongOrNull() ?: -1L
                    RangeProbe(true, total)
                }
                in 200..299 -> RangeProbe(false, conn.contentLengthLong)
                else -> throw IOException("HTTP $code")
            }
        } finally {
            conn.disconnect()
        }
    }

    /** Opens the inclusive byte range [start]-[end] of [url]; the stream closes its connection. */
    private fun openRange(url: String, start: Long, end: Long): InputStream {
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 20_000; readTimeout = 60_000
            instanceFollowRedirects = true
            setRequestProperty("Range", "bytes=$start-$end")
        }
        val code = try { conn.responseCode } catch (e: IOException) { conn.disconnect(); throw e }
        if (code != 206) { conn.disconnect(); throw IOException("expected HTTP 206 for a range request, got $code") }
        if (!continuesAt(code, conn.getHeaderField("Content-Range"), start)) {
            conn.disconnect(); throw IOException("the server's range did not start at $start")
        }
        return object : FilterInputStream(conn.inputStream) {
            override fun close() { runCatching { super.close() }; conn.disconnect() }
        }
    }

    /** Verifies the finished file by reading it back (unchanged SHA-256 check) and publishes it. */
    private suspend fun verifyAndFinish(prefs: Prefs, build: OsBuild, target: SaveTarget): Saved {
        val length = target.length()
        if (build.size > 0 && length != build.size) {
            target.delete(); prefs.download = null
            throw VerificationException("The download has $length bytes, the manifest says ${build.size}. It was deleted; try again.")
        }
        val stored = target.openRead().use { hashStream(it) }
        if (stored != build.sha256) {
            target.delete(); prefs.download = null
            throw VerificationException("Checksum mismatch: the download is corrupt or was tampered with, so it was deleted. Try again.")
        }
        val saved = target.finish()
        prefs.download = JSONObject().put("sha256", build.sha256).put("build", build.buildNumber).put("id", saved.id)
            .put("ready", true).put("name", saved.displayName).put("path", saved.androidPath)
        return saved
    }

    private suspend fun hashStream(input: InputStream): String {
        val md = MessageDigest.getInstance("SHA-256")
        val buf = ByteArray(256 * 1024)
        while (true) {
            currentCoroutineContext().ensureActive()
            val n = input.read(buf)
            if (n < 0) break
            md.update(buf, 0, n)
        }
        return md.digest().toHex()
    }

    /** Feeds the first [length] bytes of [target] into [digest]; returns how many were read. */
    private suspend fun hashExisting(target: SaveTarget, length: Long, digest: MessageDigest): Long {
        var left = length
        target.openRead().use { input ->
            val buf = ByteArray(256 * 1024)
            while (left > 0) {
                currentCoroutineContext().ensureActive()
                val n = input.read(buf, 0, minOf(buf.size.toLong(), left).toInt())
                if (n < 0) break
                digest.update(buf, 0, n)
                left -= n
            }
        }
        return length - left
    }

    /** SHA-256 of a saved file, read from the card (before an automatic install, and after a restart). */
    fun sha256(context: Context, saved: Saved): String? {
        val t = Storage.restore(context, saved.id) ?: return null
        val md = MessageDigest.getInstance("SHA-256")
        t.openRead().use { input ->
            val buf = ByteArray(256 * 1024)
            while (true) { val n = input.read(buf); if (n < 0) break; md.update(buf, 0, n) }
        }
        return md.digest().toHex()
    }

    fun delete(context: Context, saved: Saved) {
        Storage.restore(context, saved.id)?.delete()
        val prefs = Prefs(context)
        if (prefs.download?.optString("id") == saved.id) prefs.download = null
    }

    // ── Altura set: download several files to the card, keeping each ───────────────────────
    // The Altura install needs its whole signed set on the card at once (installer, rootfs parts,
    // kernel, to-altura), so these do NOT use the single [Prefs.download] slot [download] reuses
    // (that keeps one update zip at a time). Each part is a fresh, verified file under its own name.

    /** Pure: a safe file name on the card for an artifact fetched from [url] (its last path segment). */
    fun artifactFileName(url: String): String {
        val safe = Regex("[^A-Za-z0-9._-]")
        val raw = url.substringBefore('?').substringAfterLast('/')
        return raw.replace(safe, "_").trim('.', '_').ifEmpty { "altura-part" }
    }

    /**
     * Downloads ONE artifact ([url], [size], [sha256]) to a fresh file [fileName] on the card and
     * returns it, verified. Unlike [download] this keeps every other file on the card (the Altura
     * set needs several at once) and never touches the single [Prefs.download] slot, so it does not
     * resume across app restarts — a guided install re-fetches on retry. The same multi-connection
     * (segmented) path as [download] is used when the server serves byte ranges, else a single
     * stream. [sha256] is null only when the manifest gave none (then only the size is checked).
     */
    suspend fun downloadArtifact(
        context: Context,
        url: String,
        size: Long,
        sha256: String?,
        fileName: String,
        progress: (Long, Long, Int) -> Unit,
        verifying: () -> Unit,
    ): Saved {
        val target = Storage.create(context, fileName)
        target.reset()
        var segmented = false
        if (size > 0 && Segmenter.shouldSegment(size, MAX_SEGMENTS)) {
            segmented = try {
                fetchArtifactSegmented(url, size, target, progress)
            } catch (e: CancellationException) {
                throw e
            } catch (e: IOException) {
                Log.w(TAG, "segmented fetch of $fileName failed (${e.message}); single stream")
                false
            }
            if (!segmented) target.reset()
        }
        if (!segmented) streamArtifact(url, size, target, progress)
        verifying()
        return verifyArtifact(target, size, sha256)
    }

    /** Multi-connection fetch of [url] into [target]; true on success, false if ranges aren't served. */
    private suspend fun fetchArtifactSegmented(url: String, size: Long, target: SaveTarget, progress: (Long, Long, Int) -> Unit): Boolean {
        val probe = probeRanges(url)
        if (!probe.acceptsRanges) return false
        if (probe.total > 0 && probe.total != size) return false
        val segments = Segmenter.plan(size, MAX_SEGMENTS)
        if (segments.size <= 1) return false
        val sink = target.openRandomAccess() ?: return false
        val done = LongArray(segments.size)
        try {
            Segmenter.fetch(
                segments,
                fetcher = { start, end -> openRange(url, start, end) },
                sink = sink,
                done = done,
                onProgress = { total -> progress(total, size, segments.size) },
            )
        } finally {
            runCatching { sink.close() }
        }
        return true
    }

    /** Single-stream fetch of [url] appended into [target]. */
    private suspend fun streamArtifact(url: String, size: Long, target: SaveTarget, progress: (Long, Long, Int) -> Unit) {
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 20_000; readTimeout = 60_000; instanceFollowRedirects = true
        }
        try {
            val code = conn.responseCode
            if (code !in 200..299) throw IOException("HTTP $code")
            val total = if (size > 0) size else conn.contentLengthLong.coerceAtLeast(0)
            var done = 0L
            progress(done, total, 1)
            conn.inputStream.use { input ->
                target.openAppend().use { out ->
                    val buf = ByteArray(256 * 1024)
                    var lastEmit = 0L
                    while (true) {
                        currentCoroutineContext().ensureActive()
                        val n = input.read(buf)
                        if (n < 0) break
                        out.write(buf, 0, n)
                        done += n
                        if (size > 0 && done > size) throw VerificationException("The server sent more data than the manifest's size.")
                        if (done - lastEmit >= 1L shl 20) { lastEmit = done; progress(done, total, 1) }
                    }
                    out.flush()
                    (out as? FileOutputStream)?.fd?.sync()
                }
            }
            progress(done, total, 1)
        } finally {
            conn.disconnect()
        }
    }

    /** Verifies [target] against [size] and [sha256] (read back from the card) and publishes it. */
    private suspend fun verifyArtifact(target: SaveTarget, size: Long, sha256: String?): Saved {
        val length = target.length()
        if (size > 0 && length != size) {
            target.delete()
            throw VerificationException("The download has $length bytes, the manifest says $size. It was deleted; try again.")
        }
        if (sha256 != null) {
            val stored = target.openRead().use { hashStream(it) }
            if (stored != sha256) {
                target.delete()
                throw VerificationException("Checksum mismatch: the download is corrupt or was tampered with, so it was deleted. Try again.")
            }
        }
        return target.finish()
    }
}
