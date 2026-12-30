package com.experience.updater.system

import android.os.Build
import com.experience.design.system.SystemInfo
import com.experience.updater.desktop.DesktopOs
import com.experience.updater.desktop.DesktopSystem
import com.experience.updater.logic.DeviceGate
import com.experience.updater.logic.RecoveryPaths
import java.io.File

/**
 * What the running system says about itself. Reads system properties through
 * [SystemInfo.prop] (android.os.SystemProperties; readable by a normal app for these
 * properties) and, as a fallback for vendor identity on a GSI, the vendor/odm build.prop files.
 */
object DeviceInfo {
    private val VENDOR_PROP_FILES = listOf("/vendor/build.prop", "/vendor/odm/etc/build.prop", "/odm/etc/build.prop", "/odm/build.prop")

    /** Identity and SoC properties for [DeviceGate]: getprop first, then the vendor/odm files. */
    fun gateProps(): Map<String, String> {
        val keys = DeviceGate.IDENTITY_KEYS + DeviceGate.SOC_KEYS
        val out = keys.associateWith { SystemInfo.prop(it).trim() }.toMutableMap()
        if (keys.any { out[it].isNullOrEmpty() }) {
            for (f in VENDOR_PROP_FILES) {
                val props = readPropFile(File(f))
                for (k in keys) if (out[k].isNullOrEmpty()) props[k]?.let { out[k] = it }
            }
        }
        for (k in DeviceGate.DEVICE_TREE_KEYS) deviceTree(k.removePrefix("dt:"))?.let { out[k] = it }
        return out
    }

    /**
     * Which recovery this build ships, so the root install writes the right queue file:
     * Harmony Recovery on EarthOS/Harmony (ro.harmony.manufacturer=Harmony, or ro.harmony.recovery=1),
     * otherwise the legacy ExperienceTWRP OpenRecoveryScript. Pure helper for the unit test.
     */
    internal fun recoveryKindFor(harmonyManufacturer: String, harmonyRecovery: String): RecoveryPaths.Kind =
        if (harmonyManufacturer.trim().equals("Harmony", ignoreCase = true) || harmonyRecovery.trim() == "1")
            RecoveryPaths.Kind.HARMONY else RecoveryPaths.Kind.TWRP

    fun recoveryKind(): RecoveryPaths.Kind =
        recoveryKindFor(SystemInfo.prop("ro.harmony.manufacturer"), SystemInfo.prop("ro.harmony.recovery"))

    private val DEVICE_TREE_DIRS = listOf(File("/proc/device-tree"), File("/sys/firmware/devicetree/base"))

    /**
     * Best effort: a device-tree string (/proc/device-tree/<name>, NUL-terminated) when an
     * ordinary app may read it. SELinux usually denies it; then null, and the gate does without.
     * Only printable ASCII up to 256 bytes is returned. [dirs] is for the unit test.
     */
    internal fun deviceTree(name: String, dirs: List<File> = DEVICE_TREE_DIRS): String? {
        for (dir in dirs) {
            val value = try {
                val f = File(dir, name)
                if (!f.isFile || !f.canRead() || f.length() > 256) null
                else String(f.readBytes(), Charsets.UTF_8).split('\u0000').firstOrNull { it.isNotBlank() }?.trim()
            } catch (_: Exception) {
                null
            }
            if (!value.isNullOrEmpty() && value.all { it.code in 0x20..0x7e }) return value
        }
        return null
    }

    /** /system/build.prop, read once: where the Desktop OS image writes its two properties. */
    private val systemBuildProp: Map<String, String> by lazy { readPropFile(File("/system/build.prop")) }

    /**
     * A Desktop OS property: getprop first; if that reads nothing (hidden-API or SELinux limits on
     * the reflection), the line in /system/build.prop. Empty when neither has it.
     */
    private fun desktopProp(key: String): String =
        SystemInfo.prop(key).trim().ifEmpty { systemBuildProp[key].orEmpty() }

    /**
     * EarthOS S Desktop (ro.experience.desktop.version is set), or null on a phone. A property
     * the app cannot read in either place counts as unset, so a phone never ends up in Desktop OS mode.
     */
    val desktop: DesktopSystem? get() = DesktopOs.detect(::desktopProp)

    fun gate(): DeviceGate.Result =
        DeviceGate.evaluate(gateProps() + (DesktopOs.VERSION_PROP to desktopProp(DesktopOs.VERSION_PROP)), Build.HARDWARE ?: "")

    private fun readPropFile(f: File): Map<String, String> = runCatching {
        if (!f.canRead()) return emptyMap()
        f.readLines().asSequence()
            .map { it.trim() }
            .filter { it.isNotEmpty() && !it.startsWith("#") && '=' in it }
            .associate { it.substringBefore('=').trim() to it.substringAfter('=').trim() }
    }.getOrDefault(emptyMap())

    val sdk: Int get() = Build.VERSION.SDK_INT
    val androidVersion: String get() = Build.VERSION.RELEASE ?: ""

    /** ro.system.build.date.utc (seconds since 1970), falling back to ro.build.date.utc; 0 if unknown. */
    val systemDateUtc: Long
        get() = SystemInfo.prop("ro.system.build.date.utc").toLongOrNull()
            ?: SystemInfo.prop("ro.build.date.utc").toLongOrNull()
            ?: (Build.TIME / 1000).takeIf { it > 0 } ?: 0L

    val isExperienceUi: Boolean get() = SystemInfo.prop("ro.experience.version").isNotBlank()
    val experienceBuildNumber: String get() = SystemInfo.prop("ro.experience.build.number")

    /** Shown build name: EarthOS's display version, Pixel Experience's, else ro.build.display.id. */
    val buildName: String
        get() = SystemInfo.prop("ro.experience.display.version").ifBlank { null }
            ?: SystemInfo.prop("org.pixelexperience.version.display").ifBlank { null }
            ?: Build.DISPLAY ?: ""

    /** The OS the phone runs, e.g. "EarthOS 2.0", "Pixel Experience 12.1". */
    val base: String
        get() = baseName(
            experienceDisplay = SystemInfo.prop("ro.experience.display.version"),
            experienceVersion = SystemInfo.prop("ro.experience.version"),
            peDisplay = SystemInfo.prop("org.pixelexperience.version.display"),
            peVersion = SystemInfo.prop("org.pixelexperience.version"),
            android = androidVersion,
        )

    /** Pure part of [base]; unit-tested. */
    fun baseName(experienceDisplay: String, experienceVersion: String, peDisplay: String, peVersion: String, android: String): String {
        if (experienceVersion.isNotBlank()) return experienceDisplay.ifBlank { "EarthOS $experienceVersion" }
        // PixelExperience_treble_arm64_bvN-12.1-20221117-0952-UNOFFICIAL -> 12.1
        Regex("-(\\d+(?:\\.\\d+)?)-\\d{8}").find(peDisplay)?.let { return "Pixel Experience ${it.groupValues[1]}" }
        if (peVersion.isNotBlank() || peDisplay.isNotBlank()) return "Pixel Experience"
        return "Android $android"
    }
}
