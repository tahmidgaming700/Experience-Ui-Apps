package com.experience.settings

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.width
import androidx.compose.material3.VerticalDivider
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.semantics.SemanticsNode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.toSize
import com.experience.design.theme.ExperienceTheme
import com.experience.settings.ui.Hub
import com.experience.settings.ui.pages.UpdatesContent
import com.experience.settings.update.ChannelBuild
import com.experience.settings.update.CheckState
import com.experience.settings.update.DownloadState
import com.experience.settings.update.InstallMethod
import com.experience.settings.update.InstallState
import com.experience.settings.update.Root
import com.experience.settings.update.UpdateLogic
import com.experience.settings.update.UpdateStatus
import org.junit.Assert.assertTrue
import java.io.File
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * Where Settings > System updates puts the result of the check. On a 1080p TV the page
 * is the right pane of the two-pane layout (about 370dp of height), so the offer (status,
 * version, size, download) must come first and be on screen without scrolling. Phones keep
 * their order: Installed, channel, then the result.
 */
@RunWith(RobolectricTestRunner::class)
class UpdatesLayoutTest {
    @get:Rule val compose = createComposeRule()

    private val build = ChannelBuild(
        version = "1.0.1",
        buildNumber = "EXP1.0.1.202612061609.userdebug",
        display = "Experience UI 1.0.1",
        date = "2026-12-06",
        variant = "tv-a64_bgN",
        url = "https://example.org/ExperienceUI-1.0.1-tv-a64_bgN.img.xz",
        size = 469_099_816,
        sha256 = "97cc8bb0b1e139fda8c0c40d3a4c91d2a37314e50339920b39c210eaebc6fa4e",
        changelog = "Experience UI 1.0.1 for Android TV.",
        bootTested = false,
    )
    private val available = CheckState.Done(UpdateStatus.Available(build), System.currentTimeMillis())

    /** Unclipped bounds in the root (boundsInRoot is clipped, so empty for off-screen nodes). */
    private fun SemanticsNode.rect(): Rect = Rect(positionInRoot, size.toSize())

    private fun bounds(text: String, substring: Boolean = false): Rect =
        compose.onNodeWithText(text, substring = substring).fetchSemanticsNode().rect()

    private fun settle() {
        compose.waitForIdle()
        compose.mainClock.advanceTimeBy(3_000)
        compose.waitForIdle()
    }

    /** Texts of the TV-only "Version x · size download" line (the What's new row says "build"). */
    private fun versionLines(): List<SemanticsNode> =
        compose.onAllNodes(hasText("Version 1.0.1", substring = true)).fetchSemanticsNodes()
            .filter { n -> n.config.getOrNull(SemanticsProperties.Text).orEmpty().none { "build" in it.text } }

