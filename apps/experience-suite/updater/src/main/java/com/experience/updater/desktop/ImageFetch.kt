package com.experience.updater.desktop

import com.experience.updater.download.Downloader
import com.experience.updater.download.SaveTarget
import com.experience.updater.download.VerificationException
import com.experience.updater.logic.toHex
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * Downloads a Desktop OS image (one ISO, or its parts joined in order) into one [SaveTarget] with
 * resume, and checks it against SHA256SUMS. Android-free apart from [SaveTarget]; unit-tested
 * against a local HTTP server.
 *
 * Resume: the bytes already in the target are kept; the download continues in the file that
 * holds the next byte, from the right offset (HTTP Range, [Downloader.continuesAt]). A server that
 * ignores the range sends that file from its start: the bytes already there are skipped.
 */
object ImageFetch {
    /** Where byte [offset] of the joined image is: the file index and the offset in that file. */
    data class Position(val file: Int, val offsetInFile: Long)

    /** Null when [offset] is at (or past) the end of the image. Pure. */
    fun position(sizes: List<Long>, offset: Long): Position? {
        var start = 0L
        sizes.forEachIndexed { i, size ->
            if (offset < start + size) return Position(i, offset - start)
            start += size
        }
        return null
    }

    fun interface Opener {
        fun open(url: String, from: Long): HttpURLConnection
    }

    val DEFAULT_OPENER = Opener { url, from ->
        (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 20_000; readTimeout = 60_000
            instanceFollowRedirects = true
            setRequestProperty("User-Agent", DesktopModel.USER_AGENT)
            if (from > 0) setRequestProperty("Range", "bytes=$from-")
        }
    }

    /**
     * Brings [target] to the full image. [progress] gets (done, total). Throws IOException on
     * network trouble (the bytes so far stay for a resume).
     */
    suspend fun download(image: DesktopImage, target: SaveTarget, opener: Opener = DEFAULT_OPENER, progress: (Long, Long) -> Unit) {
        val sizes = image.files.map { it.size }
        val total = image.size
        var done = Downloader.resumeOffset(runCatching { target.length() }.getOrDefault(0L), total)
        if (done == 0L) target.reset()
        progress(done, total)
        while (true) {
            val pos = position(sizes, done) ?: break
            val file = image.files[pos.file]
            val conn = opener.open(file.url, pos.offsetInFile)
            try {
                val code = conn.responseCode
                if (code !in 200..299) throw IOException("HTTP $code for ${file.name}")
                var skip = 0L
                if (!Downloader.continuesAt(code, conn.getHeaderField("Content-Range"), pos.offsetInFile)) {
                    if (code != 200) throw IOException("the server answered HTTP $code with an unexpected range for ${file.name}")
                    skip = pos.offsetInFile // the whole file again: skip what is already there
                }
                val left = file.size - pos.offsetInFile
                var got = 0L
                conn.inputStream.use { input ->
                    if (skip > 0) skipFully(input, skip)
                    target.openAppend().use { out ->
                        val buf = ByteArray(256 * 1024)
                        var lastEmit = 0L
                        while (got < left) {
                            currentCoroutineContext().ensureActive()
                            val n = input.read(buf, 0, minOf(buf.size.toLong(), left - got).toInt())
                            if (n < 0) break
                            out.write(buf, 0, n)
                            got += n
                            done += n
                            if (done - lastEmit >= 1L shl 20) { lastEmit = done; progress(done, total) }
                        }
                        out.flush()
                        (out as? java.io.FileOutputStream)?.fd?.sync()
                    }
                }
                progress(done, total)
                if (got < left) throw IOException("the connection closed early in ${file.name}")
            } finally {
                conn.disconnect()
            }
        }
        val length = target.length()
        if (length != total) {
            target.delete()
            throw VerificationException("The download has $length bytes, the release says $total. It was deleted; download it again.")
        }
    }

    private suspend fun skipFully(input: InputStream, n: Long) {
        var left = n
        val buf = ByteArray(256 * 1024)
        while (left > 0) {
            currentCoroutineContext().ensureActive()
            val r = input.read(buf, 0, minOf(buf.size.toLong(), left).toInt())
            if (r < 0) throw IOException("the connection closed early")
            left -= r
        }
    }

    /** SHA-256 of the whole stream and of each file's bytes in it (file boundaries from [sizes]). */
    data class Hashes(val whole: String, val files: List<String>)

    suspend fun hash(input: InputStream, sizes: List<Long>, progress: (Long) -> Unit = {}): Hashes {
        val whole = MessageDigest.getInstance("SHA-256")
        val parts = mutableListOf<String>()
        var part = MessageDigest.getInstance("SHA-256")
        var index = 0
        var inPart = 0L
        var read = 0L
        val buf = ByteArray(256 * 1024)
        var lastEmit = 0L
        while (true) {
            currentCoroutineContext().ensureActive()
            val n = input.read(buf)
            if (n < 0) break
            whole.update(buf, 0, n)
            var off = 0
            while (off < n) {
                val room = (sizes.getOrElse(index) { Long.MAX_VALUE } - inPart)
                val take = minOf(room, (n - off).toLong()).toInt()
                part.update(buf, off, take)
                off += take
                inPart += take
                if (index < sizes.size && inPart == sizes[index]) {
                    parts += part.digest().toHex()
                    part = MessageDigest.getInstance("SHA-256")
                    index++
                    inPart = 0
                }
            }
            read += n
            if (read - lastEmit >= 8L shl 20) { lastEmit = read; progress(read) }
        }
        progress(read)
        return Hashes(whole.digest().toHex(), parts)
    }

    /**
     * Null when [hashes] match [expected] for [image]; else what does not match. The ISO's own
     * checksum is required when SHA256SUMS has it, and so is every part's that it has.
     */
    fun mismatch(image: DesktopImage, expected: ExpectedHashes, hashes: Hashes): String? {
        if (!expected.covers(image)) return "SHA256SUMS of the release has no checksum for ${image.isoName}"
        expected.iso?.let { if (it != hashes.whole) return image.isoName }
        image.files.forEachIndexed { i, f ->
            val want = expected.parts[f.name] ?: return@forEachIndexed
            if (hashes.files.getOrNull(i) != want) return f.name
        }
        return null
    }
}
