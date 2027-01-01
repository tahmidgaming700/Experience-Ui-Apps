package com.experience.updater.logic

/**
 * What is installed, as far as the updater can tell.
 *
 * [buildNumber] is known when the system says it (ro.experience.build.number on EarthOS),
 * when the updater recorded installing it ([InstallRecords]), or when a manifest build carries
 * this system's ro.system.build.date.utc ([Selection.identify]). Pure Pixel Experience has no
 * build-number property of its own, hence the other two.
 */
data class Installed(
    val sdk: Int,
    val isExperienceUi: Boolean,
    val buildNumber: String?,
    /** ro.system.build.date.utc (seconds), 0 when unknown. */
    val systemDateUtc: Long,
)

enum class OfferKind {
    /** Same Android version, newer build of the same line. */
    Update,

    /** Newer Android version. */
    Upgrade,

    /** Same Android version, the other line (EarthOS <-> pure Pixel Experience). */
    Switch,

    /** Older Android version: needs a factory data reset. */
    Downgrade,
}

data class Offer(
    val build: OsBuild,
    val kind: OfferKind,
    /** The user must erase data (Factory data reset in recovery, or the build does it itself). */
    val eraseData: Boolean,
    /** Why data is erased, for the warning; null when it is kept. */
    val eraseReason: String?,
    /** True when the updater could not tell which build is installed and offers the newest. */
    val installedUnknown: Boolean,
    /**
     * The build's incremental delta applies to this phone: it has a delta whose
     * from_system_build_date_utc equals the installed ro.system.build.date.utc, so the updater can
     * download the small delta instead of the full zip (falling back to the full one on failure).
     */
    val deltaApplicable: Boolean = false,
)

sealed interface CheckResult {
    data class Available(val offer: Offer) : CheckResult

    /** Nothing newer. [current] is the channel's build that is installed, when known. */
    data class UpToDate(val current: OsBuild?, val note: String) : CheckResult

    /** The channel has no installable build. */
    data class NotPublished(val channel: String) : CheckResult
    data class Error(val message: String) : CheckResult
}

/**
 * Build selection. Pure; unit-tested.
 *
 * For the chosen channel the updater keeps the builds that may be installed from the running
 * API level (schema 2 "requires.from_sdk"; schema 1 has no such list) and, on EarthOS, only
 * those not marked "requires.experience_ui": false; classifies each against
 * the installed system and offers:
 *  1. the newest same-version Update (same line, same Android version);
 *  2. else a staged Upgrade: the EARLIEST build of the next Android version up (the lowest sdk
 *     above the installed one), i.e. its first security patch, not the newest — so Pixel
 *     Experience 12.1 is offered the first Pixel Experience 13, and later 13 patches then arrive
 *     as Updates;
 *  3. else the newest Switch (same Android version, the other line);
 *  4. else nothing, when the installed build is current;
 *  5. else the newest Downgrade (an older Android version, which needs a factory data reset).
 *
 * Same Android version, same line: newer means a higher build number than the installed one;
 * without a known build number, a later ro.system.build.date.utc ([OsBuild.systemBuildDateUtc]);
 * without either, the build is offered and flagged [Offer.installedUnknown].
 */
object Selection {
    /** The build number of the installed system if some manifest build is exactly it. */
    fun identify(installed: Installed, known: List<OsBuild>): String? {
        if (installed.systemDateUtc <= 0) return null
        return known.firstOrNull {
            it.systemBuildDateUtc == installed.systemDateUtc && it.sdk == installed.sdk && it.experienceUi == installed.isExperienceUi
        }?.buildNumber
    }

