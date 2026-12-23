package com.experience.updater.logic

/**
 * Is this the Huawei Y9 2019 (JKM-LX2)? Pure; unit-tested.
 *
 * On a GSI the system partition reports a generic model ("mainline", "phhgsi_arm64_ab", or a
 * Pixel when a base spoofs it), so the identity comes from the vendor/odm properties (EMUI 9.1's
 * vendor: model JKM-LX2, device HWJKM-H, board JKM) and from the SoC (ro.hardware /
 * Build.HARDWARE = kirin710). A JKM name on a different SoC is not trusted.
 *
 * Any JKM model with the Kirin 710 is accepted: Huawei ships one EMUI vendor image for the JKM
 * family, so the vendor may report another JKM variant (JKM-LX1, -LX3, -AL00...) on the owner's
 * JKM-LX2, and the zips themselves accept any JKM device. When the reported model is not
 * JKM-LX2 the result carries a [Result.notice] (builds are made for the JKM-LX2) instead of a
 * refusal.
 *
 * Since 1.1: Huawei's vendor image is often per SoC rather than per phone, and the owner's
 * JKM-LX2 on a Pixel Experience GSI reports no JKM name anywhere, only "kirin710" (even in
 * identity properties such as ro.product.vendor.device / ro.product.board). A phone that reports
 * the Kirin 710 and no JKM name is therefore accepted with a [Result.notice] that the updater
 * cannot tell it from the other Kirin 710 phones, and that the builds are only for the Y9 2019.
 * The owner reports that "kirin710" is the code name of the Bangladeshi / global JKM-LX2 (JKM is the
 * Chinese variant's), so it is shown as [KIRIN_LABEL], with a short notice about other Kirin 710
 * phones. It is still refused when a property names another product: a Huawei/Honor model code (MAR-LX1A,
 * JSN-L21, INE-LX1r, HRY-LX1MEB...) in an identity property, or a Huawei device code (HWMAR) in a
 * vendor/odm/board one.
 *
 * The device tree ([DEVICE_TREE_KEYS], e.g. /proc/device-tree/hisi,product_name) is optional,
 * best-effort, positive-only evidence: it is never required, a JKM name there counts like a JKM
 * property, and another product's code there only adds a notice ([DT_OTHER_TITLE]) and evidence,
 * never a refusal: what the owner's kernel writes there is unknown, and a refusal could not be
 * overridden.
 *
 * Refused: no JKM name and no Kirin 710; a JKM name (or a Kirin 710 name) on another SoC.
 */
object DeviceGate {
    const val UNSUPPORTED = "This updater only supports the Huawei Y9 2019 (JKM-LX2)"
    const val MODEL = "JKM-LX2"
    const val LABEL = "Huawei Y9 2019 (JKM-LX2)"
    const val KIRIN_LABEL = "Huawei Y9 2019 (JKM-LX2, Kirin 710)"
    const val OTHER_JKM_TITLE = "Not reported as a JKM-LX2"
    const val KIRIN_TITLE = "Reported as Kirin 710"
    const val DT_OTHER_TITLE = "The device tree names another model"

    /** Properties read for the identity, vendor and odm first (the system ones are generic on a GSI). */
    val IDENTITY_KEYS = listOf(
        "ro.product.vendor.model", "ro.product.vendor.device", "ro.product.vendor.name", "ro.product.vendor.board",
        "ro.product.odm.model", "ro.product.odm.device", "ro.product.odm.name",
        "ro.product.board", "ro.product.model", "ro.product.device", "ro.product.name", "ro.build.product",
    )

    /** SoC properties; Build.HARDWARE is ro.hardware. */
    val SOC_KEYS = listOf("ro.hardware", "ro.board.platform", "ro.boot.hardware", "ro.soc.model")

    /**
     * Device-tree files, read by DeviceInfo without root when the system lets an app read them
     * (often it does not). Keys are "dt:" + the file name under /proc/device-tree.
     */
    val DEVICE_TREE_KEYS = listOf("dt:hisi,product_name", "dt:hisi,boardname", "dt:model")

    const val SOC = "kirin710"

