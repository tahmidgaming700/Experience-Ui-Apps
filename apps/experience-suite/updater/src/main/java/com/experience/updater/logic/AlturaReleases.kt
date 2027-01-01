package com.experience.updater.logic

import org.json.JSONArray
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
 * One flashable part of an Altura install (a rootfs part, the installer, or a switch zip): the
 * signed artifact the updater downloads to the microSD card and the normal Harmony Recovery
 * flashes. [label] is the human name ("Rootfs part 1"); [size] is 0 when the manifest didn't give one.
 */
data class AlturaArtifact(
    val label: String,
    val url: String,
    val size: Long,
    val sha256: String?,
)

/** The shared device kernel image (schema 2): one [release] string, fetched with the rootfs. */
data class AlturaKernel(
    val release: String,
    val url: String,
    val size: Long,
    val sha256: String?,
)

/**
 * One published Altura Mobile build for an edition. Altura is a full Linux (Droidian/Debian)
 * phone OS that REPLACES Android; the updater downloads the heavy rootfs to the microSD card and
 * the NORMAL Harmony Recovery flashes it, so this is a guided flash, not a silent OTA.
 *
 * Schema 2 carries the full flashable set: the [installer] zip, [rootfs] (one or more parts), the
 * [toAltura] / [toAndroid] switch zips, and the shared [kernel]. On a schema-1 manifest only the
 * installer is present (the switch zips and rootfs are empty/null), so an old manifest still reads.
 */
data class AlturaBuild(
    val edition: AlturaEdition,
    val version: String,
    val date: String,
    val installer: AlturaArtifact,
    val rootfs: List<AlturaArtifact> = emptyList(),
    val toAltura: AlturaArtifact? = null,
    val toAndroid: AlturaArtifact? = null,
    val kernel: AlturaKernel? = null,
) {
    // Back-compat accessors for the UI / older call sites (url/size/sha of the installer & switches).
    val installerUrl: String get() = installer.url
    val installerSize: Long get() = installer.size
    val installerSha256: String? get() = installer.sha256
    val toAlturaUrl: String? get() = toAltura?.url
    val toAndroidUrl: String? get() = toAndroid?.url

    /** The shared kernel image as a downloadable artifact (label names its release), or null. */
    fun kernelArtifact(): AlturaArtifact? = kernel?.let {
        AlturaArtifact(label = "Kernel ${it.release}".trim(), url = it.url, size = it.size, sha256 = it.sha256)
    }

    /**
     * Everything "Install all" downloads to the card, in order: the installer, every rootfs part,
     * the kernel image, then the Switch-to-Altura zip (when published). The kernel rides along but
     * is NOT in [flashZips]: the recovery's zip install can't flash a raw .img, so the installer /
     * to-altura zip writes it to the kernel partition.
     */
    fun downloadSet(): List<AlturaArtifact> = buildList {
        add(installer)
        addAll(rootfs)
        kernelArtifact()?.let { add(it) }
        toAltura?.let { add(it) }
    }

    /** The zips flashed, in order, via the normal recovery's `install` OpenRecoveryScript (no raw .img). */
    fun flashZips(): List<AlturaArtifact> = buildList {
        add(installer)
        addAll(rootfs)
        toAltura?.let { add(it) }
    }
}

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
 * Schema 2 (the full flashable set) - falls back to schema 1 (installer only) when
 * `schema_version` < 2 or the new fields are absent, so an old manifest still reads:
 *
 * ```
 * { "schema_version": 2, "product": "Altura OS Mobile", "device": "jkm-lx2",
 *   "kernel": { "release": "4.9.148-altura-os", "url": "...kernel.img", "size": 1, "sha256": "<hex>" },
 *   "editions": { "phosh": {
 *       "version": "1.1", "date": "2026-12-30",
 *       "installer": { "url": "...install.zip", "size": 1, "sha256": "<hex>" },
 *       "rootfs": [ { "name": "part1", "url": "...rootfs-part1.zip", "size": 1, "sha256": "<hex>" } ],
 *       "to_altura":  { "url": "...to-altura.zip",  "size": 1, "sha256": "<hex>" },
 *       "to_android": { "url": "...to-android.zip", "size": 1, "sha256": "<hex>" },
 *       "url": "...install.zip", "size": 1, "sha256": "<hex>"   // legacy (schema-1) installer
 *   }, "plasma": { ... rootfs has part1 AND part2 ... } } }
 * ```
 *
 * Schema 1:
 * ```
 * { "schema_version": 1, "product": "Altura OS Mobile", "device": "jkm-lx2",
 *   "editions": { "phosh": { "version": "2.0", "date": "...", "url": "...install.zip",
 *                            "size": 1, "sha256": "<hex>" }, "plasma": { ... } } }
 * ```
 */
