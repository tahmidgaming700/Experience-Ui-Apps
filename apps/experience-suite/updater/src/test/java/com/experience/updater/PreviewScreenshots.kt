package com.experience.updater

import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.runtime.Composable
import androidx.compose.ui.platform.ComposeView
import com.experience.design.theme.ExperienceTheme
import com.experience.updater.download.DownloadState
import com.experience.updater.download.Saved
import com.experience.updater.logic.CheckResult
import com.experience.updater.logic.DeviceGate
import com.experience.updater.logic.Installed
import com.experience.updater.logic.Manifests
import com.experience.updater.logic.Selection
import com.experience.updater.logic.Source
import com.experience.updater.ui.SystemSummary
import com.experience.updater.ui.UiActions
import com.experience.updater.ui.UiState
import com.experience.updater.ui.UpdaterContent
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
}