    /**
     * [notice]: shown above everything else when [supported] but not clearly a JKM-LX2, under
     * [noticeTitle]. [evidence]: the reported values behind the decision ("key=value").
     */
    data class Result(
        val supported: Boolean,
        val message: String,
        val evidence: List<String>,
        val notice: String? = null,
        val noticeTitle: String = OTHER_JKM_TITLE,
        /** True on Experience Desktop OS: refused as a phone, handled by the Desktop OS mode. */
        val desktop: Boolean = false,
    )

    /** Set by Experience Desktop OS (scripts/desktopos/remaster.sh); see [evaluate]. */
    const val DESKTOP_VERSION_KEY = "ro.experience.desktop.version"

    private val JKM = Regex("^(HW)?JKM([-_ ].*)?$", RegexOption.IGNORE_CASE)
    private val JKM_DT = Regex("^(HW)?(JKM|Jackman)([-_ ,].*)?$", RegexOption.IGNORE_CASE)
    private val JKM_MODEL = Regex("^JKM-[A-Z]{1,3}\\d+.*$", RegexOption.IGNORE_CASE)

    /** The Kirin 710's names: kirin710 (ro.hardware, ro.board.platform), Hi6260 (HiSilicon part number). */
    private val KIRIN_710 = Regex("^(kirin[ _-]?710|hi6260)$", RegexOption.IGNORE_CASE)

    /**
     * A Huawei/Honor model code (MAR-LX1A, JSN-L21, SNE-LX1, INE-LX1r, HRY-LX1MEB, JSN-AL00a,
     * HRY-AL00Ta, JKM-AL00...): an upper-case three-letter prefix as Huawei writes them, then up to
     * three letters of either case after the number; narrow on purpose so GSI names (AOSP-ARM64,
     * four letters) never match.
     */
    private val HUAWEI_MODEL = Regex("^[A-Z]{3}-[A-Z]{1,2}\\d{1,2}[A-Za-z]{0,3}$")

    /** The same in the device tree, where a variant suffix may follow (MAR_LX1A_VN1). */
    private val HUAWEI_MODEL_DT = Regex("^[A-Z]{3}[-_][A-Z]{1,2}\\d{1,2}[A-Za-z]{0,3}([-_ ,].*)?$")

    /** A Huawei device code (HWMAR, HWJSN-H...), trusted only from vendor/odm/board properties. */
    private val HUAWEI_CODE = Regex("^HW[A-Z]{3}(-[A-Z]{1,2})?$")

    private fun isVendorSide(key: String) = ".vendor." in key || ".odm." in key || key == "ro.product.board"

    fun isKirin710(value: String) = KIRIN_710.matches(value.trim())

    /**
     * [props]: property name to value (blank = unknown), plus the optional [DEVICE_TREE_KEYS].
     * [hardware]: Build.HARDWARE.
     */
    fun evaluate(props: Map<String, String>, hardware: String): Result {
        // Experience Desktop OS: never a phone, whatever else it reports (the Desktop OS mode of
        // the app checks Desktop OS releases instead; see com.experience.updater.desktop).
        props[DESKTOP_VERSION_KEY]?.trim()?.takeIf { it.isNotEmpty() }?.let { v ->
            return Result(false, "$UNSUPPORTED. This is Experience Desktop OS $v: phone builds and recovery installs are never offered on it.", listOf("$DESKTOP_VERSION_KEY=$v"), desktop = true)
        }
        val identity = IDENTITY_KEYS.mapNotNull { k -> props[k]?.trim()?.takeIf { it.isNotEmpty() }?.let { k to it } }
        val tree = DEVICE_TREE_KEYS.mapNotNull { k -> props[k]?.trim()?.takeIf { it.isNotEmpty() }?.let { k to it } }
        val jkm = identity.filter { JKM.matches(it.second) } + tree.filter { JKM_DT.matches(it.second) }
        val socValues = (SOC_KEYS.mapNotNull { props[it]?.trim() } + hardware.trim()).filter { it.isNotEmpty() }
        val socKirin = socValues.any { isKirin710(it) }
        val kirinNamed = (identity + tree).filter { isKirin710(it.second) }
        val socEvidence = socValues.distinct().map { "soc=$it" }

        // Another product's code in the device tree: a notice, never a refusal (see the class doc).
        val dtOther = tree.firstOrNull { !JKM_DT.matches(it.second) && HUAWEI_MODEL_DT.matches(it.second) }
        val result = if (jkm.isEmpty()) kirinOnly(identity, tree, socValues, socKirin, kirinNamed, socEvidence)
        else withJkm(jkm, socValues, socKirin, socEvidence)
        return if (dtOther == null || !result.supported) result else withDeviceTreeNotice(result, dtOther)
    }

