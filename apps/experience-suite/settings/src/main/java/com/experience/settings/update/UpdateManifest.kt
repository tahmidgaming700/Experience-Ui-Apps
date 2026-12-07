package com.experience.settings.update

import org.json.JSONException
import org.json.JSONObject

/** One release channel entry of the OTA manifest. */
data class ChannelBuild(
    val version: String,
    val buildNumber: String,
    val display: String,
    val date: String,
    val variant: String,
    /** Download URL of the compressed GSI image, or null when no build is published yet. */
    val url: String?,
    val size: Long,
    /** Lower-case hex SHA-256 of the downloaded file. */
    val sha256: String?,
    val changelog: String,
    val bootTested: Boolean,
    /**
     * The same build as a TWRP-installable zip (optional "recovery_zip" object of the
     * manifest). When absent, [UpdateLogic.siblingZipUrl] derives it from [url].
     */
    val recoveryZip: Artifact? = null,
) {
    /** File name used for the download (last URL path segment). */
    val fileName: String? get() = url?.substringBefore('?')?.substringAfterLast('/')?.takeIf { it.isNotBlank() }

    /** The system image download, or null when no build is published. */
    val image: Artifact? get() = if (url != null && sha256 != null) Artifact(url, sha256, size) else null
}

/** One downloadable file: HTTPS URL, lower-case SHA-256, size in bytes (0 = unknown). */
data class Artifact(val url: String, val sha256: String, val size: Long) {
    val fileName: String get() = url.substringBefore('?').substringAfterLast('/').ifBlank { "experience-update.bin" }
    val isZip: Boolean get() = fileName.endsWith(".zip")
}

/** How the user installs a downloaded update. */
enum class InstallMethod(val key: String, val label: String) {
    /** Recovery zip, installed by TWRP through OpenRecoveryScript (needs root). */
    Twrp("twrp", "TWRP"),
    /** System image, flashed from a computer in fastbootd. */
    Fastboot("fastboot", "Fastboot (PC)");

    companion object {
        fun of(key: String?): InstallMethod? = entries.firstOrNull { it.key == key }
    }
}

data class UpdateManifest(
    val schemaVersion: Int,
    val product: String,
    val androidVersion: String,
    val sdk: Int,
    val channels: Map<String, ChannelBuild>,
)

class ManifestException(message: String) : Exception(message)

sealed interface UpdateStatus {
    data class UpToDate(val build: ChannelBuild) : UpdateStatus
    data class Available(val build: ChannelBuild) : UpdateStatus
    /** The channel exists but has no downloadable image (url null). */
    data class NotPublished(val build: ChannelBuild) : UpdateStatus
    data class Error(val message: String) : UpdateStatus
}

/**
 * Parsing and decision logic of the Experience "foundation" updater. Pure (only
 * org.json), unit-tested under Robolectric.
 */
object UpdateLogic {
    const val SUPPORTED_SCHEMA = 1

    /**
     * Live manifests are release assets of the permanent `ota` release, rewritten by CI on
     * every publish. Each build carries its own manifest URL in ro.experience.updater.uri
     * (GSI and device builds differ); this default is the GSI one.
     */
    const val OTA_BASE_URL = "https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/"
    const val DEFAULT_MANIFEST_URL = OTA_BASE_URL + "experience-ui-11-gsi.json"
    /** Manifest of the Android TV GSI (arm32 binder64, Android 11). */
    const val TV_MANIFEST_URL = OTA_BASE_URL + "experience-ui-11-tv.json"

    /** Fallback manifest when the image sets no ro.experience.updater.uri. */
    fun defaultManifestUrl(isTv: Boolean): String = if (isTv) TV_MANIFEST_URL else DEFAULT_MANIFEST_URL

