package com.experience.updater.logic

/**
 * Paths as the phone's recovery (ExperienceTWRP) sees them, and the OpenRecoveryScript used by
 * "Install automatically". Pure; unit-tested. Adapted from Experience Settings' OpenRecovery.
 *
 * The JKM-LX2's TWRP cannot decrypt Huawei's file-based encryption, so it can't read internal
 * storage at all: updates must be on the microSD card, which TWRP mounts as /external_sd (its
 * "Apply update from SD card" starts there).
 */
object RecoveryPaths {
    const val EXTERNAL_SD = "/external_sd"

    /** Folder (inside the card) the updater saves to through MediaStore Downloads. */
    const val DOWNLOAD_FOLDER = "Download/ExperienceUpdates"

    /** Folder name used inside the app's own directory on the card (fallback). */
    const val APP_FOLDER = "ExperienceUpdates"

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

    /** The path of [appPath] in TWRP: the card becomes /external_sd, internal storage /data/media. */
    fun recoveryPath(appPath: String): String = removableRelative(appPath)?.let { "$EXTERNAL_SD/$it" } ?: when {
        appPath.startsWith("/storage/emulated/") -> "/data/media/" + appPath.removePrefix("/storage/emulated/")
        appPath.startsWith("/sdcard/") -> "/data/media/0/" + appPath.removePrefix("/sdcard/")
        else -> appPath
    }

    /** True if [appPath] is on the microSD card, so this phone's TWRP can read it. */
    fun readableByRecovery(appPath: String): Boolean = removableRelative(appPath) != null

    /** The folder shown in the install steps for [appPath] ("Download/ExperienceUpdates"). */
    fun folderOnCard(appPath: String): String? = removableRelative(appPath)?.substringBeforeLast('/', "")?.ifEmpty { null }

    /** The OpenRecoveryScript: only installs (no wipe, no reboot), so the result stays on screen. */
    fun script(zipRecoveryPath: String): String {
        require(zipRecoveryPath.startsWith("/") && zipRecoveryPath.none { it == '\n' || it == '\r' }) { "bad path" }
        return "install $zipRecoveryPath\n"
    }

    /**
     * Root shell script: checks the zip at its Android path, writes /cache/recovery/openrecoveryscript
     * (or /data/cache/recovery on a phone without a /cache partition) and reboots to recovery.
     * Each step prints a marker so a failure can be reported. As in Experience Settings, the misc
     * partition node is relabelled first: Huawei Kirin vendors leave it labelled block_device and
     * init may then refuse "reboot recovery".
     */
    fun rootScript(zipRecoveryPath: String, zipAndroidPath: String, reboot: Boolean = true): String {
        val ors = script(zipRecoveryPath)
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
                appendLine("m=\$(readlink -f /dev/block/by-name/misc 2>/dev/null)")
                appendLine("[ -b \"\$m\" ] && chcon u:object_r:misc_block_device:s0 \"\$m\" 2>/dev/null")
                appendLine("svc power reboot recovery 2>/dev/null || reboot recovery")
                appendLine("sleep 20")
                appendLine("echo 'ORS_ERR the system refused to reboot to recovery'")
                appendLine("exit 6")
            }
        }
    }

    /**
     * Root shell script that removes a queued OpenRecoveryScript (both places [rootScript] may
     * write it) and checks that neither is left. Prints ORS_CANCELLED on success.
     */
    fun cancelScript(): String = buildString {
        appendLine("rm -f /cache/recovery/openrecoveryscript /data/cache/recovery/openrecoveryscript")
        appendLine("sync")
        appendLine("if [ -e /cache/recovery/openrecoveryscript ] || [ -e /data/cache/recovery/openrecoveryscript ]; then echo 'ORS_ERR still queued'; exit 7; fi")
        appendLine("echo ORS_CANCELLED")
    }

    fun shellQuote(s: String): String = "'" + s.replace("'", "'\\''") + "'"
}
