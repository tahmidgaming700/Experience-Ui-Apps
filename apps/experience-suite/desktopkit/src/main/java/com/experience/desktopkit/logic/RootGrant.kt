package com.experience.desktopkit.logic

import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

/**
 * Grants WRITE_SECURE_SETTINGS to this app with root. gbOS86 ships KernelSU: `su` exists for an
 * app only after the user allows root for it in the KernelSU manager, so a missing `su` and a
 * refusal often look the same (the program cannot be started).
 *
 * This is the ONLY root command Desktop Kit ever runs: exactly [SU_COMMAND], nothing else.
 */
object RootGrant {
    const val PACKAGE = "com.experience.desktopkit"
    const val PERMISSION = "android.permission.WRITE_SECURE_SETTINGS"
    const val GRANT_COMMAND = "pm grant $PACKAGE $PERMISSION"
    const val ADB_COMMAND = "adb shell $GRANT_COMMAND"
    val SU_COMMAND: List<String> = listOf("su", "-c", GRANT_COMMAND)

    const val TIMEOUT_SECONDS = 30L

    sealed interface Outcome {
        val message: String

        data object Granted : Outcome {
            override val message = "Permission granted. Accent and device name can now be changed."
        }

        data class NoSu(val detail: String) : Outcome {
            override val message = "Root is not available to this app ($detail). In the KernelSU manager, " +
                "allow root (superuser) for Experience UI Desktop Kit and try again, or use the adb command."
        }

        data class Denied(val exitCode: Int, val output: String) : Outcome {
            override val message = "Root refused or the grant failed (exit code $exitCode)" +
                (if (output.isNotBlank()) ": ${output.take(200)}" else ".") +
                " Allow root for this app in the KernelSU manager, or use the adb command."
        }

        data object TimedOut : Outcome {
            override val message = "No answer from su within $TIMEOUT_SECONDS seconds. Check the KernelSU manager and try again."
        }

        data class NotGranted(val output: String) : Outcome {
            override val message = "The command ran but the permission is still not granted" +
                (if (output.isNotBlank()) ": ${output.take(200)}" else ".") + " Use the adb command instead."
        }
    }

    /**
     * Runs [SU_COMMAND] (blocking: call off the main thread). [start] starts the process (tests pass
     * a fake); [isGranted] re-checks the permission afterwards.
     */
    fun run(
        isGranted: () -> Boolean,
        timeoutSeconds: Long = TIMEOUT_SECONDS,
        start: (List<String>) -> Process = { ProcessBuilder(it).redirectErrorStream(true).start() },
    ): Outcome {
        val proc = try {
            start(SU_COMMAND)
        } catch (e: IOException) {
            return Outcome.NoSu(e.message?.substringAfterLast(": ")?.ifBlank { null } ?: "su could not be started")
        } catch (e: SecurityException) {
            return Outcome.NoSu(e.message ?: "su could not be started")
        }
        val out = StringBuilder()
        val reader = thread(isDaemon = true, name = "su-output") {
            runCatching { proc.inputStream.bufferedReader().forEachLine { line -> synchronized(out) { out.appendLine(line) } } }
        }
        runCatching { proc.outputStream.close() }
        val finished = try {
            proc.waitFor(timeoutSeconds, TimeUnit.SECONDS)
        } catch (_: InterruptedException) {
            Thread.currentThread().interrupt()
            false
        }
        if (!finished) {
            proc.destroy()
            return Outcome.TimedOut
        }
        reader.join(2_000)
        val output = synchronized(out) { out.toString().trim() }
        val code = proc.exitValue()
        return when {
            code != 0 -> Outcome.Denied(code, output)
            isGranted() -> Outcome.Granted
            else -> Outcome.NotGranted(output)
        }
    }
}
