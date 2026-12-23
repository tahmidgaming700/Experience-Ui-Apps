package com.experience.updater

import com.experience.updater.DesktopFixtures.ISO_10
import com.experience.updater.DesktopFixtures.ISO_101
import com.experience.updater.desktop.DesktopCheckResult
import com.experience.updater.desktop.DesktopReleases
import com.experience.updater.desktop.DesktopVersion
import com.experience.updater.desktop.ReleaseFile
import com.experience.updater.desktop.ReleaseNotes
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/** Desktop OS releases from GitHub's API (org.json: Robolectric). */
@RunWith(RobolectricTestRunner::class)
class DesktopReleasesTest {
    private fun v(s: String) = DesktopVersion.parse(s)!!
    private val releases = DesktopReleases.parse(DesktopFixtures.releases())

    @Test fun keepsOnlyCompleteDesktopOsReleasesNewestFirst() {
        assertEquals(listOf("experience-desktop-os-1.0.1", "experience-desktop-os-1.0"), releases.map { it.tag })
        val r = releases.first()
        assertEquals(v("1.0.1"), r.version)
        assertTrue(r.prerelease)
        assertEquals(ISO_101, r.image.isoName)
        // parts joined in their number order, whatever order the API lists them in
        assertEquals(listOf("$ISO_101.part00", "$ISO_101.part01"), r.image.files.map { it.name })
        assertEquals(2_097_152_000L + 900_000_000L, r.image.size)
        assertTrue(r.image.split)
        assertEquals("SHA256SUMS", r.sums.name)
        assertEquals(1_797_980_568_000L, r.publishedAt)
        val old = releases.last()
        assertEquals(listOf(ISO_10), old.image.files.map { it.name })
        assertFalse(old.image.split)
        assertEquals(1_782_216_704L, old.image.size)
    }

    @Test fun rejectsAnswersThatAreNotAList() {
        try {
            DesktopReleases.parse("""{"message": "API rate limit exceeded"}"""); fail()
        } catch (e: IllegalArgumentException) {
            assertTrue(e.message!!.contains("not a list"))
        }
        assertTrue(DesktopReleases.parse("[]").isEmpty())
    }

    @Test fun imageNeedsTheIsoOrEveryPart() {
        val f = { n: String -> ReleaseFile(n, "https://x/$n", 10) }
        val iso = "ExperienceDesktopOS-2.0-x86_64.iso"
        assertEquals(listOf(iso), DesktopReleases.image(iso, listOf(f(iso), f("$iso.part00")))!!.files.map { it.name })
        assertNull(DesktopReleases.image(iso, listOf(f("$iso.part01"))))                 // part00 missing
        assertNull(DesktopReleases.image(iso, listOf(f("$iso.part00"), f("$iso.part00x"), f("$iso.part02"))))
        assertNull(DesktopReleases.image(iso, listOf(f("ExperienceDesktopOS-2.0.1-x86_64.iso"))))
        assertEquals(1, DesktopReleases.image(iso, listOf(f("$iso.part00")))!!.files.size)
    }

    @Test fun comparesWithTheRunningVersion() {
        val a = DesktopReleases.evaluate(v("1.0"), releases) as DesktopCheckResult.Available
        assertEquals(v("1.0.1"), a.latest.version)
        assertEquals(v("1.0"), a.current)
        assertEquals("experience-desktop-os-1.0.1", (DesktopReleases.evaluate(v("1.0.1"), releases) as DesktopCheckResult.UpToDate).latest!!.tag)
        assertTrue(DesktopReleases.evaluate(v("1.0.1.0"), releases) is DesktopCheckResult.UpToDate)
        assertTrue(DesktopReleases.evaluate(v("2.0"), releases) is DesktopCheckResult.UpToDate)
        // unknown running version: the newest is shown, without claiming it is newer
        assertNull((DesktopReleases.evaluate(null, releases) as DesktopCheckResult.Available).current)
        assertEquals(DesktopCheckResult.NoRelease, DesktopReleases.evaluate(v("1.0"), emptyList()))
    }

