package com.experience.updater

import com.experience.updater.desktop.DesktopGuide
import com.experience.updater.desktop.DesktopImage
import com.experience.updater.desktop.DesktopOs
import com.experience.updater.desktop.DesktopVersion
import com.experience.updater.desktop.ExpectedHashes
import com.experience.updater.desktop.ImageFetch
import com.experience.updater.desktop.ReleaseFile
import com.experience.updater.download.SaveTarget
import com.experience.updater.download.Saved
import com.experience.updater.logic.DeviceGate
import com.experience.updater.logic.toHex
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.security.MessageDigest
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread
import kotlin.random.Random

/** Desktop OS mode, pure JVM parts (no Android classes): versions, detection, the gate, the image download. */
class DesktopOsTest {
    private fun v(s: String) = DesktopVersion.parse(s)

    @Test fun versionsCompareNumerically() {
        val order = listOf("1.0", "1.0.1", "1.1", "1.2.3.4", "1.10", "2.0", "10.0").map { v(it)!! }
        assertEquals(order, order.shuffled(Random(7)).sorted())
        assertEquals(v("1.0"), v("1.0.0"))
        assertEquals(v("1.0")!!.hashCode(), v("1.0.0")!!.hashCode())
        assertTrue(v("1.0.1")!! > v("1.0")!!)
        assertTrue(v("1.9")!! < v("1.10")!!)
        assertEquals("1.0.1", v("1.0.1").toString())
        for (bad in listOf("", " ", "1.0-beta", "v1.0", "1..0", ".1", "1.", "1.0.0.0.0", "1234567", "1.0 1", "١.٠")) {
            assertNull(bad, v(bad))
        }
        assertEquals(v("1.0"), v(" 1.0\n"))
    }

    @Test fun detectsDesktopOsFromItsProperty() {
        val props = mapOf(DesktopOs.VERSION_PROP to "1.0.1", DesktopOs.BASE_PROP to "BlissOS-16.9.7-foss-20241011")
        val d = DesktopOs.detect { props[it] ?: "" }!!
        assertEquals("1.0.1", d.versionText)
        assertEquals(v("1.0.1"), d.version)
        assertEquals("BlissOS-16.9.7-foss-20241011", d.base)
        // a phone: unset; a property that cannot be read counts as unset
        assertNull(DesktopOs.detect { "" })
        assertNull(DesktopOs.detect { "  " })
        assertNull(DesktopOs.detect { throw SecurityException("denied") })
        // set but not a plain version: still Desktop OS, version unknown
        val odd = DesktopOs.detect { if (it == DesktopOs.VERSION_PROP) "1.1-test" else "" }!!
        assertNull(odd.version)
        assertEquals("", odd.base)
    }

    @Test fun deviceGateNeverOffersPhoneBuildsOnDesktopOs() {
        // even with the phone's own identity, Desktop OS is refused as a phone
        val r = DeviceGate.evaluate(
            mapOf("ro.product.vendor.model" to "JKM-LX2", "ro.hardware" to "kirin710", DeviceGate.DESKTOP_VERSION_KEY to "1.0.1"), "kirin710",
        )
        assertFalse(r.supported)
        assertTrue(r.desktop)
        assertTrue(r.message.contains("Experience Desktop OS 1.0.1"))
        assertEquals(DesktopOs.VERSION_PROP, DeviceGate.DESKTOP_VERSION_KEY)
        // an empty property is a phone as before
        val phone = DeviceGate.evaluate(mapOf("ro.product.vendor.model" to "JKM-LX2", "ro.hardware" to "kirin710", DeviceGate.DESKTOP_VERSION_KEY to ""), "kirin710")
        assertTrue(phone.supported)
        assertFalse(phone.desktop)
    }

    @Test fun upgradeGuideIsHonest() {
        val steps = DesktopGuide.upgradeSteps("ExperienceDesktopOS-1.0.1-x86_64.iso", "1.0.1")
        val all = (steps + DesktopGuide.caveats).joinToString("\n")
        assertTrue(steps.first().startsWith("Back up"))
        assertTrue(all.contains("ExperienceDesktopOS-1.0.1-x86_64.iso"))
        assertTrue(all.contains("\"Experience Desktop OS 1.0.1 - Install to hard disk\""))
        assertTrue(all.contains("Do not re-format"))
        assertTrue(all.contains("Would you like to upgrade it?"))
        assertTrue(all.contains("data.img"))
        assertTrue(all.contains("not been tried on a real PC"))
        // GRUB is written before the folder is renamed: skipping it leaves a boot menu for android-1.0
        assertTrue(steps.any { it.contains("Install the GRUB boot loader again, do not Skip it") && it.contains("android-1.0.1") })
        assertTrue(steps.indexOfFirst { "GRUB" in it } > steps.indexOfFirst { "Would you like to upgrade it?" in it })
        assertTrue(steps.any { "Downloads folder" in it && "Ventoy stick with Files" in it })
        for (w in listOf("root", "recovery", "OTA")) assertFalse(w, Regex("\\b$w\\b", RegexOption.IGNORE_CASE).containsMatchIn(all))
        assertEquals(DesktopGuide.APPS.size, DesktopGuide.APPS.map { it.first }.toSet().size)
        assertTrue(DesktopGuide.APPS.any { it.first == "com.experience.updater" })
    }

