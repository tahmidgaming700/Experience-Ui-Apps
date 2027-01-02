package com.experience.updater.logic

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/**
 * Parsing of the two OTA manifest schemas. Pure (org.json only); unit-tested under Robolectric.
 *
 * Schema 2 (pixel-experience-jkm-lx2.json, written by scripts/rom/make-pe-manifest.py) is a
 * list of builds per channel, so one file can hold a sequence of OS versions (Pixel Experience
 * 12.1 -> 13 -> ...), each saying which Android versions it installs from:
 *
 * ```
 * { "schema_version": 2, "product": "Pixel Experience", "device": "jkm-lx2",
 *   "channels": { "stable": [ BUILD, ... ], "beta": [ BUILD, ... ] } }
 * BUILD = { "version": "Pixel Experience 13", "android_version": "13", "sdk": 33,
 *           "build_number": "PE13.202612141200", "date": "2026-12-14",
 *           "url": "https://.../X.zip", "size": 123, "sha256": "<64 hex>",
 *           "changelog": "...", "boot_tested": false, "data": "keep" | "erase",
 *           "requires": { "from_sdk": [32, 33],          (must include "sdk")
 *                         "experience_ui": false },     (optional: never offered to EarthOS)
 *           "system_build_date_utc": 1668678761,      (optional)
 *           "self_erasing": true,                     (optional, only with "data": "erase")
 *           "extra_flash": ["..."],                   (optional)
 *           "incremental": { "from_system_build_date_utc": 1668678761,  (optional: delta update)
 *                            "url": "https://.../X-delta.zip", "size": 9, "sha256": "<64 hex>" } }
 * ```
 * "incremental" is a Harmony-signed delta zip (bsdiff from the previous build's system image). The
 * updater offers it, instead of the full zip, to a phone whose ro.system.build.date.utc equals
 * from_system_build_date_utc, and falls back to the full zip if the delta download/verify fails.
 *
 * Schema 1 (experience-ui-<11|12>-jkm-lx2.json, scripts/rom/make-ota-manifest.py) has one
 * build per channel; see the Settings updater's UpdateManifest.kt.
 */
object Manifests {
    const val OTA_BASE_URL = "https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/"
    const val PE_MANIFEST = "pixel-experience-jkm-lx2.json"

    /** Manifest URL of [source] for a device on API [sdk]. */
    fun url(source: Source, sdk: Int): String = OTA_BASE_URL + fileName(source, sdk)

    fun fileName(source: Source, sdk: Int): String = when (source) {
        Source.PixelExperience -> PE_MANIFEST
        // EarthOS 1.x (Android 11) phones read the Android 11 manifest (it offers 2.0);
        // anything newer reads the Android 12 one (2.0), also from Android 13/14 (a downgrade).
        Source.ExperienceUi -> if (sdk <= 30) "experience-ui-11-jkm-lx2.json" else "experience-ui-12-jkm-lx2.json"
    }

    private val SHA256 = Regex("^[0-9a-fA-F]{64}$")

    /** Parses either schema; [expected] is the source the file was fetched for. */
    fun parse(json: String, expected: Source): Manifest {
        val root = try { JSONObject(json) } catch (e: JSONException) { throw ManifestException("The update manifest is not valid JSON") }
        return when (val schema = root.optInt("schema_version", -1)) {
            1 -> parseSchema1(root, expected)
            2 -> parseSchema2(root, expected)
            else -> throw ManifestException("Unsupported manifest schema ($schema); this updater understands versions 1 and 2")
        }
    }

    // ---- schema 2 ---------------------------------------------------------------------------

    private fun parseSchema2(root: JSONObject, source: Source): Manifest {
        val device = root.optString("device", "")
        if (device.isNotEmpty() && device != "jkm-lx2") throw ManifestException("This manifest is for device \"$device\", not jkm-lx2")
        val channels = root.optJSONObject("channels") ?: throw ManifestException("The update manifest has no channels")
        val builds = mutableListOf<OsBuild>()
        for (name in channels.keys()) {
            val list = channels.optJSONArray(name) ?: throw ManifestException("Channel \"$name\" is not a list of builds")
            for (i in 0 until list.length()) {
                val b = list.optJSONObject(i) ?: throw ManifestException("Channel \"$name\" build ${i + 1} is malformed")
                builds += parseBuild2(name, i, b, source)
            }
        }
        val numbers = builds.groupBy { it.channel to it.buildNumber }.filterValues { it.size > 1 }.keys
        if (numbers.isNotEmpty()) throw ManifestException("Channel \"${numbers.first().first}\" lists build ${numbers.first().second} twice")
        return Manifest(2, source, root.optString("product", source.title), builds)
    }

