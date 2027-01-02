package com.experience.updater.logic

/**
 * Paths as the phone's recovery (ExperienceTWRP) sees them, and the OpenRecoveryScript used by
 * "Install automatically". Pure; unit-tested. Adapted from EarthOS Settings' OpenRecovery.
 *
 * The JKM-LX2's TWRP cannot decrypt Huawei's file-based encryption, so it can't read internal
 * storage at all: updates must be on the microSD card, which TWRP mounts as /external_sd (its
 * "Apply update from SD card" starts there).
 */
object RecoveryPaths {
    /** Which recovery the phone runs: legacy ExperienceTWRP, or Harmony Recovery on EarthOS. */
    enum class Kind { TWRP, HARMONY }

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
     * Each step prints a marker so a failure can be reported. As in EarthOS Settings, the misc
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

    // ── Harmony Recovery (EarthOS) ─────────────────────────────────────────
    // Harmony Recovery is not TWRP: it reads the AOSP-style /cache/recovery/command
    // (--update_package=PATH) on boot, verifies the Harmony signature, installs,
    // clears the command and reboots. Same root + reboot-to-recovery idea as the
    // TWRP path above, different queue file and format.

    /** The /cache/recovery/command contents Harmony Recovery reads. */
    fun harmonyCommand(zipRecoveryPath: String, wipeCache: Boolean = false): String {
        require(zipRecoveryPath.startsWith("/") && zipRecoveryPath.none { it == '\n' || it == '\r' }) { "bad path" }
        return buildString {
            append("--update_package=").append(zipRecoveryPath).append('\n')
            if (wipeCache) append("--wipe_cache\n")
        }
    }

    /**
     * Root shell script for Harmony Recovery: checks the zip, writes
     * /cache/recovery/command (or /data/cache/recovery on a phone without /cache),
     * relabels the misc partition and reboots to recovery. Prints HR_OK / HR_ERR.
     */
    fun harmonyRootScript(zipRecoveryPath: String, zipAndroidPath: String, reboot: Boolean = true, wipeCache: Boolean = false): String {
        val cmd = harmonyCommand(zipRecoveryPath, wipeCache)
        val q = shellQuote(zipAndroidPath)
        return buildString {
            appendLine("[ -f $q ] || { echo 'HR_ERR zip not found at '$q; exit 3; }")
            appendLine("if grep -q ' /cache ' /proc/mounts; then d=/cache/recovery; else d=/data/cache/recovery; fi")
            appendLine("mkdir -p \"\$d\" || { echo \"HR_ERR mkdir \$d\"; exit 4; }")
            appendLine("printf '%s' ${shellQuote(cmd)} > \"\$d/command\" || { echo \"HR_ERR write \$d\"; exit 5; }")
            appendLine("chmod 0644 \"\$d/command\"")
            appendLine("echo \"HR_OK \$d/command\"")
            appendLine("sync")
            if (reboot) {
                appendLine("m=\$(readlink -f /dev/block/by-name/misc 2>/dev/null)")
                appendLine("[ -b \"\$m\" ] && chcon u:object_r:misc_block_device:s0 \"\$m\" 2>/dev/null")
                appendLine("svc power reboot recovery 2>/dev/null || reboot recovery")
                appendLine("sleep 20")
                appendLine("echo 'HR_ERR the system refused to reboot to recovery'")
                appendLine("exit 6")
            }
        }
    }

    /** Removes a queued Harmony command (both places), so recovery installs nothing by itself. */
    fun harmonyCancelScript(): String = buildString {
        appendLine("rm -f /cache/recovery/command /data/cache/recovery/command")
        appendLine("sync")
        appendLine("if [ -e /cache/recovery/command ] || [ -e /data/cache/recovery/command ]; then echo 'HR_ERR still queued'; exit 7; fi")
        appendLine("echo HR_CANCELLED")
    }

    // ── Multi-zip install (the Altura set, flashed by the NORMAL recovery) ──────
    // The Altura install flashes SEVERAL signed zips in order through the same recovery the
    // PE/EarthOS install uses — the installer, every rootfs part, then the Switch-to-Altura zip —
    // never Internet Recovery. The app downloads and verifies each zip to the microSD card first
    // (Downloader), then queues one install command listing them in order; the recovery checks
    // each Harmony signature and installs them in turn. No wipe, no reboot loop. The Altura kernel
    // .img rides along on the card but is NOT in this list: the recovery's zip install can't flash
    // a raw .img, so the installer / to-altura zip writes it to the kernel partition. Nothing here
    // is boot-tested.

