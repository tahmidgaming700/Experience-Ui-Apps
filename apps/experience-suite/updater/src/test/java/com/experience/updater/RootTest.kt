package com.experience.updater

import com.experience.updater.system.Root
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Pure tests for su-path selection: custom override precedence + existence-only predicate. */
class RootTest {
    private val candidates = listOf("/system/bin/su", "/system/xbin/su", "/system/bin/phh-su")

    @Test fun customPathWinsAndIsReturnedAsIs() {
        // A non-blank override is returned verbatim even when "usable" is false, so Root.run tries
        // exactly that binary and any exec/SELinux error surfaces honestly instead of being hidden.
        assertEquals("/data/local/tmp/phh-su", Root.findSu("/data/local/tmp/phh-su", candidates, null) { false })
        assertEquals("/x/su", Root.findSu("/x/su", emptyList(), "/bin") { true })
    }

    @Test fun blankOrNullCustomFallsThroughToCandidates() {
        // Blank override => auto-detect; the predicate only needs existence (not canExecute).
        assertEquals("/system/xbin/su", Root.findSu("   ", candidates, null) { it.path == "/system/xbin/su" })
        assertNull(Root.findSu(null, candidates, null) { false })
    }

    @Test fun pathFallbackChecksBothSuNames() {
        // When no candidate exists, PATH is scanned for BOTH "su" and "phh-su".
        val found = Root.findSu(null, emptyList(), "/a:/b") { it.name == "phh-su" && it.parent == "/b" }
        assertEquals("/b/phh-su", found)
    }

    @Test fun exhaustiveCandidatesCrossDirsAndNames() {
        // Detection covers /system/bin, /system/xbin, /data/local/tmp, ... x {su, phh-su}.
        assertEquals(Root.SU_DIRS.size * Root.SU_NAMES.size, Root.CANDIDATES.size)
        assertEquals(true, Root.CANDIDATES.contains("/data/local/tmp/phh-su"))
        assertEquals(true, Root.CANDIDATES.contains("/system/bin/su"))
    }
}