    private fun parseBuild2(channel: String, index: Int, b: JSONObject, source: Source): OsBuild {
        val where = "Channel \"$channel\" build ${index + 1}"
        fun req(key: String): String = (if (b.isNull(key)) "" else b.optString(key, "")).trim().ifEmpty {
            throw ManifestException("$where is missing \"$key\"")
        }
        val url = req("url")
        if (!url.startsWith("https://")) throw ManifestException("$where download must use HTTPS")
        if (!url.substringBefore('?').endsWith(".zip")) throw ManifestException("$where must be a recovery .zip")
        val sha = req("sha256")
        if (!SHA256.matches(sha)) throw ManifestException("$where has no valid SHA-256 checksum")
        val sdk = b.optInt("sdk", -1).takeIf { it > 0 } ?: throw ManifestException("$where has an invalid \"sdk\"")
        val size = b.optLong("size", -1L).takeIf { it >= 0 } ?: throw ManifestException("$where has an invalid \"size\"")
        val data = DataPolicy.of(req("data")) ?: throw ManifestException("$where \"data\" must be \"keep\" or \"erase\"")
        val from = b.optJSONObject("requires")?.optJSONArray("from_sdk")
            ?: throw ManifestException("$where is missing \"requires\": {\"from_sdk\": [...]}")
        val fromSdk = ints(from).takeIf { it.isNotEmpty() && it.all { s -> s > 0 } }
            ?: throw ManifestException("$where has an invalid \"from_sdk\" list")
        // Its own API level must be listed: else it is never recognised as installed, and a later
        // build of the same Android version is never offered to a phone that runs this one.
        if (sdk !in fromSdk) throw ManifestException("$where: \"from_sdk\" must include its own sdk $sdk")
        val requires = b.optJSONObject("requires")!!
        val fromEui = if (requires.has("experience_ui") && !requires.isNull("experience_ui")) {
            requires.opt("experience_ui") as? Boolean ?: throw ManifestException("$where has an invalid \"experience_ui\" requirement")
        } else true
        val date = if (b.has("system_build_date_utc") && !b.isNull("system_build_date_utc")) {
            b.optLong("system_build_date_utc", -1L).takeIf { it > 0 } ?: throw ManifestException("$where has an invalid \"system_build_date_utc\"")
        } else null
        val incremental = b.optJSONObject("incremental")?.let { inc ->
            val iUrl = inc.optString("url", "").trim()
            if (!iUrl.startsWith("https://")) throw ManifestException("$where incremental download must use HTTPS")
            if (!iUrl.substringBefore('?').endsWith("-delta.zip")) throw ManifestException("$where incremental must be a -delta.zip")
            val iSha = inc.optString("sha256", "").trim()
            if (!SHA256.matches(iSha)) throw ManifestException("$where incremental has no valid SHA-256 checksum")
            val iFrom = inc.optLong("from_system_build_date_utc", -1L).takeIf { it > 0 }
                ?: throw ManifestException("$where incremental has an invalid \"from_system_build_date_utc\"")
            val iSize = inc.optLong("size", -1L).takeIf { it >= 0 }
                ?: throw ManifestException("$where incremental has an invalid \"size\"")
            IncrementalDelta(iFrom, iUrl, iSize, iSha.lowercase())
        }
        return OsBuild(
            source = source,
            channel = channel,
            label = req("version"),
            androidVersion = req("android_version"),
            sdk = sdk,
            buildNumber = req("build_number"),
            date = b.optString("date", ""),
            url = url,
            size = size,
            sha256 = sha.lowercase(),
            changelog = b.optString("changelog", ""),
            bootTested = b.optBoolean("boot_tested", false),
            data = data,
            fromSdk = fromSdk,
            experienceUi = false,
            extraFlash = b.optJSONArray("extra_flash")?.let(::strings).orEmpty(),
            systemBuildDateUtc = date,
            selfErasing = data == DataPolicy.Erase && b.optBoolean("self_erasing", false),
            allowFromExperienceUi = fromEui,
            incremental = incremental,
        )
    }

