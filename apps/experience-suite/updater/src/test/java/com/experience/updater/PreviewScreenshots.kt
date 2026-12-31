package com.experience.updater

import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.runtime.Composable
import androidx.compose.ui.platform.ComposeView
import com.experience.design.theme.ExperienceTheme
import com.experience.updater.desktop.DesktopCheckResult
import com.experience.updater.desktop.DesktopCheckState
import com.experience.updater.desktop.DesktopDownloadState
import com.experience.updater.desktop.DesktopGuide
import com.experience.updater.desktop.DesktopOs
import com.experience.updater.desktop.DesktopReleases
import com.experience.updater.desktop.DesktopVersion
import com.experience.updater.desktop.InstalledApp
import com.experience.updater.desktop.SavedImage
import com.experience.updater.download.DownloadState
import com.experience.updater.download.Saved
import com.experience.updater.logic.CheckResult
import com.experience.updater.logic.DeviceGate
import com.experience.updater.logic.Installed
import com.experience.updater.logic.Manifests
import com.experience.updater.logic.Selection
import com.experience.updater.logic.Source
import com.experience.updater.ui.DesktopUiActions
import com.experience.updater.ui.DesktopUiState
import com.experience.updater.ui.DesktopUpdaterContent
import com.experience.updater.ui.SystemSummary
import com.experience.updater.ui.BetaBanner
import com.experience.updater.ui.BetaEnrollmentScreen
import com.experience.updater.ui.SoftwareInfoScreen
import com.experience.updater.ui.UiActions
import com.experience.updater.ui.UiState
import com.experience.updater.ui.UpdaterContent
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Surface
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.io.FileOutputStream
import java.util.concurrent.TimeUnit

