package com.experience.updater.desktop

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.time.Instant

/** One downloadable file of a release (the ISO, or one part of it). */
data class ReleaseFile(val name: String, val url: String, val size: Long)

/**
 * The installation image of a release: ExperienceDesktopOS-<version>-x86_64.iso as one asset, or,
 * when the ISO was 2 GiB or larger (GitHub's per-asset limit), its parts <iso>.part00, .part01, ...
 * that are joined in order (remaster.sh --split).
 */
data class DesktopImage(val isoName: String, val files: List<ReleaseFile>) {
    val size: Long get() = files.sumOf { it.size }
    val split: Boolean get() = files.size > 1 || files.firstOrNull()?.name != isoName
}

data class DesktopRelease(
    val version: DesktopVersion,
    val tag: String,
    val title: String,
    /** published_at, epoch milliseconds; 0 when missing. */
    val publishedAt: Long,
    /** Release notes as GitHub has them (Markdown). */
    val notes: String,
    val prerelease: Boolean,
    val pageUrl: String,
    val image: DesktopImage,
    /** The release's SHA256SUMS asset. */
    val sums: ReleaseFile,
)

sealed interface DesktopCheckResult {
    /** [latest] is newer than the running version; [current] is null when that is not known. */
    data class Available(val latest: DesktopRelease, val current: DesktopVersion?) : DesktopCheckResult

    /**
     * The running version is the newest published one (or newer); [latest] is the newest published.
     * [keptImage] names an ISO that was downloaded earlier and is still in Downloads (see
     * DesktopDownloads.forgetOutdated); set by the app, not by [DesktopReleases.evaluate].
     */
    data class UpToDate(val latest: DesktopRelease?, val keptImage: String? = null) : DesktopCheckResult

    /** No complete Desktop OS release (with an image and SHA256SUMS) is published. */
    data object NoRelease : DesktopCheckResult

    data class Error(val message: String) : DesktopCheckResult
}

/** What the release's SHA256SUMS says the image must hash to. */
data class ExpectedHashes(val iso: String?, val parts: Map<String, String>) {
    /** True when every byte of the image is covered by at least one checksum. */
    fun covers(image: DesktopImage): Boolean = iso != null || image.files.all { it.name in parts }
}

/**
 * GitHub releases of the repository, read through the public REST API without an account. Pure
 * (org.json only); unit-tested.
 */
object DesktopReleases {
    const val OWNER_REPO = "tahmidgaming700/Experience-Ui-Apps"
    const val API_URL = "https://api.github.com/repos/$OWNER_REPO/releases?per_page=100"
    const val RELEASES_PAGE = "https://github.com/$OWNER_REPO/releases"
    const val TAG_PREFIX = "experience-desktop-os-"
    const val SUMS = "SHA256SUMS"

    private val TAG = Regex("^" + Regex.escape(TAG_PREFIX) + "(\\d{1,6}(?:\\.\\d{1,6}){0,3})$")
    private val PART = Regex("^\\.part(\\d{2,3})$")
    private val HEX64 = Regex("^[0-9a-fA-F]{64}$")

    fun isoName(version: String) = "ExperienceDesktopOS-$version-x86_64.iso"