    /**
     * The OTA manifest this device reads, in order:
     *  1. ro.experience.updater.uri ([updaterUri]), written into every Experience image;
     *  2. an Experience build that names its variant (ro.experience.variant) or a build with
     *     ro.build.characteristics containing "tv": the TV manifest for variant "tv" or a tv
     *     build, the phone GSI manifest otherwise;
     *  3. no Experience OTA prop at all (Experience Settings installed on a stock device):
     *     the TV manifest on a television (FEATURE_LEANBACK or UI_MODE_TYPE_TELEVISION,
     *     [deviceIsTv]), the phone GSI manifest on anything else.
     * Phones and tablets have neither leanback nor the television UI mode, so they keep the
     * phone GSI manifest exactly as before.
     */
    fun selectManifestUrl(updaterUri: String, variant: String, characteristics: String, deviceIsTv: Boolean): String {
        updaterUri.trim().takeIf { it.isNotEmpty() }?.let { return it }
        val tvBuild = variant.trim() == "tv" || characteristics.split(',').any { it.trim() == "tv" }
        if (tvBuild) return TV_MANIFEST_URL
        if (variant.isNotBlank()) return DEFAULT_MANIFEST_URL
        return defaultManifestUrl(isTv = deviceIsTv)
    }
    val CHANNELS = listOf("stable", "beta")
    private val SHA256 = Regex("^[0-9a-fA-F]{64}$")

    fun parse(json: String): UpdateManifest {
        val root = try { JSONObject(json) } catch (e: JSONException) { throw ManifestException("The update manifest is not valid JSON") }
        val schema = root.optInt("schema_version", -1)
        if (schema != SUPPORTED_SCHEMA) throw ManifestException("Unsupported manifest schema ($schema); this updater understands version $SUPPORTED_SCHEMA")
        val channelsObj = root.optJSONObject("channels") ?: throw ManifestException("The update manifest has no channels")
        val channels = linkedMapOf<String, ChannelBuild>()
        for (name in channelsObj.keys()) {
            val c = channelsObj.optJSONObject(name) ?: throw ManifestException("Channel \"$name\" is malformed")
            channels[name] = parseChannel(name, c)
        }
        return UpdateManifest(
            schemaVersion = schema,
            product = root.optString("product"),
            androidVersion = root.optString("android_version"),
            sdk = root.optInt("sdk", -1),
            channels = channels,
        )
    }

    private fun parseChannel(name: String, c: JSONObject): ChannelBuild {
        fun req(key: String): String = c.optString(key, "").takeIf { it.isNotBlank() && !c.isNull(key) }
            ?: throw ManifestException("Channel \"$name\" is missing \"$key\"")
        val url = if (c.isNull("url")) null else c.optString("url", "").ifBlank { null }
        val sha = if (c.isNull("sha256")) null else c.optString("sha256", "").ifBlank { null }
        if (url != null) {
            if (!url.startsWith("https://")) throw ManifestException("Channel \"$name\" download must use HTTPS")
            if (sha == null || !SHA256.matches(sha)) throw ManifestException("Channel \"$name\" has no valid SHA-256 checksum")
        }
        return ChannelBuild(
            version = req("version"),
            buildNumber = req("build_number"),
            display = c.optString("display", "").ifBlank { "Experience UI ${req("version")}" },
            date = c.optString("date", ""),
            variant = c.optString("variant", ""),
            url = url,
            size = c.optLong("size", 0L),
            sha256 = sha?.lowercase(),
            changelog = c.optString("changelog", ""),
            bootTested = c.optBoolean("boot_tested", false),
            recoveryZip = c.optJSONObject("recovery_zip")?.let { z ->
                val zu = z.optString("url", "")
                val zs = z.optString("sha256", "")
                if (!zu.startsWith("https://")) throw ManifestException("Channel \"$name\" recovery zip must use HTTPS")
                if (!SHA256.matches(zs)) throw ManifestException("Channel \"$name\" recovery zip has no valid SHA-256 checksum")
                Artifact(zu, zs.lowercase(), z.optLong("size", 0L))
            },
        )
    }

