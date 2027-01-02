package com.experience.setupwizard.model

/**
 * The EarthOS first-boot setup, step by step. A deliberately short, modern flow:
 * a branded welcome, the essentials (language, network, a screen lock), then the two
 * EarthOS signatures — camera Face Unlock and the Claude-powered EarthOS Intelligence
 * assistant — and a finish summary.
 *
 * [skippable] pages show a "Skip" action. The owner's fingerprint sensor is dead
 * hardware, so there is deliberately NO fingerprint step: Face Unlock (look-to-unlock)
 * takes its place, and the PIN/pattern set on [SECURITY] stays the real credential.
 */
enum class SetupPage(val skippable: Boolean) {
    WELCOME(false),
    LANGUAGE(false),
    NETWORK(true),
    SECURITY(false),
    FACE_UNLOCK(true),
    INTELLIGENCE(true),
    FINISH(false);

    val isFirst get() = this == entries.first()
    val isLast get() = this == entries.last()
}

/**
 * Pure navigation through the [pages] this device shows (a subset of [SetupPage], in
 * enum order, always starting with [SetupPage.WELCOME] and ending with
 * [SetupPage.FINISH]). Holds no Android types, so the whole state machine is unit
 * tested on the JVM with no device.
 */
class SetupFlow(val pages: List<SetupPage>) {
    init {
        require(pages.first() == SetupPage.WELCOME && pages.last() == SetupPage.FINISH) { "flow must run from WELCOME to FINISH" }
        require(pages.zipWithNext().all { (a, b) -> a.ordinal < b.ordinal }) { "pages must be in SetupPage order" }
    }

    operator fun contains(page: SetupPage) = page in pages

    private fun index(page: SetupPage): Int = pages.indexOf(resolve(page))

    /** [page] itself when it is part of this flow, else the next page that is. */
    fun resolve(page: SetupPage): SetupPage = pages.firstOrNull { it.ordinal >= page.ordinal } ?: pages.last()

    fun next(page: SetupPage): SetupPage = pages.getOrElse(index(page) + 1) { pages.last() }
    fun previous(page: SetupPage): SetupPage = pages.getOrElse(index(page) - 1) { pages.first() }

    /** 1-based step number among the pages between Welcome and Finish (both excluded). */
    fun step(page: SetupPage): Int = index(page)

    /** Number of steps counted by [step] (Welcome and Finish are not steps). */
    val stepCount: Int get() = pages.size - 2

    /** Progress in 0..1 for the progress indicator. */
    fun progress(page: SetupPage): Float = (index(page).toFloat() / (pages.size - 1)).coerceIn(0f, 1f)

    /** The saved page [name], mapped into this flow; Welcome when unknown. */
    fun fromName(name: String?): SetupPage =
        SetupPage.entries.firstOrNull { it.name == name }?.let(::resolve) ?: SetupPage.WELCOME

    companion object {
        /**
         * The flow for a device. Face Unlock and EarthOS Intelligence are standalone
         * add-on apps: when one is not installed its step is dropped and the wizard just
         * does not offer it. Both steps are otherwise always present (they carry their own
         * "set up later" fallback), so by default the full seven-step flow is returned.
         */
        fun of(faceUnlock: Boolean = true, intelligence: Boolean = true) = SetupFlow(
            SetupPage.entries.filter {
                (it != SetupPage.FACE_UNLOCK || faceUnlock) && (it != SetupPage.INTELLIGENCE || intelligence)
            },
        )
    }
}