    /**
     * The Desktop OS releases in [json] (the API's array), newest version first. Drafts, other
     * tags, malformed tags and releases without a complete image or without SHA256SUMS are left
     * out. Pre-releases count: every Desktop OS release so far is one.
     */
    fun parse(json: String): List<DesktopRelease> {
        val arr = try {
            JSONArray(json)
        } catch (e: JSONException) {
            throw IllegalArgumentException("GitHub's answer is not a list of releases")
        }
        val out = mutableListOf<DesktopRelease>()
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            parseRelease(o)?.let(out::add)
        }
        return out.sortedByDescending { it.version }
    }

    private fun parseRelease(o: JSONObject): DesktopRelease? {
        if (o.optBoolean("draft", false)) return null
        val tag = o.optString("tag_name")
        val versionText = TAG.matchEntire(tag)?.groupValues?.get(1) ?: return null
        val version = DesktopVersion.parse(versionText) ?: return null
        val assets = o.optJSONArray("assets") ?: return null
        val files = (0 until assets.length()).mapNotNull { j ->
            val a = assets.optJSONObject(j) ?: return@mapNotNull null
            // "uploaded" is a finished asset; an interrupted upload stays "starter" or "new".
            if (a.has("state") && a.optString("state") != "uploaded") return@mapNotNull null
            val name = a.optString("name")
            val url = a.optString("browser_download_url")
            val size = a.optLong("size", -1)
            if (name.isEmpty() || !url.startsWith("https://") || size <= 0) null else ReleaseFile(name, url, size)
        }
        val image = image(isoName(versionText), files) ?: return null
        val sums = files.firstOrNull { it.name == SUMS } ?: return null
        return DesktopRelease(
            version = version,
            tag = tag,
            title = o.optString("name").ifBlank { "${DesktopOs.PRODUCT} $versionText" },
            publishedAt = o.optString("published_at").takeIf { it.isNotBlank() && it != "null" }
                ?.let { runCatching { Instant.parse(it).toEpochMilli() }.getOrNull() } ?: 0L,
            notes = o.optString("body").takeIf { it != "null" } ?: "",
            prerelease = o.optBoolean("prerelease", false),
            pageUrl = o.optString("html_url").takeIf { it.startsWith("https://") } ?: RELEASES_PAGE,
            image = image,
            sums = sums,
        )
    }

    /** The ISO itself when it is an asset, else its parts .part00, .part01, ... if they are complete. */
    fun image(isoName: String, files: List<ReleaseFile>): DesktopImage? {
        files.firstOrNull { it.name == isoName }?.let { return DesktopImage(isoName, listOf(it)) }
        val parts = files.mapNotNull { f ->
            if (!f.name.startsWith(isoName)) return@mapNotNull null
            PART.matchEntire(f.name.removePrefix(isoName))?.let { it.groupValues[1].toInt() to f }
        }.sortedBy { it.first }
        if (parts.isEmpty()) return null
        // numbered from 0 with no gap and no duplicate
        if (parts.map { it.first } != parts.indices.toList()) return null
        return DesktopImage(isoName, parts.map { it.second })
    }

    /** "<sha256>  <name>" (or "<sha256> *<name>") lines; other lines are ignored. Names as written. */
    fun parseSums(text: String): Map<String, String> {
        val out = linkedMapOf<String, String>()
        for (raw in text.lineSequence()) {
            val line = raw.trimEnd('\r')
            val m = Regex("^([0-9a-fA-F]+) [ *](.+)$").matchEntire(line) ?: continue
            val hash = m.groupValues[1]
            val name = m.groupValues[2].removePrefix("./").trim()
            if (HEX64.matches(hash) && name.isNotEmpty() && '/' !in name) out[name] = hash.lowercase()
        }
        return out
    }

    fun expected(image: DesktopImage, sums: Map<String, String>): ExpectedHashes =
        ExpectedHashes(sums[image.isoName], image.files.mapNotNull { f -> sums[f.name]?.let { f.name to it } }.toMap())

    /** Compares the newest release with the running version. */
    fun evaluate(current: DesktopVersion?, releases: List<DesktopRelease>): DesktopCheckResult {
        val latest = releases.maxByOrNull { it.version } ?: return DesktopCheckResult.NoRelease
        return when {
            current == null -> DesktopCheckResult.Available(latest, null)
            latest.version > current -> DesktopCheckResult.Available(latest, current)
            else -> DesktopCheckResult.UpToDate(latest)
        }
    }

    /**
     * The message for a refused API call. GitHub allows 60 checks an hour per network address
     * without an account and answers 403 or 429 once they are used; X-RateLimit-Reset says when
     * the count starts again (epoch seconds).
     */
    fun httpError(code: Int, rateRemaining: String?, rateReset: String?, nowMillis: Long, formatTime: (Long) -> String): String {
        val limited = code == 429 || (code == 403 && rateRemaining?.trim() == "0")
        if (limited) {
            val reset = rateReset?.trim()?.toLongOrNull()?.times(1000)
            val whenText = if (reset != null && reset > nowMillis) " Try again after ${formatTime(reset)}." else " Try again in an hour."
            return "GitHub limits how often a computer can check without an account, and that limit is used up for now.$whenText"
        }
        return when (code) {
            403 -> "GitHub refused the check (HTTP 403). Try again later."
            404 -> "The release list was not found on GitHub (HTTP 404)."
            in 500..599 -> "GitHub is not answering properly right now (HTTP $code). Try again later."
            else -> "The check failed (HTTP $code)."
        }
    }
}