    private fun withDeviceTreeNotice(result: Result, other: Pair<String, String>): Result {
        val shown = "${other.first}=${other.second}"
        val dt = "This phone's device tree (${other.first.removePrefix("dt:")}) names ${other.second}, not a JKM model. " +
            "The updater cannot tell what that value means on this phone's kernel, so it does not refuse the phone. " +
            "The builds are made only for the Huawei Y9 2019 (JKM-LX2): install them only if this phone is one."
        return result.copy(
            evidence = if (shown in result.evidence) result.evidence else result.evidence + shown,
            notice = listOfNotNull(dt, result.notice).joinToString("\n\n"),
            noticeTitle = DT_OTHER_TITLE,
        )
    }

    private fun withJkm(jkm: List<Pair<String, String>>, socValues: List<String>, socKirin: Boolean, socEvidence: List<String>): Result {
        val evidence = jkm.map { "${it.first}=${it.second}" } + socEvidence
        val models = jkm.filter { it.first.endsWith(".model") || it.first.endsWith(".name") || it.first.endsWith("_name") }
            .map { it.second.uppercase() }.filter { JKM_MODEL.matches(it) }
        if (!socKirin && socValues.isNotEmpty()) {
            return Result(false, "$UNSUPPORTED. This phone reports a JKM model but SoC ${socValues.first()}, not the Kirin 710.", evidence)
        }
        if (models.isNotEmpty() && models.none { it.startsWith(MODEL) }) {
            return Result(
                true, "Huawei Y9 2019 (${models.first()})", evidence,
                notice = "This phone reports ${models.first()}. The builds are made for the JKM-LX2 (the same Huawei Y9 2019 / " +
                    "Enjoy 9 Plus hardware family; Huawei's shared vendor may report another JKM model). They have not been tried on any phone.",
            )
        }
        return Result(true, LABEL, evidence)
    }

    /** No JKM name anywhere: accepted (with a notice) only for a Kirin 710 that names no other product. */
    private fun kirinOnly(
        identity: List<Pair<String, String>>,
        tree: List<Pair<String, String>>,
        socValues: List<String>,
        socKirin: Boolean,
        kirinNamed: List<Pair<String, String>>,
        socEvidence: List<String>,
    ): Result {
        val named = kirinNamed.map { "${it.first}=${it.second}" }
        if (!socKirin && kirinNamed.isEmpty()) {
            return Result(false, "$UNSUPPORTED. This phone doesn't report a JKM model.", socEvidence)
        }
        if (!socKirin && socValues.isNotEmpty()) {
            return Result(false, "$UNSUPPORTED. This phone reports kirin710 but SoC ${socValues.first()}, not the Kirin 710.", named + socEvidence)
        }
        val other = identity.firstOrNull { (k, v) ->
            !isKirin710(v) && (HUAWEI_MODEL.matches(v) || (isVendorSide(k) && HUAWEI_CODE.matches(v)))
        }
        if (other != null) {
            return Result(
                false, "$UNSUPPORTED. This phone reports ${other.second}, not a JKM model.",
                listOf("${other.first}=${other.second}") + named + socEvidence,
            )
        }
        val chip = (socValues + kirinNamed.map { it.second }).firstOrNull { isKirin710(it) } ?: SOC
        val evidence = named + tree.filter { !isKirin710(it.second) }.map { "${it.first}=${it.second}" } + socEvidence
        return Result(
            true, KIRIN_LABEL, evidence,
            notice = "This phone reports Kirin 710 ($chip): the Huawei Y9 2019 (JKM-LX2) sold in Bangladesh and other " +
                "global markets reports this code name, while JKM is the Chinese variant's. Other phones with the same chip " +
                "(such as the Honor 8X, P30 lite, Mate 20 lite or nova 3i) report it too and are not supported: the builds are made " +
                "only for the Huawei Y9 2019 (JKM-LX2), so don't install them on any other Kirin 710 phone. " +
                "The installers check the phone's partitions and vendor before they write anything. They have not been tried on any phone.",
            noticeTitle = KIRIN_TITLE,
        )
    }
}