    // ---- the image download ----------------------------------------------------------------

    @Test fun positionInTheJoinedImage() {
        val sizes = listOf(10L, 5L, 7L)
        assertEquals(ImageFetch.Position(0, 0), ImageFetch.position(sizes, 0))
        assertEquals(ImageFetch.Position(0, 9), ImageFetch.position(sizes, 9))
        assertEquals(ImageFetch.Position(1, 0), ImageFetch.position(sizes, 10))
        assertEquals(ImageFetch.Position(2, 6), ImageFetch.position(sizes, 21))
        assertNull(ImageFetch.position(sizes, 22))
        assertNull(ImageFetch.position(emptyList(), 0))
    }

    private fun sha(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b).toHex()

    @Test fun hashesTheWholeImageAndEachPart() = runBlocking<Unit> {
        val parts = listOf(Random(1).nextBytes(300_000), Random(2).nextBytes(1), Random(3).nextBytes(700_001))
        val joined = parts.reduce { a, b -> a + b }
        val h = ImageFetch.hash(joined.inputStream(), parts.map { it.size.toLong() })
        assertEquals(sha(joined), h.whole)
        assertEquals(parts.map { sha(it) }, h.files)
        val image = DesktopImage("x.iso", parts.mapIndexed { i, p -> ReleaseFile("x.iso.part0$i", "https://h/$i", p.size.toLong()) })
        assertNull(ImageFetch.mismatch(image, ExpectedHashes(sha(joined), emptyMap()), h))
        assertNull(ImageFetch.mismatch(image, ExpectedHashes(null, image.files.zip(parts).associate { (f, p) -> f.name to sha(p) }), h))
        assertEquals("x.iso.part01", ImageFetch.mismatch(image, ExpectedHashes(sha(joined), mapOf("x.iso.part01" to "0".repeat(64))), h))
        assertEquals("x.iso", ImageFetch.mismatch(image, ExpectedHashes("0".repeat(64), emptyMap()), h))
        assertNotNull(ImageFetch.mismatch(image, ExpectedHashes(null, mapOf("x.iso.part00" to sha(parts[0]))), h))
    }

    /** A SaveTarget on a plain file, like the app's own FileTarget. */
    private class TestTarget(val file: File) : SaveTarget {
        override val id = "file:${file.path}"
        override fun length() = if (file.exists()) file.length() else 0L
        override fun openAppend(): OutputStream = FileOutputStream(file, true)
        override fun openRead(): InputStream = file.inputStream()
        override fun reset() { FileOutputStream(file, false).close() }
        override fun exists() = file.exists()
        override fun delete() { file.delete() }
        override fun finish() = Saved(id, file.name, file.path)
    }

    /** A minimal HTTP/1.1 server on a loopback socket (one request per connection). */
    private class TestServer(val handler: (path: String, range: Long?, out: OutputStream) -> Unit) {
        val socket = ServerSocket(0, 50, InetAddress.getLoopbackAddress())
        val port: Int get() = socket.localPort
        private val acceptor = thread(isDaemon = true) {
            while (!socket.isClosed) {
                val c = try { socket.accept() } catch (_: IOException) { break }
                thread(isDaemon = true) {
                    c.use {
                        runCatching {
                            val r = c.getInputStream().bufferedReader(Charsets.ISO_8859_1)
                            val path = r.readLine()?.split(' ')?.getOrNull(1) ?: return@runCatching
                            var range: Long? = null
                            while (true) {
                                val h = r.readLine() ?: break
                                if (h.isEmpty()) break
                                if (h.lowercase().startsWith("range:")) range = h.substringAfter('=').substringBefore('-').trim().toLongOrNull()
                            }
                            handler(path.removePrefix("/"), range, c.getOutputStream())
                        }
                    }
                }
            }
        }
        fun stop() { runCatching { socket.close() } }
    }

    private var server: TestServer? = null
    @After fun stop() { server?.stop() }

