package com.experience.setupwizard.model

/** Every setup page, in order. [skippable] pages show a "Skip" action. */
enum class SetupPage(val skippable: Boolean) {
    WELCOME(false),
    LANGUAGE(false),
    REGION(false),
    ACCESSIBILITY(false),
    WIFI(true),
    // Where stock Android signs in to Google: right after the network. Only part of the
    // flow on devices with Google Play services (see GoogleAccountStep).
    GOOGLE_ACCOUNT(true),
    DATE_TIME(false),
    PRIVACY(false),
    COPY_DATA(true),
    ACCOUNTS(true),
    NAVIGATION(false),
    DONE(false);

    val isFirst get() = this == entries.first()
    val isLast get() = this == entries.last()
}

/**
 * Pure navigation through the [pages] this device shows (a subset of [SetupPage], in
 * enum order, always starting with Welcome and ending with Done).
 */
class SetupFlow(val pages: List<SetupPage>) {
    init {
        require(pages.first() == SetupPage.WELCOME && pages.last() == SetupPage.DONE) { "flow must run from WELCOME to DONE" }
        require(pages.zipWithNext().all { (a, b) -> a.ordinal < b.ordinal }) { "pages must be in SetupPage order" }
    }

    operator fun contains(page: SetupPage) = page in pages

    private fun index(page: SetupPage): Int = pages.indexOf(resolve(page))

    /** [page] itself when it is part of this flow, else the next page that is. */
    fun resolve(page: SetupPage): SetupPage = pages.firstOrNull { it.ordinal >= page.ordinal } ?: pages.last()

    fun next(page: SetupPage): SetupPage = pages.getOrElse(index(page) + 1) { pages.last() }
    fun previous(page: SetupPage): SetupPage = pages.getOrElse(index(page) - 1) { pages.first() }

    /** 1-based step number among the pages between Welcome and Done. */
    fun step(page: SetupPage): Int = index(page)

    /** Number of steps counted by [step] (Welcome and Done are not steps). */
    val stepCount: Int get() = pages.size - 2

    /** Progress in 0..1 for the progress indicator. */
    fun progress(page: SetupPage): Float = (index(page).toFloat() / (pages.size - 1)).coerceIn(0f, 1f)

    /** The saved page [name], mapped into this flow; Welcome when unknown. */
    fun fromName(name: String?): SetupPage =
        SetupPage.entries.firstOrNull { it.name == name }?.let(::resolve) ?: SetupPage.WELCOME

    companion object {
        /** The flow for a device; [googleAccount] adds the Google sign-in step. */
        fun of(googleAccount: Boolean) = SetupFlow(SetupPage.entries.filter { it != SetupPage.GOOGLE_ACCOUNT || googleAccount })
    }
}
