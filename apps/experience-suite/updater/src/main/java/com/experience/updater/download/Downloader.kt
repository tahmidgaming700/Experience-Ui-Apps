package com.experience.updater.download

import android.content.Context
import android.util.Log
import com.experience.updater.Prefs
import com.experience.updater.logic.OsBuild
import com.experience.updater.logic.toHex
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import org.json.JSONObject
import java.io.FileOutputStream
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

    /** Downloads (or resumes) [build]; [progress] gets (done, total). Returns the verified file. */
    suspend fun download(context: Context, build: OsBuild, progress: (Long, Long) -> Unit, verifying: () -> Unit): Saved {
        existing(context, build)?.let { saved ->
            verifying()
            if (runCatching { sha256(context, saved) }.getOrNull() == build.sha256) return saved
            Log.w(TAG, "recorded download no longer matches its SHA-256: deleting it")
            delete(context, saved)
        }
        val prefs = Prefs(context)
        val rec = prefs.download
        var target: SaveTarget? = null
        if (rec != null) {
            val old = Storage.restore(context, rec.optString("id"))
            if (rec.optString("sha256") == build.sha256 && !rec.optBoolean("ready")) {
                target = old
            } else {
                // Another build's file (partial or verified), or this build's file that failed the
                // checks above: one update zip on the card at a time.
                old?.let { runCatching { it.delete() } }
                prefs.download = null
            }
        }
        if (target == null) {
            target = Storage.create(context, targetName(build))
            prefs.download = JSONObject().put("sha256", build.sha256).put("build", build.buildNumber).put("id", target.id).put("ready", false)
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
                    progress(done, total)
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
                                if (done - lastEmit >= 1L shl 20) { lastEmit = done; progress(done, total) }
                            }
                            // Onto the card before the file is checked and published.
                            out.flush()
                            (out as? FileOutputStream)?.fd?.sync()
                        }
                    }
                    progress(done, total)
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
}
