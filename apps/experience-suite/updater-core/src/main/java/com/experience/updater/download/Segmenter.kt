package com.experience.updater.download

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import java.io.Closeable
import java.io.IOException
import java.io.InputStream
import java.util.concurrent.atomic.AtomicLong

/**
 * Multi-connection (segmented, parallel) HTTP Range download - an aria2c-style fast download of
 * the ~1.37 GB ROM / delta zips, to replace a single stream when the server supports byte ranges.
 *
 * This object is pure and has no Android dependencies so it can be unit-tested directly: it splits
 * the byte range into contiguous segments, downloads them concurrently through a [RangeFetcher],
 * and writes each segment's bytes at its own offset into a [RandomAccessSink] (the final file), so
 * the result is byte-identical to a single-stream download - there is no separate concatenation
 * step and no second full-size temp file (the microSD card holds only ~1.5 GB free, so a
 * part-files-then-concatenate design would not fit a 1.37 GB image).
 *
 * Resumable: per-segment progress is kept in the caller's [LongArray], persisted between runs, so a
 * dropped or paused download re-requests only each segment's remaining range (never from zero). A
 * segment whose stream ends early (a dropped connection) is retried from where it stopped.
 *
 * The final SHA-256 verification is unchanged and done by the caller reading the finished file back
 * (the segmented path writes out of order, so it cannot hash on the fly; the read-back hash is the
 * authoritative check either way).
 */
object Segmenter {
    /** Default number of parallel connections for a large file. */
    const val DEFAULT_SEGMENTS = 8

    /**
     * Don't segment below this: tiny deltas stream fine in one connection, and very small segments
     * add request overhead without helping. A file is split only when it yields at least 2 segments
     * of this size.
     */
    const val MIN_SEGMENT_BYTES = 8L shl 20 // 8 MiB

    /** How many times a single segment's connection may drop before the whole download fails. */
    const val MAX_ATTEMPTS_PER_SEGMENT = 6

    /** A contiguous half-open-as-inclusive byte range of the file, downloaded by one connection. */
    data class Segment(val index: Int, val start: Long, val endInclusive: Long) {
        val size: Long get() = endInclusive - start + 1
    }

    /**
     * Splits `[0, total)` into at most [maxSegments] contiguous segments, each at least
     * [MIN_SEGMENT_BYTES] (the last may be larger by the remainder). Returns one whole-file segment
     * when the file is too small to split or [maxSegments] <= 1, and an empty list when [total] <= 0.
     */
    fun plan(total: Long, maxSegments: Int = DEFAULT_SEGMENTS): List<Segment> {
        if (total <= 0) return emptyList()
        val cap = maxSegments.coerceAtLeast(1)
        val bySize = (total / MIN_SEGMENT_BYTES).toInt().coerceAtLeast(1)
        val n = minOf(cap, bySize)
        if (n <= 1) return listOf(Segment(0, 0, total - 1))
        val base = total / n
        val rem = (total % n).toInt()
        val out = ArrayList<Segment>(n)
        var start = 0L
        for (i in 0 until n) {
            val len = base + if (i < rem) 1L else 0L
            out += Segment(i, start, start + len - 1)
            start += len
        }
        return out
    }

    /** Whether [total] is worth downloading with more than one connection. */
    fun shouldSegment(total: Long, maxSegments: Int = DEFAULT_SEGMENTS): Boolean =
        plan(total, maxSegments).size > 1

    /** Opens a byte stream for the inclusive range `[start, endInclusive]` of the file. */
    fun interface RangeFetcher {
        fun open(start: Long, endInclusive: Long): InputStream
    }

    /** The final file, written at arbitrary offsets by several connections at once. */
    interface RandomAccessSink : Closeable {
        /** Writes [len] bytes from [buf] (at [off]) starting at file offset [position]. */
        fun writeAt(position: Long, buf: ByteArray, off: Int, len: Int)

        /** Flushes written bytes to stable storage (called once, after all segments finish). */
        fun sync() {}
    }

    /**
     * Downloads every segment whose [done] count is below its size, concurrently, writing bytes at
     * their file offsets through [sink]. [done] (indexed by [Segment.index]) is updated in place as
     * bytes land, so persisting it between runs resumes each segment where it stopped. [onProgress]
     * gets the running total of bytes done (across all segments). Throws on cancellation or when a
     * segment cannot be completed after [maxAttemptsPerSegment] dropped connections.
     */
    suspend fun fetch(
        segments: List<Segment>,
        fetcher: RangeFetcher,
        sink: RandomAccessSink,
        done: LongArray,
        onProgress: (Long) -> Unit,
        maxAttemptsPerSegment: Int = MAX_ATTEMPTS_PER_SEGMENT,
        bufferSize: Int = 256 * 1024,
    ) {
        require(done.size == segments.size) { "done[] must have one entry per segment" }
        val total = AtomicLong(done.sum())
        onProgress(total.get())
        coroutineScope {
            for (seg in segments) {
                launch {
                    val buf = ByteArray(bufferSize)
                    var attempts = 0
                    while (done[seg.index] < seg.size) {
                        currentCoroutineContext().ensureActive()
                        val from = seg.start + done[seg.index]
                        try {
                            fetcher.open(from, seg.endInclusive).use { input ->
                                while (done[seg.index] < seg.size) {
                                    currentCoroutineContext().ensureActive()
                                    val want = minOf(buf.size.toLong(), seg.size - done[seg.index]).toInt()
                                    val n = input.read(buf, 0, want)
                                    if (n < 0) break // connection ended before the segment was complete
                                    sink.writeAt(seg.start + done[seg.index], buf, 0, n)
                                    done[seg.index] += n
                                    onProgress(total.addAndGet(n.toLong()))
                                }
                            }
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: IOException) {
                            if (++attempts >= maxAttemptsPerSegment) {
                                throw IOException("segment ${seg.index} failed after $attempts attempts: ${e.message}", e)
                            }
                            continue
                        }
                        if (done[seg.index] < seg.size && ++attempts >= maxAttemptsPerSegment) {
                            throw IOException("segment ${seg.index} did not complete after $attempts attempts")
                        }
                    }
                }
            }
        }
        sink.sync()
    }
}
