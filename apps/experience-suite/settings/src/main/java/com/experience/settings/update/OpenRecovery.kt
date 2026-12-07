package com.experience.settings.update

/**
 * TWRP's OpenRecoveryScript (ORS): a text file of recovery commands that TWRP runs on
 * boot, from /cache/recovery/openrecoveryscript. Writing it needs root (the cache
 * directory belongs to system:cache), which is why this path goes through [Root].
 *
 * Pure string logic here; unit-tested.
 */
object OpenRecovery {
    /**
     * The path of [appPath] as TWRP sees it. TWRP mounts /data, not the FUSE view of
     * shared storage, so /storage/emulated/N/... becomes /data/media/N/... .
     */
    fun recoveryPath(appPath: String): String = when {
        appPath.startsWith("/storage/emulated/") -> "/data/media/" + appPath.removePrefix("/storage/emulated/")
        appPath.startsWith("/sdcard/") -> "/data/media/0/" + appPath.removePrefix("/sdcard/")
        appPath.startsWith("/data/user/0/") -> "/data/data/" + appPath.removePrefix("/data/user/0/")
        else -> appPath
    }

    /**
     * The OpenRecoveryScript. It only installs: no wipes, and no reboot, so the result of
     * the installer (including its "use fastbootd" message on dynamic-partition devices)
     * stays on screen in TWRP until the user taps Reboot System.
     */
    fun script(zipRecoveryPath: String): String {
        require(zipRecoveryPath.startsWith("/") && zipRecoveryPath.none { it == '\n' || it == '\r' }) { "bad path" }
        return "install $zipRecoveryPath\n"
    }

    /**
     * Root shell script: checks the zip, writes the ORS file where TWRP looks for it and
     * reboots into recovery. A device with a real /cache partition gets
     * /cache/recovery; one without (most A/B devices) gets /data/cache/recovery, which
     * TWRP uses as /cache there. Each step prints a marker so a failure can be reported.
     */
    fun rootScript(zipRecoveryPath: String, reboot: Boolean = true): String {
        val ors = script(zipRecoveryPath)
        val q = shellQuote(zipRecoveryPath)
        return buildString {
            appendLine("[ -f $q ] || { echo 'ORS_ERR zip not found at '$q; exit 3; }")
            appendLine("if grep -q ' /cache ' /proc/mounts; then d=/cache/recovery; else d=/data/cache/recovery; fi")
            appendLine("mkdir -p \"\$d\" || { echo \"ORS_ERR mkdir \$d\"; exit 4; }")
            appendLine("printf '%s' ${shellQuote(ors)} > \"\$d/openrecoveryscript\" || { echo \"ORS_ERR write \$d\"; exit 5; }")
            appendLine("chmod 0644 \"\$d/openrecoveryscript\"")
            appendLine("echo \"ORS_OK \$d/openrecoveryscript\"")
            appendLine("sync")
            if (reboot) appendLine("svc power reboot recovery 2>/dev/null || reboot recovery")
        }
    }

    /** Single-quotes [s] for sh. */
    fun shellQuote(s: String): String = "'" + s.replace("'", "'\\''") + "'"
}
