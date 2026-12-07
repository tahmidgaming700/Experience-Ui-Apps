package com.experience.settings.update

import java.io.File
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

/**
 * Root shell access through whichever `su` the device has: phh-su (built into the "S"
 * GSI variants such as arm64_bgS) or Magisk. phh-su asks phh's Superuser app to grant
 * the request; without that app installed, requests from apps are denied.
 */
object Root {
    data class Result(val exitCode: Int, val output: String) {
        val ok: Boolean get() = exitCode == 0
    }

    private val CANDIDATES = listOf(
        "/system/xbin/su", "/system/bin/su", "/system/bin/phh-su", "/sbin/su", "/debug_ramdisk/su",
    )

    /** Path of an `su` binary, or null when the device has none (phh-securized, or a non-S build). */
    fun findSu(): String? = CANDIDATES.firstOrNull { File(it).exists() }
        ?: System.getenv("PATH")?.split(':')?.map { File(it, "su") }?.firstOrNull { it.exists() }?.path

    /** Which root provider [findSu] found, for messages. */
    fun providerName(): String = when {
        File("/system/bin/phh-su").exists() -> "phh-su"
        File("/data/adb/magisk").exists() || File("/debug_ramdisk/su").exists() -> "Magisk"
        else -> "su"
    }

    /**
     * Runs [script] in a root shell (fed on stdin, so no quoting problems). Returns exit code
     * -1 when there is no su, and -2 on timeout (for example, an unanswered grant prompt).
     */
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
        runCatching {
            proc.outputStream.bufferedWriter().use { w -> w.write(script); w.write("\nexit\n") }
        }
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
