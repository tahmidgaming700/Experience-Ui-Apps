package com.experience.updater

/** GitHub REST API answers (GET /repos/.../releases), trimmed to the fields the updater reads. */
object DesktopFixtures {
    private const val DL = "https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download"

    private fun asset(tag: String, name: String, size: Long, state: String = "uploaded") =
        """{"name": "$name", "size": $size, "state": "$state", "browser_download_url": "$DL/$tag/$name"}"""

    private fun release(tag: String, assets: List<String>, draft: Boolean = false, pre: Boolean = true, body: String = "Notes", published: String? = "2026-12-22T23:02:48Z") =
        """{"tag_name": "$tag", "name": "Experience Desktop OS - $tag", "draft": $draft, "prerelease": $pre,
           "published_at": ${published?.let { "\"$it\"" } ?: "null"}, "html_url": "https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/tag/$tag",
           "body": ${org.json.JSONObject.quote(body)}, "assets": [${assets.joinToString(",")}]}"""

    const val ISO_10 = "ExperienceDesktopOS-1.0-x86_64.iso"
    const val ISO_101 = "ExperienceDesktopOS-1.0.1-x86_64.iso"

    val NOTES_101 = """
        # Experience Desktop OS 1.0.1

        <!-- internal -->
        ## What changed
        - **Experience Updater** is preinstalled, with a Desktop OS mode.
        - See [the guide](https://example.invalid/guide) and `SHA256SUMS`.

        | Asset | What |
        |---|---|
        | ExperienceDesktopOS-1.0.1-x86_64.iso | the image |

        > Not tested on a real PC.
    """.trimIndent()

    /** 1.0 (one ISO), 1.0.1 (two parts) and releases that must be ignored. */
    fun releases(): String = "[" + listOf(
        release("experience-updater-1.1", listOf(asset("experience-updater-1.1", "ExperienceUpdater-1.1.apk", 9_000_000), asset("experience-updater-1.1", "SHA256SUMS", 100)), pre = false),
        release("experience-desktop-os-1.0", listOf(asset("experience-desktop-os-1.0", ISO_10, 1_782_216_704), asset("experience-desktop-os-1.0", "SHA256SUMS", 1899))),
        release(
            "experience-desktop-os-1.0.1",
            listOf(
                asset("experience-desktop-os-1.0.1", "$ISO_101.part01", 900_000_000),
                asset("experience-desktop-os-1.0.1", "$ISO_101.part00", 2_097_152_000),
                asset("experience-desktop-os-1.0.1", "SHA256SUMS", 1950),
                asset("experience-desktop-os-1.0.1", "ExperienceDesktopOS-1.0.1-NOTICE.txt", 10_000),
            ),
            body = NOTES_101,
        ),
        // a draft (not visible without an account anyway), a malformed tag, one without SHA256SUMS,
        // one with a missing part, one whose ISO upload did not finish
        release("experience-desktop-os-9.0", listOf(asset("experience-desktop-os-9.0", "ExperienceDesktopOS-9.0-x86_64.iso", 1), asset("experience-desktop-os-9.0", "SHA256SUMS", 1)), draft = true),
        release("experience-desktop-os-1.2-beta", listOf(asset("experience-desktop-os-1.2-beta", "ExperienceDesktopOS-1.2-beta-x86_64.iso", 5), asset("experience-desktop-os-1.2-beta", "SHA256SUMS", 1))),
        release("experience-desktop-os-1.3", listOf(asset("experience-desktop-os-1.3", "ExperienceDesktopOS-1.3-x86_64.iso", 5))),
        release(
            "experience-desktop-os-1.4",
            listOf(asset("experience-desktop-os-1.4", "ExperienceDesktopOS-1.4-x86_64.iso.part00", 5), asset("experience-desktop-os-1.4", "ExperienceDesktopOS-1.4-x86_64.iso.part02", 5), asset("experience-desktop-os-1.4", "SHA256SUMS", 1)),
        ),
        release(
            "experience-desktop-os-1.5",
            listOf(asset("experience-desktop-os-1.5", "ExperienceDesktopOS-1.5-x86_64.iso", 5, state = "starter"), asset("experience-desktop-os-1.5", "SHA256SUMS", 1)),
        ),
        """{"tag_name": 42}""",
    ).joinToString(",") + "]"
}
