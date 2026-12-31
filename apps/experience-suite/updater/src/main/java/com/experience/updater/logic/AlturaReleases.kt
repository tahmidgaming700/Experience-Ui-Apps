package com.experience.updater.logic

import org.json.JSONException
import org.json.JSONObject

/** The two Altura Mobile shells, built from one Droidian/Debian base. */
enum class AlturaEdition(val key: String, val display: String) {
    Phosh("phosh", "Phosh"),
    Plasma("plasma", "Plasma Mobile");

    companion object {
        fun of(key: String?): AlturaEdition = entries.firstOrNull { it.key == key } ?: Phosh
    }
}

/**
 * One published Altura Mobile build for an edition. Altura is a full Linux (Droidian/Debian)
 * phone OS that REPLACES Android; the heavy rootfs is fetched and flashed by Harmony Internet
 * Recovery, so this is a guided flash, not a silent OTA. [installerUrl] is the small installer
 * zip on the release (the recovery recipe), when published.
 */
data class AlturaBuild(
    val edition: AlturaEdition,
    val version: String,
    val date: String,
    val installerUrl: String,
    val installerSize: Long,
    val installerSha256: String?,
)

/** What the Altura lane knows right now. */
sealed interface AlturaState {
    data object Idle : AlturaState
    data object Loading : AlturaState

    /** The manifest was read; [builds] holds whichever editions are published. */
    data class Loaded(val builds: Map<AlturaEdition, AlturaBuild>) : AlturaState

    /** The manifest is not published yet (no Altura build to offer). */
    data object NotPublished : AlturaState
    data class Error(val message: String) : AlturaState
}

/**
 * Parsing of the Altura OTA manifest (altura-mobile-jkm-lx2.json, written by
 * scripts/altura/make-altura-ota-manifest.py from the altura-mobile release). Pure; unit-tested.
 *
 * ```
 * { "schema_version": 1, "product": "Altura OS Mobile", "device": "jkm-lx2",
 *   "editions": { "phosh":  { "version": "2.0", "date": "2026-12-30",
 *                             "url": "https://.../AlturaOS-Mobile-Y9-2.0-phosh-install.zip",
 *                             "size": 32376, "sha256": "<64 hex>" },
 *                 "plasma": { ... } } }
 * ```
 */
object AlturaReleases {
    const val MANIFEST = "altura-mobile-jkm-lx2.json"

    fun url(base: String = Manifests.OTA_BASE_URL): String = base + MANIFEST

    private val SHA256 = Regex("^[0-9a-fA-F]{64}$")

    /** Parse the manifest to the build for each edition that is present (empty map = nothing yet). */
    fun parse(json: String): Map<AlturaEdition, AlturaBuild> {
        val root = try {
            JSONObject(json)
        } catch (e: JSONException) {
            throw ManifestException("The Altura manifest is not valid JSON")
        }
        val device = root.optString("device", "")
        if (device.isNotEmpty() && device != "jkm-lx2") {
            throw ManifestException("This Altura manifest is for device \"$device\", not jkm-lx2")
        }
        val eds = root.optJSONObject("editions") ?: throw ManifestException("The Altura manifest has no editions")
        val out = LinkedHashMap<AlturaEdition, AlturaBuild>()
        for (ed in AlturaEdition.entries) {
            val o = eds.optJSONObject(ed.key) ?: continue
            val version = o.optString("version", "").trim()
            if (version.isEmpty()) continue
            val sha = o.optString("sha256", "").trim().takeIf { it.isNotEmpty() }
            if (sha != null && !SHA256.matches(sha)) throw ManifestException("Altura ${ed.display}: sha256 is not 64 hex")
            out[ed] = AlturaBuild(
                edition = ed,
                version = version,
                date = o.optString("date", "").trim(),
                installerUrl = o.optString("url", "").trim(),
                installerSize = o.optLong("size", 0L),
                installerSha256 = sha,
            )
        }
        return out
    }
}