    /** OpenRecoveryScript (TWRP / Harmony Recovery) that installs several zips in order. */
    fun scriptMulti(zipRecoveryPaths: List<String>): String {
        require(zipRecoveryPaths.isNotEmpty()) { "no zips to install" }
        return buildString { for (p in zipRecoveryPaths) append(script(p)) }
    }

    /** Harmony /cache/recovery/command that installs several zips in order (one directive each). */
    fun harmonyCommandMulti(zipRecoveryPaths: List<String>): String {
        require(zipRecoveryPaths.isNotEmpty()) { "no zips to install" }
        return buildString { for (p in zipRecoveryPaths) append(harmonyCommand(p)) }
    }

    /**
     * Root shell script for [kind]: checks that each zip exists at its Android path, writes the
     * queue file (the TWRP OpenRecoveryScript or the Harmony command) listing every zip in order,
     * relabels the misc partition and reboots to recovery. Same queue files and ORS_OK/ORS_ERR
     * (or HR_OK/HR_ERR) markers as the single-zip [rootScriptFor], so [cancelScriptFor] /
     * [okMarker] / [cancelledMarker] apply unchanged. [zipRecoveryPaths] and [zipAndroidPaths]
     * are parallel lists in install order.
     */
    fun rootScriptMultiFor(
        kind: Kind,
        zipRecoveryPaths: List<String>,
        zipAndroidPaths: List<String>,
        reboot: Boolean = true,
    ): String {
        require(zipRecoveryPaths.isNotEmpty() && zipRecoveryPaths.size == zipAndroidPaths.size) { "mismatched zip lists" }
        val harmony = kind == Kind.HARMONY
        val queue = if (harmony) "command" else "openrecoveryscript"
        val content = if (harmony) harmonyCommandMulti(zipRecoveryPaths) else scriptMulti(zipRecoveryPaths)
        val err = if (harmony) "HR_ERR" else "ORS_ERR"
        val ok = okMarker(kind)
        return buildString {
            for (p in zipAndroidPaths) {
                val q = shellQuote(p)
                appendLine("[ -f $q ] || { echo '$err zip not found at '$q; exit 3; }")
            }
            appendLine("if grep -q ' /cache ' /proc/mounts; then d=/cache/recovery; else d=/data/cache/recovery; fi")
            appendLine("mkdir -p \"\$d\" || { echo \"$err mkdir \$d\"; exit 4; }")
            appendLine("printf '%s' ${shellQuote(content)} > \"\$d/$queue\" || { echo \"$err write \$d\"; exit 5; }")
            appendLine("chmod 0644 \"\$d/$queue\"")
            appendLine("echo \"$ok \$d/$queue\"")
            appendLine("sync")
            if (reboot) {
                appendLine("m=\$(readlink -f /dev/block/by-name/misc 2>/dev/null)")
                appendLine("[ -b \"\$m\" ] && chcon u:object_r:misc_block_device:s0 \"\$m\" 2>/dev/null")
                appendLine("svc power reboot recovery 2>/dev/null || reboot recovery")
                appendLine("sleep 20")
                appendLine("echo '$err the system refused to reboot to recovery'")
                appendLine("exit 6")
            }
        }
    }

    // ── Kind-dispatched helpers so the caller stays recovery-agnostic ──────

    fun rootScriptFor(kind: Kind, zipRecoveryPath: String, zipAndroidPath: String, reboot: Boolean = true): String =
        when (kind) {
            Kind.TWRP -> rootScript(zipRecoveryPath, zipAndroidPath, reboot)
            Kind.HARMONY -> harmonyRootScript(zipRecoveryPath, zipAndroidPath, reboot)
        }

    fun cancelScriptFor(kind: Kind): String = when (kind) {
        Kind.TWRP -> cancelScript()
        Kind.HARMONY -> harmonyCancelScript()
    }

    /** The success marker the kind's rootScript prints once the install is queued. */
    fun okMarker(kind: Kind): String = if (kind == Kind.HARMONY) "HR_OK" else "ORS_OK"

    /** The marker the kind's cancelScript prints once the queue is cleared. */
    fun cancelledMarker(kind: Kind): String = if (kind == Kind.HARMONY) "HR_CANCELLED" else "ORS_CANCELLED"

    fun shellQuote(s: String): String = "'" + s.replace("'", "'\\''") + "'"

    /**
     * Root one-liner to reboot straight into recovery (no install queued). Tries the gentlest
     * route first (svc), then the property, then the plain command. Prints RB_OK before the
     * reboot takes the shell down (the marker may not be read if the reboot is immediate).
     */
    fun rebootRecoveryScript(): String = buildString {
        appendLine("echo RB_OK")
        appendLine("sync")
        appendLine("svc power reboot recovery 2>/dev/null || setprop sys.powerctl reboot,recovery 2>/dev/null || reboot recovery")
    }
}
