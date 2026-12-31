package com.experience.updater.system

import android.content.Context
import android.content.pm.PackageManager
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread
import rikka.shizuku.Shizuku

/**
 * Runs a privileged shell script through whichever mechanism the phone has, so the updater's
 * recovery-install / reboot-to-recovery work with real root OR with Shizuku.
 *
 * Why Shizuku: a plain su/phh-su binary in /data/local/tmp cannot be exec'd by an ordinary app
 * (SELinux: untrusted_app may not run a file in shell_data_file), so app-level root fails there.
 * Shizuku instead starts a privileged process (via ADB or root) that this app reaches over binder
 * (no exec, no forbidden path), and the Shizuku app shows the per-app permission prompt.
 *
 * ROOT vs SHELL: Shizuku started as root ([shizukuIsRoot]) can do everything su can - writing
 * /cache/recovery/openrecoveryscript and relabelling the by-name block device need root. Shizuku
 * started via ADB runs as the shell uid (2000): that is enough for `svc power reboot recovery`
 * but NOT for writing the recovery command, so a full install needs Shizuku-as-root (or real su).
 */
object PrivilegedShell {
    enum class Method { SU, SHIZUKU, NONE }

    /** True once the Shizuku service is running AND this app's Shizuku permission is granted. */
    fun shizukuReady(): Boolean = runCatching {
        Shizuku.pingBinder() && !Shizuku.isPreV11() &&
            Shizuku.checkSelfPermission() == PackageManager.PERMISSION_GRANTED
    }.getOrDefault(false)

    fun shizukuRunning(): Boolean = runCatching { Shizuku.pingBinder() }.getOrDefault(false)
    fun shizukuPermissionGranted(): Boolean =
        runCatching { Shizuku.checkSelfPermission() == PackageManager.PERMISSION_GRANTED }.getOrDefault(false)

    /** Whether the running Shizuku service is uid 0 (root) rather than the shell uid (ADB). */
    fun shizukuIsRoot(): Boolean = runCatching { Shizuku.getUid() == 0 }.getOrDefault(false)

    /** Whether the Shizuku manager app is installed. */
    fun appInstalled(context: Context): Boolean = runCatching {
        context.packageManager.getPackageInfo("moe.shizuku.privileged.api", 0); true
    }.getOrDefault(false)

    /** A short human status for the Privileged-access UI. */
    fun status(context: Context): String = when {
        !appInstalled(context) -> "not installed"
        !shizukuRunning() -> "installed, not running"
        !shizukuPermissionGranted() -> "running — permission needed"
        shizukuIsRoot() -> "running (root)"
        else -> "running (shell)"
    }

    /**
     * The method the updater would use now. [method] forces one (from the owner's preference);
     * AUTO (null) prefers real su, then Shizuku. Relies on [Root.customPath] already being set.
     */
    fun available(method: Method? = null): Method {
        val su = Root.findSu() != null
        val shiz = shizukuReady()
        return when (method) {
            Method.SU -> if (su) Method.SU else Method.NONE
            Method.SHIZUKU -> if (shiz) Method.SHIZUKU else Method.NONE
            else -> if (su) Method.SU else if (shiz) Method.SHIZUKU else Method.NONE
        }
    }

    /** Confirms the mechanism really grants privileges: su asks (shows its prompt); Shizuku is
     *  already granted once [shizukuReady]. */
    fun isGranted(method: Method): Boolean = when (method) {
        Method.SU -> Root.isGranted()
        Method.SHIZUKU -> shizukuReady()
        Method.NONE -> false
    }

    /** Runs [script] via su or Shizuku. Mirrors [Root.run]: exit -1 = no mechanism, -2 = timeout. */
    fun runScript(script: String, timeoutSeconds: Long = 60, method: Method? = null): Root.Result =
        when (available(method)) {
            Method.SU -> Root.run(script, timeoutSeconds)
            Method.SHIZUKU -> runShizuku(script, timeoutSeconds)
            Method.NONE -> Root.Result(-1, "No root (su) and Shizuku is not running/granted")
        }

    @Suppress("DEPRECATION")
    private fun runShizuku(script: String, timeoutSeconds: Long): Root.Result {
        val proc: Process = try {
            // Shizuku.newProcess is not public in the 13.x API; invoke it reflectively (the common pattern).
            val m = Shizuku::class.java.getDeclaredMethod(
                "newProcess", Array<String>::class.java, Array<String>::class.java, String::class.java,
            )
            m.isAccessible = true
            m.invoke(null, arrayOf("sh", "-c", script), null, null) as Process
        } catch (e: Throwable) {
            return Root.Result(-1, e.message ?: "couldn't start a Shizuku shell")
        }
        val out = StringBuilder()
        val reader = thread(isDaemon = true) {
            runCatching { proc.inputStream.bufferedReader().forEachLine { synchronized(out) { out.appendLine(it) } } }
        }
        val errReader = thread(isDaemon = true) {
            runCatching { proc.errorStream.bufferedReader().forEachLine { synchronized(out) { out.appendLine(it) } } }
        }
        if (!proc.waitFor(timeoutSeconds, TimeUnit.SECONDS)) {
            runCatching { proc.destroy() }
            return Root.Result(-2, "Timed out waiting for Shizuku")
        }
        reader.join(2_000); errReader.join(2_000)
        return Root.Result(proc.exitValue(), synchronized(out) { out.toString().trim() })
    }
}
