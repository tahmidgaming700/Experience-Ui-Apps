package com.experience.settings

import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.width
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.unit.dp
import com.experience.design.theme.ExperienceTheme
import com.experience.settings.ui.Hub
import com.experience.settings.ui.pages.PageContent
import com.experience.settings.ui.pages.UpdatesContent
import com.experience.settings.update.ChannelBuild
import com.experience.settings.update.CheckState
import com.experience.settings.update.DownloadState
import com.experience.settings.update.UpdateStatus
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

/**
 * Settings on a 1080p TV (960x540dp, television UI mode): the two-pane layout the
 * activity uses there. Design previews written to $EXPERIENCE_PREVIEW_DIR, not
 * assertions; run one test at a time for reliable focus rendering.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [30], qualifiers = "w960dp-h540dp-land-television-xhdpi")
class TvPreviewScreenshots {
    private val outDir = File(System.getenv("EXPERIENCE_PREVIEW_DIR") ?: System.getProperty("java.io.tmpdir"))

    private fun render(name: String, content: @Composable () -> Unit) {
        val activity = Robolectric.buildActivity(ComponentActivity::class.java).setup().get()
        activity.setContentView(ComposeView(activity).apply { setContent(content) })
        val m = activity.resources.displayMetrics
        val decor: View = activity.window.decorView
        repeat(5) {
            shadowOf(Looper.getMainLooper()).idleFor(600, TimeUnit.MILLISECONDS)
            decor.measure(
                View.MeasureSpec.makeMeasureSpec(m.widthPixels, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(m.heightPixels, View.MeasureSpec.EXACTLY),
            )
            decor.layout(0, 0, m.widthPixels, m.heightPixels)
        }
        val bmp = Bitmap.createBitmap(m.widthPixels, m.heightPixels, Bitmap.Config.ARGB_8888)
        decor.draw(Canvas(bmp))
        outDir.mkdirs()
        FileOutputStream(File(outDir, "$name.png")).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    private fun twoPane(page: Page) = render("settings_tv_${page.name.lowercase()}") {
        ExperienceTheme(darkTheme = true) {
            Row {
                Box(Modifier.width(400.dp).fillMaxHeight()) { Hub("", {}, page) {} }
                VerticalDivider()
                Box(Modifier.weight(1f)) { PageContent(page, onBack = null, onOpen = {}) }
            }
        }
    }

    @Test
    fun updates() = twoPane(Page.UPDATES)

    /** System updates with an update offered (the stock-emulator case: installed build 0). */
    @Test
    fun updatesAvailable() = render("settings_tv_updates_available") {
        val build = ChannelBuild(
            version = "1.0.1", buildNumber = "EXP1.0.1.202612061609.userdebug", display = "Experience UI 1.0.1",
            date = "2026-12-06", variant = "tv-a64_bgN", url = "https://example.org/ExperienceUI-1.0.1-tv-a64_bgN.img.xz",
            size = 469_099_816, sha256 = "0".repeat(64), changelog = "Experience UI 1.0.1 for Android TV.", bootTested = false,
        )
        ExperienceTheme(darkTheme = true) {
            Row {
                Box(Modifier.width(400.dp).fillMaxHeight()) { Hub("", {}, Page.UPDATES) {} }
                VerticalDivider()
                Box(Modifier.weight(1f)) {
                    UpdatesContent(
                        onBack = null, channel = "stable", onChannel = {},
                        check = CheckState.Done(UpdateStatus.Available(build), System.currentTimeMillis()),
                        download = DownloadState.Idle, onCheck = {},
                    )
                }
            }
        }
    }

    @Test
    fun network() = twoPane(Page.NETWORK)
}
