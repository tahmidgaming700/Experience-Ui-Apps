package com.experience.settings

import com.experience.settings.update.Root
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

/** Finding phh-su on 1.x and 2.0 images, and the root help each one shows. Plain JVM: no Android APIs. */
class RootTest {
    @get:Rule val tmp = TemporaryFolder()

    /** Creates [path] under the temporary root, executable or not, and returns its absolute path. */
    private fun su(path: String, executable: Boolean = true): String {
        val f = File(tmp.root, path.removePrefix("/"))
        f.parentFile!!.mkdirs()
        f.writeText("#!/system/bin/sh\n")
        f.setExecutable(executable, false)
        if (!executable) f.setExecutable(false, true)
        return f.path
    }

    private fun candidates() = Root.CANDIDATES.map { File(tmp.root, it.removePrefix("/")).path }

    @Test fun candidatesIncludePhhSuPaths() {
        assertTrue("/system/bin/phh-su" in Root.CANDIDATES)
        assertTrue("/system/xbin/su" in Root.CANDIDATES)
        // 1.x keeps its order: /system/xbin/su is still tried first.
        assertEquals("/system/xbin/su", Root.CANDIDATES.first())
    }

    /** 2.0: /system/xbin is 0750 root:shell, so the app can't see xbin/su and must use /system/bin/phh-su. */
    @Test fun unreachableXbinSuFallsBackToPhhSu() {
        val xbin = su("/system/xbin/su")
        val phh = su("/system/bin/phh-su")
        val found = Root.findSu(candidates(), path = null) { f -> f.path != xbin && f.exists() && f.canExecute() }
        assertEquals(phh, found)
    }

    @Test fun nonExecutableSuIsSkipped() {
        su("/system/xbin/su", executable = false)
        val phh = su("/system/bin/phh-su")
        // A real access(2) check: root still needs an execute bit, so this holds when tests run as root.
        assertEquals(phh, Root.findSu(candidates(), path = null) { it.exists() && it.canExecute() })
    }

    @Test fun firstUsableCandidateWins() {
        val xbin = su("/system/xbin/su")
        su("/system/bin/phh-su")
        assertEquals(xbin, Root.findSu(candidates(), path = null) { it.exists() && it.canExecute() })
    }

    @Test fun pathIsTheLastResort() {
        val bin = File(tmp.root, "path-bin").apply { mkdirs() }
        assertNull(Root.findSu(candidates(), path = bin.path) { it.exists() && it.canExecute() })
        val onPath = su("/path-bin/su")
        assertEquals(onPath, Root.findSu(candidates(), path = ":" + bin.path) { it.exists() && it.canExecute() })
    }

    @Test fun rootHelpFollowsTheImage() {
        // 2.0 sets ro.experience.su=phh: Superuser is built in, nothing to install, no Magisk.
        val v2 = Root.helpText("phh")
        assertTrue(v2.contains("Experience UI 2.0 includes phh's su and phh's Superuser app"))
        assertTrue(v2.contains("Magisk isn't included and isn't needed"))
        assertFalse(v2.contains("F-Droid"))
        // 1.x sets no ro.experience.su: install the Superuser app.
        val v1 = Root.helpText("")
        assertTrue(v1.contains("Experience UI arm64_bgS includes phh's su"))
        assertTrue(v1.contains("F-Droid"))
        assertTrue(v1.contains("Magisk isn't needed"))
        for (text in listOf(v1, v2)) {
            assertFalse("never tells users to install Magisk: $text", Regex("(?i)install magisk(?! on top)").containsMatchIn(text))
        }
    }
}
