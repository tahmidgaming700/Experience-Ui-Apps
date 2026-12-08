package com.experience.settings.update

import java.io.File
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

/**
 * Root shell access through whichever `su` the device has. Experience UI arm64_bgS images
 * (1.x, LineageOS 18.1) and Experience UI 2.0 (Pixel Experience 12.1) both include phh-su;
 * 2.0 also ships phh's Superuser app, 1.x needs it installed. phh-su asks the Superuser app
 * to grant the request; without that app, requests from apps are denied. Magisk's su is
 * still used when a device has it instead.
 */
object Root {
    data class Result(val exitCode: Int, val output: String) {
        val ok: Boolean get() = exitCode == 0
    }

    /**
     * Where `su` may be, in order. On 2.0 /system/xbin is 0750 root:shell (as in phh's own
     * image), so an app can't see /system/xbin/su there and reaches phh-su as /system/bin/phh-su.
     */
    internal val CANDIDATES = listOf(
        "/system/xbin/su", "/system/bin/su", "/system/bin/phh-su", "/sbin/su", "/debug_ramdisk/su",
    )

    /** Path of an `su` binary, or null when the device has none (phh-securized, or a non-S build). */
    fun findSu(): String? = findSu(CANDIDATES, System.getenv("PATH"), ::usable)

    /** An `su` this app can run: it exists and is executable for this uid (access(2) X_OK). */
    private fun usable(f: File): Boolean = f.exists() && f.canExecute()

    /**
     * The first of [candidates], then of `su` in each [path] directory, that is [usable]. A
     * candidate the app can't run (an su in a directory it can't search, or one without
     * execute permission for it) is skipped, so a later one such as /system/bin/phh-su is used.
     */
    internal fun findSu(candidates: List<String>, path: String?, usable: (File) -> Boolean): String? =
        candidates.map(::File).firstOrNull(usable)?.path
            ?: path?.split(':')?.filter { it.isNotBlank() }?.map { File(it, "su") }?.firstOrNull(usable)?.path

    /** ro.experience.su of Experience UI 2.0: phh-su and phh's Superuser app are in the image. */
    const val SU_PHH = "phh"

    /**
     * How to turn on root for Settings, for this image. [experienceSu] is ro.experience.su:
     * "phh" on 2.0, where the Superuser app is built in; unset on 1.x, where it is installed
     * from F-Droid or IzzyOnDroid.
     */
    fun helpText(experienceSu: String): String = if (experienceSu.trim() == SU_PHH) HELP_BUILT_IN else HELP_INSTALL_APP

    /** 1.x arm64_bgS: phh's su is in the image, its Superuser app is not. */
    const val HELP_INSTALL_APP =
        "Experience UI arm64_bgS includes phh's su. Apps only get root once phh's Superuser app is installed:\n" +
            "1. Install \"Phh's SuperUser\" (package me.phh.superuser) from F-Droid or IzzyOnDroid.\n" +
            "2. Open it once.\n" +
            "3. Come back here and tap Try again, then Allow on the root prompt.\n" +
            "If there is no su at all, root was removed (Phh Treble Settings › Misc › Securize); reflash the image to get it back. " +
            "Magisk isn't needed. Don't install Magisk on top of phh-su: they don't work together."

    /** 2.0: phh-su and phh's Superuser app are both in the image; no Magisk. */
    const val HELP_BUILT_IN =
        "Experience UI 2.0 includes phh's su and phh's Superuser app, so there is nothing to install. " +
            "Magisk isn't included and isn't needed.\n" +
            "1. Tap Try again, then Allow on the Superuser root prompt. Android may first say Superuser was built for an " +
            "older version of Android; continue.\n" +
            "2. If no prompt appears, open Superuser from the app list once, then come back and tap Try again.\n" +
            "If there is no su at all, root was removed; reinstall the Experience UI 2.0 zip or image to get it back. " +
            "Don't install Magisk on top of phh-su: they don't work together."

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