/** Renders the updater screen to $EXPERIENCE_PREVIEW_DIR (design previews; they also check the screen composes). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [30], qualifiers = "w411dp-h891dp-port-xxhdpi")
class PreviewScreenshots {
    private val outDir = File(System.getenv("EXPERIENCE_PREVIEW_DIR") ?: System.getProperty("java.io.tmpdir"))

    private fun render(name: String, heightScale: Int = 1, content: @Composable () -> Unit) {
        val activity = Robolectric.buildActivity(ComponentActivity::class.java).setup().get()
        val view = ComposeView(activity).apply { setContent(content) }
        activity.setContentView(view)
        val m = activity.resources.displayMetrics
        val height = m.heightPixels * heightScale
        val decor: View = activity.window.decorView
        repeat(4) {
            shadowOf(Looper.getMainLooper()).idleFor(600, TimeUnit.MILLISECONDS)
            decor.measure(
                View.MeasureSpec.makeMeasureSpec(m.widthPixels, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(height, View.MeasureSpec.EXACTLY),
            )
            decor.layout(0, 0, m.widthPixels, height)
        }
        val bmp = Bitmap.createBitmap(m.widthPixels, height, Bitmap.Config.ARGB_8888)
        decor.draw(Canvas(bmp))
        outDir.mkdirs()
        val f = File(outDir, "$name.png")
        FileOutputStream(f).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
        assertTrue(f.length() > 0)
    }

    private val jkm = DeviceGate.Result(true, "Huawei Y9 2019 (JKM-LX2)", emptyList())
    private val system = SystemSummary("12", 32, "PixelExperience_treble_arm64_bvN-12.1-20221117-0952-UNOFFICIAL", "Pixel Experience 12.1", "EXP2.1.0.202612111755.pe")
    private val pe = Manifests.parse(Fixtures.PE_MANIFEST, Source.PixelExperience)
    private val eui = Manifests.parse(Fixtures.EUI12_MANIFEST, Source.ExperienceUi)

    private fun state(check: CheckState, source: Source = Source.PixelExperience, beta: Boolean = true, download: DownloadState = DownloadState.Idle) =
        UiState(jkm, system, source, beta, check, download, InstallState.Idle, suPath = null, sdCard = true, notificationsAllowed = true)

    @Test fun pe13Available() {
        val r = Selection.evaluate(pe, "beta", Installed(32, false, null, Fixtures.PE121_DATE))
        render("updater_pe13_available", heightScale = 2) {
            ExperienceTheme(darkTheme = false) { UpdaterContent(state(CheckState.Done(r, 0L)), UiActions()) }
        }
    }

    @Test fun downgradeReadyDark() {
        val r = Selection.evaluate(eui, "stable", Installed(33, false, null, Fixtures.PE13_DATE)) as CheckResult.Available
        val saved = Saved("ms:x", r.offer.build.fileName, "/storage/6471-1425/Download/ExperienceUpdates/${r.offer.build.fileName}")
        render("updater_eui_downgrade_ready_dark", heightScale = 3) {
            ExperienceTheme(darkTheme = true) {
                UpdaterContent(
                    state(CheckState.Done(r, 0L), Source.ExperienceUi, beta = false, download = DownloadState.Ready(r.offer.build, saved))
                        .copy(system = SystemSummary("13", 33, "PE13", "Pixel Experience 13", "PE13.202612141200")),
                    UiActions(),
                )
            }
        }
    }

    /** Another JKM model reported (notice, not a refusal) while another build's download runs. */
    @Test fun noticeAndOtherDownload() {
        val r = Selection.evaluate(pe, "beta", Installed(32, false, null, Fixtures.PE121_DATE))
        val other = pe.builds.first { it.sdk == 32 }
        val gate = DeviceGate.evaluate(mapOf("ro.product.vendor.model" to "JKM-LX1", "ro.hardware" to "kirin710"), "kirin710")
        render("updater_notice_other_download", heightScale = 2) {
            ExperienceTheme(darkTheme = false) {
                UpdaterContent(
                    state(CheckState.Done(r, 0L), download = DownloadState.Running(other, 300L shl 20, other.size)).copy(gate = gate),
                    UiActions(),
                )
            }
        }
    }

    /** 1.1: the phone reports only the Kirin 710 (no JKM name): accepted with a notice. */
    @Test fun kirin710OnlyNotice() {
        val r = Selection.evaluate(pe, "beta", Installed(32, false, null, Fixtures.PE121_DATE))
        val gate = DeviceGate.evaluate(
            mapOf("ro.product.vendor.device" to "kirin710", "ro.product.board" to "kirin710", "ro.hardware" to "kirin710"), "kirin710",
        )
        assertTrue(gate.supported && gate.notice != null)
        render("updater_kirin710_notice", heightScale = 2) {
            ExperienceTheme(darkTheme = true) {
                UpdaterContent(state(CheckState.Done(r, 0L)).copy(gate = gate), UiActions())
            }
        }
    }

    /** The root install was queued but the system did not restart. */
    @Test fun queuedInstall() {
        val r = Selection.evaluate(pe, "beta", Installed(32, false, null, Fixtures.PE121_DATE)) as CheckResult.Available
        val saved = Saved("ms:x", "PE13-x.zip", "/storage/6471-1425/Download/ExperienceUpdates/PE13-x.zip")
        render("updater_queued_install", heightScale = 3) {
            ExperienceTheme(darkTheme = false) {
                UpdaterContent(
                    state(CheckState.Done(r, 0L), download = DownloadState.Ready(r.offer.build, saved))
                        .copy(install = InstallState.Queued("The install is queued, but the system refused to restart into recovery.", r.offer.build.buildNumber), suPath = "/system/bin/su"),
                    UiActions(),
                )
            }
        }
    }

    @Test fun unsupported() {
        render("updater_unsupported") {
            ExperienceTheme(darkTheme = false) {
                UpdaterContent(
                    state(CheckState.Idle).copy(gate = DeviceGate.evaluate(mapOf("ro.product.model" to "Pixel 5"), "redfin")),
                    UiActions(),
                )
            }
        }
    }

    // ---- EarthOS S Desktop mode ---------------------------------------------------------

    private val desktopReleases = DesktopReleases.parse(DesktopFixtures.releases())
    private val desktop = DesktopOs.detect { mapOf(DesktopOs.VERSION_PROP to "1.0", DesktopOs.BASE_PROP to "BlissOS-16.9.7-foss-20241011")[it] ?: "" }!!
    private val desktopApps = DesktopGuide.APPS.map { (pkg, name) -> InstalledApp(pkg, name, if (pkg == "com.experience.updater") "1.2" else "1.0") }

    private fun desktopState(check: DesktopCheckState, download: DesktopDownloadState = DesktopDownloadState.Idle, notifications: Boolean = true) =
        DesktopUiState(desktop, "13", 33, check, download, desktopApps, autoCheck = true, notificationsAllowed = notifications)

    private fun desktopAvailable() = DesktopReleases.evaluate(desktop.version, desktopReleases) as DesktopCheckResult.Available

    @Test fun desktopUpdateDownloading() {
        val r = desktopAvailable()
        render("updater_desktop_available_downloading", heightScale = 3) {
            ExperienceTheme(darkTheme = false) {
                DesktopUpdaterContent(
                    desktopState(DesktopCheckState.Done(r, 0L), DesktopDownloadState.Running(r.latest, 1_234L shl 20, r.latest.image.size), notifications = false),
                    DesktopUiActions(),
                )
            }
        }
    }

    @Test fun desktopVerifiedDark() {
        val r = desktopAvailable()
        val saved = SavedImage("ms:x", r.latest.image.isoName, "/storage/emulated/0/Download/${r.latest.image.isoName}")
        render("updater_desktop_verified_dark", heightScale = 2) {
            ExperienceTheme(darkTheme = true) {
                DesktopUpdaterContent(desktopState(DesktopCheckState.Done(r, 0L), DesktopDownloadState.Verified(r.latest, saved)), DesktopUiActions())
            }
        }
    }

    @Test fun desktopUpgradeGuide() {
        val r = desktopAvailable()
        render("updater_desktop_upgrade_guide", heightScale = 2) {
            ExperienceTheme(darkTheme = false) {
                DesktopUpdaterContent(desktopState(DesktopCheckState.Done(r, 0L)), DesktopUiActions(), startWithGuide = true)
            }
        }
    }

    @Test fun desktopRateLimitedAndUpToDate() {
        val msg = DesktopReleases.httpError(403, "0", null, 0L) { "" }
        render("updater_desktop_rate_limited") {
            ExperienceTheme(darkTheme = false) {
                DesktopUpdaterContent(desktopState(DesktopCheckState.Done(DesktopCheckResult.Error(msg), 0L)), DesktopUiActions())
            }
        }
        render("updater_desktop_up_to_date_dark") {
            ExperienceTheme(darkTheme = true) {
                DesktopUpdaterContent(
                    desktopState(DesktopCheckState.Done(DesktopCheckResult.UpToDate(desktopReleases.first()), 0L))
                        .copy(system = desktop.copy(versionText = "1.0.1", version = DesktopVersion.parse("1.0.1"))),
                    DesktopUiActions(),
                )
            }
        }
    }

    @Test fun harmonyHeroUpToDateDark() {
        val r = CheckResult.UpToDate(null, "You're on the latest build.")
        render("updater_hero_up_to_date_dark", heightScale = 2) {
            ExperienceTheme(darkTheme = true) {
                UpdaterContent(state(CheckState.Done(r, 0L), source = Source.ExperienceUi, beta = false), UiActions())
            }
        }
    }

    /** The checking state: the EarthOS orbit logo with its sweep + "Checking for updates". */
    @Test fun harmonyHeroChecking() {
        render("updater_hero_checking_dark", heightScale = 2) {
            ExperienceTheme(darkTheme = true) {
                UpdaterContent(state(CheckState.Checking, source = Source.ExperienceUi, beta = false), UiActions())
            }
        }
    }

    @Test fun harmonyHeroDownloading() {
        val r = Selection.evaluate(pe, "beta", Installed(32, false, null, Fixtures.PE121_DATE)) as CheckResult.Available
        val dl = DownloadState.Running(r.offer.build, 735L shl 20, r.offer.build.size)
        render("updater_hero_downloading_dark", heightScale = 2) {
            ExperienceTheme(darkTheme = true) {
                UpdaterContent(state(CheckState.Done(r, 0L), download = dl), UiActions())
            }
        }
    }

    /** The redesigned drill-in details view (software info rows + reachable honesty notes). */
    @Test fun harmonyDetailsView() {
        render("updater_details_view", heightScale = 2) {
            ExperienceTheme(darkTheme = true) {
                SoftwareInfoScreen(state(CheckState.Idle, source = Source.ExperienceUi, beta = false), UiActions(), onBack = {})
            }
        }
    }

    @Test fun betaBannerPreview() {
        render("updater_beta_banner") {
            ExperienceTheme(darkTheme = true) {
                Surface {
                    Box(Modifier.padding(16.dp)) { BetaBanner(enrolled = false, onClick = {}) }
                }
            }
        }
    }

    @Test fun betaEnrollmentIntro() {
        render("updater_beta_enroll", heightScale = 2) {
            ExperienceTheme(darkTheme = false) { BetaEnrollmentScreen(onBack = {}, onEnrolled = { _, _ -> }) }
        }
    }

    @Test fun desktopFailedPaused() {
        val r = desktopAvailable()
        render("updater_desktop_failed") {
            ExperienceTheme(darkTheme = false) {
                DesktopUpdaterContent(
                    desktopState(DesktopCheckState.Done(r, 0L), DesktopDownloadState.Failed(r.latest, "The download does not match the release's SHA256SUMS (ExperienceDesktopOS-1.0.1-x86_64.iso.part01): it is damaged or was changed, so it was deleted. Try again.", canResume = false)),
                    DesktopUiActions(),
                )
            }
        }
        render("updater_desktop_paused") {
            ExperienceTheme(darkTheme = false) {
                DesktopUpdaterContent(desktopState(DesktopCheckState.Done(r, 0L), DesktopDownloadState.Paused(r.latest, 900L shl 20, r.latest.image.size)), DesktopUiActions())
            }
        }
    }
}