    /**
     * [known] are extra builds (e.g. from the Pixel Experience manifest while the EarthOS
     * source is chosen) used only to recognise the installed build.
     */
    fun evaluate(manifest: Manifest, channel: String, device: Installed, known: List<OsBuild> = emptyList()): CheckResult {
        val builds = manifest.channel(channel)
        if (builds.isEmpty()) return CheckResult.NotPublished(channel)
        val installed = device.copy(buildNumber = device.buildNumber ?: identify(device, manifest.builds + known))
        val applicable = builds.filter {
            (it.fromSdk == null || installed.sdk in it.fromSdk) && (it.allowFromExperienceUi || !installed.isExperienceUi)
        }
        if (applicable.isEmpty()) {
            return CheckResult.UpToDate(null, "No ${channelName(channel)} build of ${manifest.source.title} installs from Android API ${installed.sdk}.")
        }
        val current = applicable.firstOrNull { it.buildNumber == installed.buildNumber }
        val offers = applicable.filter { it !== current }.mapNotNull { classify(it, installed) }
        val order = compareBy<Offer>({ it.build.sdk }, { it.build.buildNumber })
        // A newer build of the same line and Android version (Update): the newest one.
        offers.filter { it.kind == OfferKind.Update }.maxWithOrNull(order)?.let { return CheckResult.Available(it) }
        // Staged upgrade: step to the NEXT Android version up (the lowest sdk above the installed
        // one), at its EARLIEST build (its first security patch), not the newest — so Pixel
        // Experience 12.1 is offered the first Pixel Experience 13, and later 13 patches then
        // arrive as Updates.
        val upgrades = offers.filter { it.kind == OfferKind.Upgrade }
        if (upgrades.isNotEmpty()) {
            val nextSdk = upgrades.minOf { it.build.sdk }
            upgrades.filter { it.build.sdk == nextSdk }.minWithOrNull(compareBy { it.build.buildNumber })
                ?.let { return CheckResult.Available(it) }
        }
        // Same Android version, the other line (Switch): the newest.
        offers.filter { it.kind == OfferKind.Switch }.maxWithOrNull(order)?.let { return CheckResult.Available(it) }
        if (current != null) return CheckResult.UpToDate(current, "${current.label} (${current.buildNumber}) is installed.")
        offers.filter { it.kind == OfferKind.Downgrade }.maxWithOrNull(order)?.let { return CheckResult.Available(it) }
        return CheckResult.UpToDate(null, "You have the newest ${channelName(channel)} build of ${manifest.source.title}.")
    }

    /** An [Offer] for [b], or null when it is not newer than what is installed. */
    fun classify(b: OsBuild, installed: Installed): Offer? {
        val kind = when {
            b.sdk < installed.sdk -> OfferKind.Downgrade
            b.sdk > installed.sdk -> OfferKind.Upgrade
            b.experienceUi != installed.isExperienceUi -> OfferKind.Switch
            installed.buildNumber != null -> if (b.buildNumber > installed.buildNumber) OfferKind.Update else return null
            b.systemBuildDateUtc != null && installed.systemDateUtc > 0 ->
                if (b.systemBuildDateUtc > installed.systemDateUtc) OfferKind.Update else return null
            else -> OfferKind.Update
        }
        val unknown = kind == OfferKind.Update && installed.buildNumber == null &&
            (b.systemBuildDateUtc == null || installed.systemDateUtc <= 0)
        val reason = when {
            kind == OfferKind.Downgrade ->
                "This goes back from Android API ${installed.sdk} to ${androidName(b)} (API ${b.sdk}). Going back to an older Android version needs a factory data reset: everything on the phone's internal storage, apps and accounts is erased. The microSD card is kept."
            b.data == DataPolicy.Erase ->
                "This build erases the phone: internal storage, apps and accounts. The microSD card is kept."
            else -> null
        }
        // The delta patches FROM the installed system image: offer it only when the phone's
        // ro.system.build.date.utc is exactly the delta's from_system_build_date_utc.
        val deltaApplicable = b.incremental?.let { installed.systemDateUtc > 0 && installed.systemDateUtc == it.fromSystemBuildDateUtc } ?: false
        return Offer(b, kind, eraseData = reason != null, eraseReason = reason, installedUnknown = unknown, deltaApplicable = deltaApplicable)
    }

    fun androidName(b: OsBuild): String = b.androidVersion.takeIf { it.isNotBlank() }?.let { "Android $it" } ?: "Android API ${b.sdk}"

    fun channelName(channel: String): String = if (channel == Channels.BETA) "beta" else "stable"
}