object AlturaReleases {
    const val MANIFEST = "altura-mobile-jkm-lx2.json"

    fun url(base: String = Manifests.OTA_BASE_URL): String = base + MANIFEST

    private val SHA256 = Regex("^[0-9a-fA-F]{64}$")

    /** A validated sha256 ("" -> null), or throws when the field is present but not 64 hex. */
    private fun shaOf(o: JSONObject, who: String): String? {
        val sha = o.optString("sha256", "").trim().takeIf { it.isNotEmpty() } ?: return null
        if (!SHA256.matches(sha)) throw ManifestException("Altura $who: sha256 is not 64 hex")
        return sha
    }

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
        // Shared across editions; only on schema 2. Absent/blank -> null (schema-1 fallback).
        val kernel = root.optJSONObject("kernel")?.takeIf { it.optString("url", "").trim().isNotEmpty() }?.let { k ->
            AlturaKernel(
                release = k.optString("release", "").trim(),
                url = k.optString("url", "").trim(),
                size = k.optLong("size", 0L),
                sha256 = shaOf(k, "kernel"),
            )
        }
        val eds = root.optJSONObject("editions") ?: throw ManifestException("The Altura manifest has no editions")
        val out = LinkedHashMap<AlturaEdition, AlturaBuild>()
        for (ed in AlturaEdition.entries) {
            val o = eds.optJSONObject(ed.key) ?: continue
            val version = o.optString("version", "").trim()
            if (version.isEmpty()) continue
            // Installer: the schema-2 "installer" object if present, else the legacy top-level
            // url/size/sha256 (which schema 1 has, and schema 2 keeps for back-compat).
            val installerObj = o.optJSONObject("installer")
            val installer = AlturaArtifact(
                label = "Installer",
                url = (installerObj?.optString("url") ?: o.optString("url", "")).trim(),
                size = installerObj?.optLong("size", 0L) ?: o.optLong("size", 0L),
                sha256 = shaOf(installerObj ?: o, "${ed.display} installer"),
            )
            out[ed] = AlturaBuild(
                edition = ed,
                version = version,
                date = o.optString("date", "").trim(),
                installer = installer,
                rootfs = parseRootfs(ed, o.optJSONArray("rootfs")),
                toAltura = switchArtifact(ed, o.optJSONObject("to_altura"), "Switch to Altura", "to_altura"),
                toAndroid = switchArtifact(ed, o.optJSONObject("to_android"), "Switch to Android", "to_android"),
                kernel = kernel,
            )
        }
        return out
    }

    /** rootfs[] -> one artifact per part, labelled "Rootfs part N" in manifest order. */
    private fun parseRootfs(ed: AlturaEdition, arr: JSONArray?): List<AlturaArtifact> {
        if (arr == null) return emptyList()
        val out = ArrayList<AlturaArtifact>(arr.length())
        for (i in 0 until arr.length()) {
            val p = arr.optJSONObject(i) ?: continue
            val url = p.optString("url", "").trim()
            if (url.isEmpty()) continue
            out += AlturaArtifact(
                label = "Rootfs part ${i + 1}",
                url = url,
                size = p.optLong("size", 0L),
                sha256 = shaOf(p, "${ed.display} rootfs part ${i + 1}"),
            )
        }
        return out
    }

    /**
     * A to_altura / to_android switch zip object as a downloadable artifact (url/size/sha256), or
     * null when absent/blank. [who] names it in the manifest (for the sha error), [label] is shown.
     */
    private fun switchArtifact(ed: AlturaEdition, o: JSONObject?, label: String, who: String): AlturaArtifact? {
        val url = o?.optString("url", "")?.trim()?.takeIf { it.isNotEmpty() } ?: return null
        return AlturaArtifact(
            label = label,
            url = url,
            size = o.optLong("size", 0L),
            sha256 = shaOf(o, "${ed.display} $who"),
        )
    }
}
