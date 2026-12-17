package com.experience.desktopkit.logic

/**
 * Experience colours. The accent seeds are the light (M3 tone 40) accents of
 * scripts/rom/gen-accent-overlays.py PALETTE; the mark and wallpaper tones come from
 * scripts/rom/generate-assets.py (INDIGO / VIOLET / TEAL / CORAL / NEUTRAL).
 */
object Palette {
    const val INDIGO_80: Int = 0xFFBAC3FF.toInt()
    const val VIOLET_80: Int = 0xFFDDB8FF.toInt()
    const val TEAL_80: Int = 0xFF53DBC9.toInt()
    const val CORAL_80: Int = 0xFFFFB4A5.toInt()
    const val INDIGO_30: Int = 0xFF293CA0.toInt()
    const val INDIGO_20: Int = 0xFF08218A.toInt()
    const val NEUTRAL_6: Int = 0xFF121318.toInt()

    /** An accent the user can pick: [seed] becomes the Material You system palette seed. */
    data class Accent(val name: String, val seed: Int)

    val ACCENTS: List<Accent> = listOf(
        Accent("Indigo", 0xFF4355B9.toInt()),
        Accent("Azure", 0xFF00639B.toInt()),
        Accent("Teal", 0xFF006A60.toInt()),
        Accent("Violet", 0xFF7444AA.toInt()),
        Accent("Rose", 0xFFA2335F.toInt()),
        Accent("Coral", 0xFFA73A26.toInt()),
    )

    /** The accent whose seed is [rgb] (alpha ignored), if it is one of ours. */
    fun accentOf(rgb: Int?): Accent? = rgb?.let { c -> ACCENTS.firstOrNull { (it.seed and 0xFFFFFF) == (c and 0xFFFFFF) } }
}