    @Test fun parsesSha256Sums() {
        val h1 = "be8675dea1d228fa2336e63d09b77fdee3a361227a2e8b4dfcd0c3a22c163f86"
        val h2 = "A".repeat(64)
        val sums = DesktopReleases.parseSums(
            "$h1  $ISO_10\n$h2 *ExperienceDesktopOS-1.0-NOTICE.txt\r\n" +
                "${"c".repeat(64)}  ./boot-test.json\nnot a line\n${"d".repeat(63)}  short.iso\n${"e".repeat(64)}  dir/evil.iso\n",
        )
        assertEquals(mapOf(ISO_10 to h1, "ExperienceDesktopOS-1.0-NOTICE.txt" to "a".repeat(64), "boot-test.json" to "c".repeat(64)), sums)
    }

    @Test fun expectedHashesMustCoverTheImage() {
        val split = releases.first().image
        val p0 = "0".repeat(64); val p1 = "1".repeat(64); val iso = "2".repeat(64)
        assertTrue(DesktopReleases.expected(split, mapOf("${split.isoName}.part00" to p0, "${split.isoName}.part01" to p1)).covers(split))
        assertFalse(DesktopReleases.expected(split, mapOf("${split.isoName}.part00" to p0)).covers(split))
        assertTrue(DesktopReleases.expected(split, mapOf(split.isoName to iso)).covers(split))
        val single = releases.last().image
        assertFalse(DesktopReleases.expected(single, mapOf("other.iso" to iso)).covers(single))
        assertEquals(iso, DesktopReleases.expected(single, mapOf(ISO_10 to iso)).iso)
    }

    @Test fun rateLimitAndHttpErrors() {
        val fmt = { ms: Long -> "T$ms" }
        val limited = DesktopReleases.httpError(403, "0", "2000", 1_000_000L, fmt)
        assertTrue(limited, limited.contains("limit") && limited.contains("T2000000"))
        assertTrue(DesktopReleases.httpError(429, null, null, 0L, fmt).contains("Try again in an hour"))
        // a reset time in the past: no time shown
        assertTrue(DesktopReleases.httpError(403, "0", "1", 5_000L, fmt).contains("Try again in an hour"))
        assertTrue(DesktopReleases.httpError(403, "12", null, 0L, fmt).contains("HTTP 403"))
        assertTrue(DesktopReleases.httpError(502, null, null, 0L, fmt).contains("HTTP 502"))
    }

    @Test fun releaseNotesAsPlainLines() {
        val lines = ReleaseNotes.lines(DesktopFixtures.NOTES_101)
        assertEquals(ReleaseNotes.Line(ReleaseNotes.Kind.Heading, "Experience Desktop OS 1.0.1"), lines[0])
        assertTrue(lines.none { it.text.contains("internal") || it.text.contains("**") || it.text.contains("`") || it.text.contains("](") })
        assertTrue(lines.contains(ReleaseNotes.Line(ReleaseNotes.Kind.Bullet, "Experience Updater is preinstalled, with a Desktop OS mode.")))
        assertTrue(lines.contains(ReleaseNotes.Line(ReleaseNotes.Kind.Bullet, "See the guide and SHA256SUMS.")))
        assertTrue(lines.contains(ReleaseNotes.Line(ReleaseNotes.Kind.Text, "ExperienceDesktopOS-1.0.1-x86_64.iso · the image")))
        assertTrue(lines.contains(ReleaseNotes.Line(ReleaseNotes.Kind.Text, "Not tested on a real PC.")))
        assertTrue(lines.none { it.text.contains("---") })
        // never two blank lines in a row, none at either end
        assertTrue(lines.zipWithNext().none { (a, b) -> a.kind == ReleaseNotes.Kind.Blank && b.kind == ReleaseNotes.Kind.Blank })
        assertTrue(lines.first().kind != ReleaseNotes.Kind.Blank && lines.last().kind != ReleaseNotes.Kind.Blank)
        assertEquals("a b", ReleaseNotes.inline("a ![logo](x.png) b"))
        assertEquals("snake_case_name and 2*3*4", ReleaseNotes.inline("snake_case_name and 2*3*4"))
        assertTrue(ReleaseNotes.lines("").isEmpty())
    }
}
