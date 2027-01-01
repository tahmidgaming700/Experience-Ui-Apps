package com.experience.updater

import com.experience.updater.download.Segmenter
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.IOException
import java.io.InputStream
import java.util.Collections

/**
 * Unit tests for the multi-connection (segmented) downloader. They drive [Segmenter] with a fake
 * ranged source (a byte array sliced per range) and an in-memory random-access sink, so the whole
 * split/fetch/resume/fallback logic is checked without Android or the network:
 *  - splitting then writing every segment reconstructs the original bytes exactly;
 *  - a connection that drops mid-segment is retried and the download still completes correctly;
 *  - a file too small to split stays one stream (the single-stream fallback).
 */
class SegmenterTest {
    private fun source(n: Int): ByteArray = ByteArray(n) { (it * 31 + 7).toByte() }

    /** A byte array written at arbitrary offsets - stands in for the final file. */
    private class MemSink(val data: ByteArray) : Segmenter.RandomAccessSink {
        @Volatile var synced = false
        override fun writeAt(position: Long, buf: ByteArray, off: Int, len: Int) {
            synchronized(this) { System.arraycopy(buf, off, data, position.toInt(), len) }
        }
        override fun sync() { synced = true }
        override fun close() {}
    }

    private fun slice(src: ByteArray, start: Long, end: Long): InputStream =
        ByteArrayInputStream(src, start.toInt(), (end - start + 1).toInt())

    /** Serves [limit] bytes from [src] at [offset], then throws - a dropped connection mid-segment. */
    private class FailingStream(val src: ByteArray, val offset: Int, val limit: Int) : InputStream() {
        private var pos = 0
        override fun read(): Int {
            val one = ByteArray(1)
            return if (read(one, 0, 1) < 0) -1 else one[0].toInt() and 0xff
        }
        override fun read(b: ByteArray, off: Int, len: Int): Int {
            if (pos >= limit) throw IOException("simulated dropped connection")
            val n = minOf(len, limit - pos)
            System.arraycopy(src, offset + pos, b, off, n)
            pos += n
            return n
        }
    }

    @Test fun planCoversEveryByteContiguously() {
        val total = Segmenter.MIN_SEGMENT_BYTES * 5 + 123
        val segs = Segmenter.plan(total, 8)
        assertTrue(segs.size in 2..8)
        assertEquals(0L, segs.first().start)
        assertEquals(total - 1, segs.last().endInclusive)
        var next = 0L
        var sum = 0L
        for (s in segs) {
            assertEquals(next, s.start)
            assertTrue(s.size > 0)
            next = s.endInclusive + 1
            sum += s.size
        }
        assertEquals(total, sum)
    }

    @Test fun smallFileStaysOneStream() {
        assertFalse(Segmenter.shouldSegment(4L shl 20)) // 4 MiB: not worth splitting
        assertEquals(1, Segmenter.plan(4L shl 20, 8).size)
        assertTrue(Segmenter.plan(0, 8).isEmpty())
        assertTrue(Segmenter.shouldSegment(64L shl 20)) // 64 MiB: 8 connections
        assertEquals(8, Segmenter.plan(64L shl 20, 8).size)
    }

    @Test fun segmentsReconstructTheOriginalBytes() = runBlocking {
        val total = Segmenter.MIN_SEGMENT_BYTES * 4 + 1234
        val src = source(total.toInt())
        val segs = Segmenter.plan(total, 8)
        assertEquals(4, segs.size)
        val sink = MemSink(ByteArray(total.toInt()))
        val done = LongArray(segs.size)
        var lastTotal = 0L
        Segmenter.fetch(segs, { s, e -> slice(src, s, e) }, sink, done, onProgress = { lastTotal = it })
        assertTrue(sink.synced)
        assertEquals(total, lastTotal)
        assertArrayEquals(src, sink.data)
        for (i in segs.indices) assertEquals(segs[i].size, done[i])
    }

    @Test fun resumesEachSegmentAfterAMidSegmentDrop() = runBlocking {
        val total = Segmenter.MIN_SEGMENT_BYTES * 3 + 99
        val src = source(total.toInt())
        val segs = Segmenter.plan(total, 8)
        assertEquals(3, segs.size)
        val boundaries = segs.map { it.start }.toSet()
        val droppedOnce = Collections.synchronizedSet(mutableSetOf<Long>())
        val fetcher = Segmenter.RangeFetcher { start, end ->
            // First time a segment is opened at its boundary, drop it halfway; the retry (which
            // re-requests from the advanced offset) then serves the rest.
            if (start in boundaries && droppedOnce.add(start)) {
                FailingStream(src, start.toInt(), ((end - start + 1) / 2).toInt().coerceAtLeast(1))
            } else {
                slice(src, start, end)
            }
        }
        val sink = MemSink(ByteArray(total.toInt()))
        val done = LongArray(segs.size)
        Segmenter.fetch(segs, fetcher, sink, done, onProgress = {})
        assertArrayEquals(src, sink.data)
        for (i in segs.indices) assertEquals(segs[i].size, done[i])
    }

    @Test fun resumesFromPersistedPerSegmentProgress() = runBlocking {
        // Simulate a restart: some segments are already partly done (as a persisted "seg" array
        // would record), and the file already holds those bytes. fetch must fill only the rest.
        val total = Segmenter.MIN_SEGMENT_BYTES * 2 + 55
        val src = source(total.toInt())
        val segs = Segmenter.plan(total, 8)
        assertEquals(2, segs.size)
        val data = ByteArray(total.toInt())
        val done = LongArray(segs.size)
        // Pretend segment 0 is half written already.
        val pre = segs[0].size / 2
        System.arraycopy(src, 0, data, 0, pre.toInt())
        done[0] = pre
        val sink = MemSink(data)
        var opened = 0L
        Segmenter.fetch(segs, { s, e -> opened += (e - s + 1); slice(src, s, e) }, sink, done, onProgress = {})
        assertArrayEquals(src, sink.data)
        // Only the remaining bytes were fetched, not the whole file.
        assertEquals(total - pre, opened)
    }
}