    /**
     * Serves [files] at /<name>. [honourRange] false answers every request with the whole file
     * (HTTP 200); [cutAfter] closes the first response of a file after that many bytes.
     */
    private fun serve(files: Map<String, ByteArray>, honourRange: Boolean = true, cutAfter: Int? = null): Pair<String, AtomicInteger> {
        val requests = AtomicInteger()
        val cut = java.util.Collections.synchronizedSet(mutableSetOf<String>())
        val s = TestServer { name, range, out ->
            requests.incrementAndGet()
            val body = files[name]
            fun head(status: String, len: Int, extra: String = "") =
                out.write("HTTP/1.1 $status\r\nContent-Length: $len\r\nConnection: close\r\n$extra\r\n".toByteArray(Charsets.ISO_8859_1))
            if (body == null) { head("404 Not Found", 0); out.flush(); return@TestServer }
            val from = range ?: 0L
            val partial = honourRange && from > 0
            val slice = if (partial) body.copyOfRange(from.toInt(), body.size) else body
            if (partial) head("206 Partial Content", slice.size, "Content-Range: bytes $from-${body.size - 1}/${body.size}\r\n")
            else head("200 OK", slice.size)
            if (cutAfter != null && cut.add(name) && slice.size > cutAfter) {
                out.write(slice, 0, cutAfter)
                out.flush()
                return@TestServer // the connection closes here, short of Content-Length
            }
            out.write(slice)
            out.flush()
        }
        server = s
        return "http://127.0.0.1:${s.port}" to requests
    }

    private val opener = ImageFetch.Opener { url, from ->
        (java.net.URL(url).openConnection() as java.net.HttpURLConnection).apply {
            if (from > 0) setRequestProperty("Range", "bytes=$from-")
        }
    }

    private fun image(base: String, parts: List<ByteArray>) =
        DesktopImage("t.iso", parts.mapIndexed { i, p -> ReleaseFile("t.iso.part0$i", "$base/t.iso.part0$i", p.size.toLong()) })

    @Test fun downloadsAndJoinsParts() = runBlocking<Unit> {
        val parts = listOf(Random(4).nextBytes(400_000), Random(5).nextBytes(123_457))
        val (base, _) = serve(parts.mapIndexed { i, p -> "t.iso.part0$i" to p }.toMap())
        val f = File.createTempFile("img", ".iso").also { it.delete() }
        val progress = mutableListOf<Long>()
        ImageFetch.download(image(base, parts), TestTarget(f), opener) { done, total -> assertEquals(523_457L, total); progress += done }
        assertArrayEquals(parts[0] + parts[1], f.readBytes())
        assertEquals(523_457L, progress.last())
        f.delete()
    }

    @Test fun resumesInTheMiddleOfAPart() = runBlocking<Unit> {
        val parts = listOf(Random(6).nextBytes(300_000), Random(7).nextBytes(200_000))
        val joined = parts[0] + parts[1]
        for (honour in listOf(true, false)) {
            val (base, requests) = serve(parts.mapIndexed { i, p -> "t.iso.part0$i" to p }.toMap(), honourRange = honour)
            val f = File.createTempFile("img", ".iso")
            f.writeBytes(joined.copyOfRange(0, 350_000)) // all of part 0 and 50 000 bytes of part 1
            ImageFetch.download(image(base, parts), TestTarget(f), opener) { _, _ -> }
            assertArrayEquals("range honoured: $honour", joined, f.readBytes())
            assertEquals("only part 1 is asked for", 1, requests.get())
            f.delete()
            server?.stop()
            server = null
        }
    }

    @Test fun anInterruptedDownloadKeepsItsBytesAndResumes() = runBlocking<Unit> {
        val parts = listOf(Random(8).nextBytes(600_000))
        val (base, _) = serve(mapOf("t.iso.part00" to parts[0]), cutAfter = 250_000)
        val f = File.createTempFile("img", ".iso").also { it.delete() }
        val t = TestTarget(f)
        try {
            ImageFetch.download(image(base, parts), t, opener) { _, _ -> }
            fail("the cut connection was not noticed")
        } catch (e: IOException) {
            assertTrue(f.length() in 1..599_999)
        }
        ImageFetch.download(image(base, parts), t, opener) { _, _ -> }
        assertArrayEquals(parts[0], f.readBytes())
        f.delete()
    }

    @Test fun aMissingFileFailsWithoutLosingBytes() = runBlocking<Unit> {
        val (base, _) = serve(emptyMap())
        val f = File.createTempFile("img", ".iso")
        f.writeBytes(ByteArray(10))
        try {
            ImageFetch.download(image(base, listOf(ByteArray(20))), TestTarget(f), opener) { _, _ -> }
            fail()
        } catch (e: IOException) {
            assertTrue(e.message!!.contains("404"))
        }
        assertEquals(10L, f.length())
        f.delete()
    }
}