    private fun ints(a: JSONArray): List<Int> = (0 until a.length()).map { a.optInt(it, -1) }
    private fun strings(a: JSONArray): List<String> = (0 until a.length()).mapNotNull { a.optString(it, "").trim().ifEmpty { null } }

    // ---- schema 1 ---------------------------------------------------------------------------

    /**
     * Schema 1: one build per channel. Only a TWRP zip is installable here: the channel's "url"
     * when it is a .zip, else its "recovery_zip". A channel without either (not published, or a
     * GSI image only) is left out.
     *
     * Data: a channel may say "data"; otherwise an EarthOS zip keeps data (its installers
     * never wipe), and the personal pure Pixel Experience build (build number ending ".pe") erases
     * the phone, as its release notes say.
     */
    private fun parseSchema1(root: JSONObject, source: Source): Manifest {
        val rootSdk = root.optInt("sdk", -1)
        val rootAndroid = root.optString("android_version", "")
        val channels = root.optJSONObject("channels") ?: throw ManifestException("The update manifest has no channels")
        val builds = mutableListOf<OsBuild>()
        for (name in channels.keys()) {
            val c = channels.optJSONObject(name) ?: throw ManifestException("Channel \"$name\" is malformed")
            parseChannel1(name, c, source, rootSdk, rootAndroid)?.let { builds += it }
        }
        return Manifest(1, source, root.optString("product", source.title), builds)
    }

    private fun parseChannel1(name: String, c: JSONObject, source: Source, rootSdk: Int, rootAndroid: String): OsBuild? {
        fun req(key: String): String = (if (c.isNull(key)) "" else c.optString(key, "")).trim().ifEmpty {
            throw ManifestException("Channel \"$name\" is missing \"$key\"")
        }
        val buildNumber = req("build_number")
        val url = if (c.isNull("url")) null else c.optString("url", "").ifBlank { null }
        val sha = if (c.isNull("sha256")) null else c.optString("sha256", "").ifBlank { null }
        val zip = c.optJSONObject("recovery_zip")
        val (zipUrl, zipSha, zipSize) = when {
            url != null && url.substringBefore('?').endsWith(".zip") -> Triple(url, sha, c.optLong("size", 0L))
            zip != null -> Triple(zip.optString("url", ""), zip.optString("sha256", ""), zip.optLong("size", 0L))
            else -> return null
        }
        if (!zipUrl.startsWith("https://")) throw ManifestException("Channel \"$name\" download must use HTTPS")
        if (zipSha == null || !SHA256.matches(zipSha)) throw ManifestException("Channel \"$name\" has no valid SHA-256 checksum")
        val sdk = if (c.has("sdk") && !c.isNull("sdk")) {
            c.optInt("sdk", -1).takeIf { it > 0 } ?: throw ManifestException("Channel \"$name\" has an invalid \"sdk\"")
        } else rootSdk.takeIf { it > 0 } ?: throw ManifestException("The update manifest has no \"sdk\"")
        val android = c.optString("android_version", "").trim().ifEmpty { rootAndroid }
        val personalPe = buildNumber.endsWith(".pe")
        val data = c.optString("data", "").takeIf { it.isNotEmpty() }?.let {
            DataPolicy.of(it) ?: throw ManifestException("Channel \"$name\" \"data\" must be \"keep\" or \"erase\"")
        } ?: if (personalPe) DataPolicy.Erase else DataPolicy.Keep
        return OsBuild(
            source = source,
            channel = name,
            label = c.optString("display", "").ifBlank { "EarthOS ${req("version")}" },
            androidVersion = android,
            sdk = sdk,
            buildNumber = buildNumber,
            date = c.optString("date", ""),
            url = zipUrl,
            size = zipSize,
            sha256 = zipSha.lowercase(),
            changelog = c.optString("changelog", ""),
            bootTested = c.optBoolean("boot_tested", false),
            data = data,
            fromSdk = null,
            experienceUi = !personalPe,
            // The personal pure Pixel Experience zip restarts into its recovery and erases the phone itself.
            selfErasing = personalPe && data == DataPolicy.Erase,
        )
    }
}
