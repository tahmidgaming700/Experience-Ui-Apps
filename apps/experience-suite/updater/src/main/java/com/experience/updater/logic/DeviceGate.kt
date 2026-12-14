package com.experience.updater.logic

/**
 * Is this the Huawei Y9 2019 (JKM-LX2)? Pure; unit-tested.
 *
 * On a GSI the system partition reports a generic model ("mainline", "phhgsi_arm64_ab", or a
 * Pixel when a base spoofs it), so the identity comes from the vendor/odm properties (EMUI 9.1's
 * vendor: model JKM-LX2, device HWJKM-H, board JKM) and from the SoC (ro.hardware /
 * Build.HARDWARE = kirin710). The Kirin 710 alone is not enough (many Huawei/Honor phones use
 * it), and a JKM name on a different SoC is not trusted either.
 *
 * Any JKM model with the Kirin 710 is accepted: Huawei ships one EMUI vendor image for the JKM
 * family, so the vendor may report another JKM variant (JKM-LX1, -LX3, -AL00...) on the owner's
 * JKM-LX2, and the zips themselves accept any JKM device. When the reported model is not
 * JKM-LX2 the result carries a [Result.notice] (builds are made for the JKM-LX2) instead of a
 * refusal. Only no JKM name at all, or a JKM name on another SoC, is refused.
 */
object DeviceGate {
    const val UNSUPPORTED = "This updater only supports the Huawei Y9 2019 (JKM-LX2)"
    const val MODEL = "JKM-LX2"

    /** Properties read for the identity, vendor and odm first (the system ones are generic on a GSI). */
    val IDENTITY_KEYS = listOf(
        "ro.product.vendor.model", "ro.product.vendor.device", "ro.product.vendor.name", "ro.product.vendor.board",
        "ro.product.odm.model", "ro.product.odm.device", "ro.product.odm.name",
        "ro.product.board", "ro.product.model", "ro.product.device", "ro.product.name", "ro.build.product",
    )

    /** SoC properties; Build.HARDWARE is ro.hardware. */
    val SOC_KEYS = listOf("ro.hardware", "ro.board.platform", "ro.boot.hardware", "ro.soc.model")

    const val SOC = "kirin710"

    /** [notice]: shown above everything else when [supported] but not clearly a JKM-LX2. */
    data class Result(val supported: Boolean, val message: String, val evidence: List<String>, val notice: String? = null)

    private val JKM = Regex("^(HW)?JKM([-_ ].*)?$", RegexOption.IGNORE_CASE)
    private val JKM_MODEL = Regex("^JKM-[A-Z]{1,3}\\d+.*$", RegexOption.IGNORE_CASE)

    /** [props]: property name to value (blank = unknown). [hardware]: Build.HARDWARE. */
    fun evaluate(props: Map<String, String>, hardware: String): Result {
        val identity = IDENTITY_KEYS.mapNotNull { k -> props[k]?.trim()?.takeIf { it.isNotEmpty() }?.let { k to it } }
        val jkm = identity.filter { JKM.matches(it.second) }
        val socValues = (SOC_KEYS.mapNotNull { props[it]?.trim() } + hardware.trim()).filter { it.isNotEmpty() }
        val kirin = socValues.any { it.equals(SOC, ignoreCase = true) }
        val evidence = jkm.map { "${it.first}=${it.second}" } + socValues.distinct().map { "soc=$it" }
        if (jkm.isEmpty()) return Result(false, "$UNSUPPORTED. This phone doesn't report a JKM model.", evidence)
        val models = jkm.filter { it.first.endsWith(".model") || it.first.endsWith(".name") }
            .map { it.second.uppercase() }.filter { JKM_MODEL.matches(it) }
        if (!kirin && socValues.isNotEmpty()) {
            return Result(false, "$UNSUPPORTED. This phone reports a JKM model but SoC ${socValues.first()}, not the Kirin 710.", evidence)
        }
        if (models.isNotEmpty() && models.none { it.startsWith(MODEL) }) {
            return Result(
                true, "Huawei Y9 2019 (${models.first()})", evidence,
                notice = "This phone reports ${models.first()}. The builds are made for the JKM-LX2 (the same Huawei Y9 2019 / " +
                    "Enjoy 9 Plus hardware family; Huawei's shared vendor may report another JKM model). They have not been tried on any phone.",
            )
        }
        return Result(true, "Huawei Y9 2019 (JKM-LX2)", evidence)
    }
}
