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
        removableRelative(appPath) != null -> "$EXTERNAL_SD/" + removableRelative(appPath)
        appPath.startsWith("/storage/emulated/") -> "/data/media/" + appPath.removePrefix("/storage/emulated/")
        appPath.startsWith("/sdcard/") -> "/data/media/0/" + appPath.removePrefix("/sdcard/")
        appPath.startsWith("/data/user/0/") -> "/data/data/" + appPath.removePrefix("/data/user/0/")
        else -> appPath
    }

    /**
     * Where TWRP mounts the microSD card ("/external_sd" in the JKM twrp.flags and most other
     * TWRP builds). TWRP mounts all storage before an ORS install and, if the zip isn't at the
     * given path, looks for the same relative path on its other storage.
     */
    const val EXTERNAL_SD = "/external_sd"

    /**
     * The path of [appPath] inside its removable volume (/storage/<uuid>/... or
     * /mnt/media_rw/<uuid>/...), or null if it isn't on one.
     */
    fun removableRelative(appPath: String): String? {
        val rest = when {
            appPath.startsWith("/storage/") -> appPath.removePrefix("/storage/")
            appPath.startsWith("/mnt/media_rw/") -> appPath.removePrefix("/mnt/media_rw/")
            else -> return null
        }
        val volume = rest.substringBefore('/')
        if (volume.isEmpty() || volume in setOf("emulated", "self", "sdcard0") || '/' !in rest) return null
        return rest.substringAfter('/').takeIf { it.isNotEmpty() }
    }

    /**
     * True if TWRP must decrypt /data to read [appPath]. Builds without decryption (like the
     * JKM ExperienceTWRP) can't, on a phone with file-based encryption.
     */
    fun needsDataDecryption(appPath: String): Boolean = recoveryPath(appPath).startsWith("/data/")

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
     * Root shell script: checks the zip (at [zipAndroidPath], its path in Android), writes the ORS file where TWRP looks for it and
     * reboots into recovery. A device with a real /cache partition gets
     * /cache/recovery; one without (most A/B devices) gets /data/cache/recovery, which
     * TWRP uses as /cache there. Each step prints a marker so a failure can be reported.
     */
    fun rootScript(zipRecoveryPath: String, reboot: Boolean = true, zipAndroidPath: String = zipRecoveryPath): String {
        val ors = script(zipRecoveryPath)
        // Checked in Android, where TWRP's /external_sd doesn't exist.
        val q = shellQuote(zipAndroidPath)
        return buildString {
            appendLine("[ -f $q ] || { echo 'ORS_ERR zip not found at '$q; exit 3; }")
            appendLine("if grep -q ' /cache ' /proc/mounts; then d=/cache/recovery; else d=/data/cache/recovery; fi")
            appendLine("mkdir -p \"\$d\" || { echo \"ORS_ERR mkdir \$d\"; exit 4; }")
            appendLine("printf '%s' ${shellQuote(ors)} > \"\$d/openrecoveryscript\" || { echo \"ORS_ERR write \$d\"; exit 5; }")
            appendLine("chmod 0644 \"\$d/openrecoveryscript\"")
            appendLine("echo \"ORS_OK \$d/openrecoveryscript\"")
            appendLine("sync")
            if (reboot) {
                // Android 11's init writes "boot-recovery" to misc before rebooting to
                // recovery and silently cancels the reboot if it can't. Some vendors (Huawei
                // Kirin, e.g. JKM-LX2) leave misc labeled block_device, which init may not
                // write under the GSI's policy. Relabel the node (tmpfs, reset at boot).
                appendLine("m=\$(readlink -f /dev/block/by-name/misc 2>/dev/null)")
                appendLine("[ -b \"\$m\" ] && chcon u:object_r:misc_block_device:s0 \"\$m\" 2>/dev/null")
                appendLine("svc power reboot recovery 2>/dev/null || reboot recovery")
                // Still running after this means init refused the reboot.
                appendLine("sleep 20")
                appendLine("echo 'ORS_ERR the system refused to reboot to recovery'")
                appendLine("exit 6")
            }
        }
    }

    /** Single-quotes [s] for sh. */
    fun shellQuote(s: String): String = "'" + s.replace("'", "'\\''") + "'"
}
