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

    internal val CANDIDATES = listOf(
        "/system/xbin/su", "/system/bin/su", "/system/bin/phh-su", "/sbin/su", "/debug_ramdisk/su",
        // Temporary root (e.g. the Y9's CVE temp-root) leaves su/phh-su here, not in /system.
        "/data/local/tmp/su", "/data/local/tmp/phh-su",
    )

    fun findSu(): String? = findSu(CANDIDATES, System.getenv("PATH")) { it.exists() && it.canExecute() }

    internal fun findSu(candidates: List<String>, path: String?, usable: (File) -> Boolean): String? =
        candidates.map(::File).firstOrNull(usable)?.path
            ?: path?.split(':')?.filter { it.isNotBlank() }?.map { File(it, "su") }?.firstOrNull(usable)?.path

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