    @Test
    @Config(sdk = [30], qualifiers = "w960dp-h540dp-land-television-xhdpi")
    fun tvTwoPaneShowsTheOfferFirstWithoutScrolling() {
        compose.setContent {
            ExperienceTheme(darkTheme = true) {
                Row {
                    Box(Modifier.width(400.dp).fillMaxHeight()) { Hub("", {}, Page.UPDATES) {} }
                    VerticalDivider()
                    Box(Modifier.weight(1f)) {
                        UpdatesContent(onBack = null, channel = "stable", onChannel = {}, check = available, download = DownloadState.Idle, onCheck = {})
                    }
                }
            }
        }
        settle()
        val status = bounds("Update available")
        val version = versionLines().single().rect()
        val buildLine = bounds("(build ${build.buildNumber}) is ready", substring = true)
        val download = bounds("Download")
        val installed = bounds("Installed")
        // The visible part of the pane: the vertical scroll container that holds the card
        // (clipped bounds), not the whole window.
        val pane = compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsProperties.VerticalScrollAxisRange))
            .fetchSemanticsNodes().map { it.boundsInRoot }
            .single { it.left <= status.left && status.left < it.right }
        for ((name, r) in listOf("status" to status, "version" to version, "build" to buildLine, "download" to download)) {
            assertTrue("$name must be on the first screen of the pane: $r in $pane", r.top >= pane.top && r.bottom <= pane.bottom)
        }
        compose.onNodeWithText("Update available").assertIsDisplayed()
        compose.onNodeWithText("Download").assertIsDisplayed()
        assertTrue("the offer comes before Installed on TV ($status vs $installed)", status.bottom <= installed.top)
        assertTrue("the download comes before Installed on TV ($download vs $installed)", download.bottom <= installed.top)
    }

    @Test
    @Config(sdk = [30], qualifiers = "w411dp-h891dp-port-xxhdpi")
    fun phoneKeepsInstalledAndChannelAboveTheResult() {
        compose.setContent {
            ExperienceTheme(darkTheme = false) {
                UpdatesContent(onBack = {}, channel = "stable", onChannel = {}, check = available, download = DownloadState.Idle, onCheck = {})
            }
        }
        settle()
        val installed = bounds("Installed")
        val channel = bounds("Update channel")
        val status = bounds("Update available")
        val download = bounds("Download")
        assertTrue("Installed above the channel on phones", installed.bottom <= channel.top)
        assertTrue("channel above the result on phones", channel.bottom <= status.top)
        assertTrue("result above the download on phones", status.bottom <= download.top)
        assertTrue("the TV-only version line is not added on phones", versionLines().isEmpty())
    }

    private val major = build.copy(
        version = "2.0", buildNumber = "EXP2.0.202612080000.userdebug", display = "Experience UI 2.0", variant = "arm64_bgS",
        url = "https://example.org/ExperienceUI-2.0-arm64_bgS.img.xz", androidVersion = "12L", sdk = 32,
    )

    /** A newer Android: the notice comes before the download, and replaces the generic boot-tested one. */
    @Test
    @Config(sdk = [30], qualifiers = "w411dp-h891dp-port-xxhdpi")
    fun majorUpgradeNoticeComesBeforeTheDownload() {
        compose.setContent {
            ExperienceTheme(darkTheme = false) {
                UpdatesContent(
                    onBack = {}, channel = "stable", onChannel = {},
                    check = CheckState.Done(UpdateStatus.Available(major), System.currentTimeMillis()),
                    download = DownloadState.Idle, onCheck = {}, method = InstallMethod.Twrp, deviceSdk = 30,
                )
            }
        }
        settle()
        val text = UpdateLogic.majorUpgradeNotice(major)
        val notice = bounds(text)
        val download = bounds("Download")
        assertTrue("major upgrade notice above the download ($notice vs $download)", notice.bottom <= download.top)
        compose.onNodeWithText("Not boot-tested").assertDoesNotExist()
    }

    @Test
    @Config(sdk = [30], qualifiers = "w411dp-h891dp-port-xxhdpi")
    fun sameSdkBuildHasNoMajorNotice() {
        compose.setContent {
            ExperienceTheme(darkTheme = false) {
                UpdatesContent(
                    onBack = {}, channel = "stable", onChannel = {},
                    check = CheckState.Done(UpdateStatus.Available(major), System.currentTimeMillis()),
                    download = DownloadState.Idle, onCheck = {}, deviceSdk = 32,
                )
            }
        }
        settle()
        compose.onNodeWithText("Major upgrade").assertDoesNotExist()
        compose.onNodeWithText("Not boot-tested").assertExists()
    }

    /** 2.0 root help: Superuser is built in, no Magisk. */
    @Test
    @Config(sdk = [30], qualifiers = "w411dp-h891dp-port-xxhdpi")
    fun rootHelpOn2() {
        val ready = DownloadState.Ready(File("/sdcard/ExperienceUI-2.0-arm64_bgS.zip"), major, major.sha256)
        compose.setContent {
            ExperienceTheme(darkTheme = false) {
                UpdatesContent(
                    onBack = {}, channel = "stable", onChannel = {}, check = available, download = ready, onCheck = {},
                    method = InstallMethod.Twrp, install = InstallState.NeedsRoot("Root access was denied."),
                    deviceSdk = 30, rootHelp = Root.helpText("phh"),
                )
            }
        }
        settle()
        compose.onNodeWithText(Root.HELP_BUILT_IN).assertExists()
        compose.onNodeWithText("F-Droid", substring = true).assertDoesNotExist()
    }
}