/** Release notes as simple lines for the screen: no Markdown markup, no HTML comments or images. */
object ReleaseNotes {
    enum class Kind { Heading, Bullet, Text, Blank }
    data class Line(val kind: Kind, val text: String)

    fun lines(markdown: String): List<Line> {
        val text = markdown.replace("\r\n", "\n").replace(Regex("<!--.*?-->", RegexOption.DOT_MATCHES_ALL), "")
        val out = mutableListOf<Line>()
        var fence = false
        for (raw in text.split('\n')) {
            val t = raw.trimEnd()
            if (t.trimStart().startsWith("```")) { fence = !fence; continue }
            val line = if (fence) Line(Kind.Text, t) else classify(t)
            // one blank line at most, none at the start
            if (line.kind == Kind.Blank && (out.isEmpty() || out.last().kind == Kind.Blank)) continue
            out += line
        }
        while (out.isNotEmpty() && out.last().kind == Kind.Blank) out.removeAt(out.size - 1)
        return out
    }

    private fun classify(t: String): Line {
        val s = t.trim()
        if (s.isEmpty()) return Line(Kind.Blank, "")
        Regex("^#{1,6}\\s+(.*)$").matchEntire(s)?.let { return Line(Kind.Heading, inline(it.groupValues[1].trimEnd('#', ' '))) }
        Regex("^[-*+]\\s+(.*)$").matchEntire(s)?.let { return Line(Kind.Bullet, inline(it.groupValues[1])) }
        Regex("^\\d+[.)]\\s+.*$").matchEntire(s)?.let { return Line(Kind.Text, inline(s)) }
        if (Regex("^[-*_]{3,}$").matches(s)) return Line(Kind.Blank, "")
        if (s.startsWith("|")) {
            // table row: cells joined; the separator row is dropped
            if (Regex("^\\|?[\\s:|-]+\\|?$").matches(s)) return Line(Kind.Blank, "")
            return Line(Kind.Text, inline(s.trim('|').split('|').joinToString(" · ") { it.trim() }))
        }
        return Line(Kind.Text, inline(s.removePrefix(">").trim()))
    }

    /** Inline Markdown to plain text: images dropped, links to their text, emphasis and code marks removed. */
    fun inline(s: String): String = s
        .replace(Regex("!\\[[^\\]]*]\\([^)]*\\)"), "")
        .replace(Regex("\\[([^\\]]*)]\\([^)]*\\)"), "$1")
        .replace(Regex("<(https?://[^>]+)>"), "$1")
        .replace(Regex("<[^>]+>"), "")
        .replace(Regex("(\\*\\*|__)(.+?)\\1"), "$2")
        .replace(Regex("(?<![\\w*])\\*(?!\\s)(.+?)(?<!\\s)\\*(?![\\w*])"), "$1")
        .replace("`", "")
        .replace(Regex("\\s{2,}"), " ")
        .trim()
}