    /**
     * Release pages publish the recovery zip next to the image under the same name
     * (ExperienceUI-1.0.2-arm64_bgS.img.xz -> ExperienceUI-1.0.2-arm64_bgS.zip, with a
     * .zip.sha256 beside it). Null for anything that isn't an HTTPS image URL.
     */
    fun siblingZipUrl(imageUrl: String?): String? {
        val u = imageUrl?.substringBefore('?') ?: return null
        if (!u.startsWith("https://")) return null
        return when {
            u.endsWith(".zip") -> u
            u.endsWith(".img.xz") -> u.removeSuffix(".img.xz") + ".zip"
            u.endsWith(".img") -> u.removeSuffix(".img") + ".zip"
            else -> null
        }
    }

    /** The checksum in a sha256sum-style file ("<hex>  name" or bare hex), lower case. */
    fun parseSha256File(text: String): String? =
        text.trim().split(Regex("\\s+")).firstOrNull()?.takeIf { SHA256.matches(it) }?.lowercase()

    /** Build numbers are designed to sort lexically (e.g. 20250301.1 < 20250402.0). */
    fun isNewer(candidate: String, installed: String): Boolean = candidate > installed

    fun evaluate(manifest: UpdateManifest, channel: String, installedBuild: String, deviceSdk: Int): UpdateStatus {
        if (manifest.sdk != -1 && manifest.sdk != deviceSdk) {
            return UpdateStatus.Error("This manifest is for Android API ${manifest.sdk}; this device runs API $deviceSdk")
        }
        val build = manifest.channels[channel] ?: return UpdateStatus.Error("The \"$channel\" channel isn't published")
        return when {
            build.url == null -> UpdateStatus.NotPublished(build)
            isNewer(build.buildNumber, installedBuild) -> UpdateStatus.Available(build)
            else -> UpdateStatus.UpToDate(build)
        }
    }

    /** One-line summary of a check result for the log ("available build X", "error: ..."). */
    fun describe(status: UpdateStatus): String = when (status) {
        is UpdateStatus.Available -> "available build ${status.build.buildNumber}"
        is UpdateStatus.UpToDate -> "uptodate build ${status.build.buildNumber}"
        is UpdateStatus.NotPublished -> "notpublished build ${status.build.buildNumber}"
        is UpdateStatus.Error -> "error: ${status.message}"
    }

    /**
     * How to install a downloaded update (the app never flashes itself): a device
     * build's recovery zip goes through TWRP / Lineage recovery, a GSI image through
     * fastbootd.
     */
    fun installSteps(compressedName: String, savedTo: String? = null): List<String> {
        if (compressedName.endsWith(".zip")) return recoveryZipSteps(compressedName, savedTo)
        val img = compressedName.removeSuffix(".xz")
        val steps = mutableListOf<String>()
        steps += "Copy $compressedName to a computer with Android platform-tools installed and back up your data."
        if (compressedName.endsWith(".xz")) steps += "Decompress it: xz -d $compressedName (produces $img)."
        steps += "Reboot this device into fastbootd: adb reboot fastboot"
        steps += "Flash the system image: fastboot flash system $img"
        steps += "If you are coming from another ROM or a different base build, wipe data: fastboot -w (this erases all user data)."
        steps += "Reboot: fastboot reboot"
        return steps
    }

    private fun recoveryZipSteps(zipName: String, savedTo: String?): List<String> = listOf(
        "Back up your data. Make sure the battery is above 50%.",
        "Reboot into recovery (TWRP or Lineage recovery): adb reboot recovery, or hold the device's recovery key combination.",
        if (savedTo != null) "In TWRP choose Install and select $zipName in $savedTo."
        else "In TWRP choose Install and select $zipName.",
        "Or from a computer: choose Apply update › Apply from ADB in recovery, then run adb sideload $zipName.",
        "Coming from a different ROM? Wipe data and cache in recovery first (this erases all user data).",
        "Reboot to system. The first boot after an update takes a few minutes.",
    )

    fun hex(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it) }
}
