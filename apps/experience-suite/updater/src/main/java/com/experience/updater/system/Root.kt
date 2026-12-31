package com.experience.updater.system

import java.io.File
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

/**
 * Root shell access through whichever `su` the phone has (phh-su on EarthOS 2.0, Magisk
 * elsewhere). Pure Pixel Experience has none: then [findSu] is null and the updater only shows
 * the manual steps. Finding an `su` binary is not root: [isGranted] asks it.
 */
object Root {
    data class Result(val exitCode: Int, val output: String) {
        val ok: Boolean get() = exitCode == 0
    }

    /** Both binary names, across root methods (phh-su, and a plain `su`). */
    internal val SU_NAMES = listOf("su", "phh-su")

    /**
     * Every directory an su/phh-su binary might live in: the rooted builds put it in
     * /system/bin or /system/xbin; temporary root (the Y9's CVE temp-root) leaves it in
     * /data/local/tmp; other root methods use /sbin, /su/bin, Magisk dirs, vendor, etc.
     */
    internal val SU_DIRS = listOf(
        "/system/bin", "/system/xbin", "/system/sbin", "/sbin", "/sbin/bin",
        "/su/bin", "/su/xbin", "/magisk/.core/bin", "/debug_ramdisk", "/vendor/bin",
        "/vendor/xbin", "/product/bin", "/data/local/tmp", "/data/adb/magisk", "/dev", "/cache",
    )

    /** Every directory crossed with every name, searched in order; PATH is also searched below. */
    internal val CANDIDATES: List<String> = SU_DIRS.flatMap { dir -> SU_NAMES.map { "$dir/$it" } }

    /**
     * An su path the owner set by hand (Updater → Set su path), e.g. /data/local/tmp/phh-su,
     * or null/blank for auto-detect. When set it is used as-is so [run] tries exactly that
     * binary and any exec/SELinux error surfaces honestly instead of being hidden. The app sets
     * this from Prefs before using root.
     */
    @Volatile
    var customPath: String? = null

    /** Membership test: a candidate only needs to EXIST (a temp-root su may not report +x to an app). */
    private fun usableDefault(f: File): Boolean = f.exists()

    fun findSu(): String? = findSu(customPath)

    /** [custom] wins when non-blank (returned as-is); otherwise the candidate dirs, then PATH. */
    fun findSu(custom: String?): String? = findSu(custom, CANDIDATES, System.getenv("PATH"), ::usableDefault)

    internal fun findSu(custom: String?, candidates: List<String>, path: String?, usable: (File) -> Boolean): String? {
        if (!custom.isNullOrBlank()) return custom
        return candidates.map(::File).firstOrNull(usable)?.path
            ?: path?.split(':')?.filter { it.isNotBlank() }
                ?.flatMap { dir -> SU_NAMES.map { File(dir, it) } }?.firstOrNull(usable)?.path
    }

    /** Runs [script] in a root shell (on stdin). Exit -1: no su; -2: timeout (unanswered prompt). */
    fun run(script: String, timeoutSeconds: Long = 60): Result {
        val su = findSu() ?: return Result(-1, "No su binary found")
        val proc = try {
            ProcessBuilder(su).redirectErrorStream(true).start()
        } catch (e: Exception) {
            return Result(-1, e.message ?: "couldn't start $su")
        }
        val out = StringBuilder()
        val reader = thread(isDaemon = true) {
            runCatching { proc.inputStream.bufferedReader().forEachLine { synchronized(out) { out.appendLine(it) } } }
        }
        runCatching { proc.outputStream.bufferedWriter().use { w -> w.write(script); w.write("\nexit\n") } }
        if (!proc.waitFor(timeoutSeconds, TimeUnit.SECONDS)) {
            proc.destroy()
            return Result(-2, "Timed out waiting for root access")
        }
        reader.join(2_000)
        return Result(proc.exitValue(), synchronized(out) { out.toString().trim() })
    }

    /** True when `su` grants this app a uid-0 shell. */
    fun isGranted(): Boolean = run("id -u", timeoutSeconds = 30).let { it.ok && it.output.lines().lastOrNull()?.trim() == "0" }
}
