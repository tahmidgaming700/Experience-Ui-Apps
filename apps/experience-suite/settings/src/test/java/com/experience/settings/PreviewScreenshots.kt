package com.experience.settings

import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.runtime.Composable
import androidx.compose.ui.platform.ComposeView
import com.experience.design.theme.ExperienceTheme
import com.experience.settings.ui.Hub
import com.experience.settings.system.PlayProtect
import com.experience.settings.ui.pages.DesktopModePage
import com.experience.settings.ui.pages.PlayProtectActions
import com.experience.settings.ui.pages.PlayProtectContent
import com.experience.settings.ui.pages.PlayProtectUi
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

/** Renders Settings screens to $EXPERIENCE_PREVIEW_DIR (design previews; not assertions). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [30], qualifiers = "w411dp-h891dp-port-xxhdpi")
class PreviewScreenshots {
    private val outDir = File(System.getenv("EXPERIENCE_PREVIEW_DIR") ?: System.getProperty("java.io.tmpdir"))

    /** [heightScale] > 1 renders a taller window so a long page's lower part is visible too. */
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
        FileOutputStream(File(outDir, "$name.png")).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    @Test
    fun hubLight() = render("settings_hub_light") { ExperienceTheme(darkTheme = false) { Hub(query = "", onQuery = {}, selected = null, onOpen = {}) } }

    @Test
    fun hubDark() = render("settings_hub_dark") { ExperienceTheme(darkTheme = true) { Hub(query = "", onQuery = {}, selected = null, onOpen = {}) } }

    @Test
    fun desktopPage() = render("settings_desktop_light") { ExperienceTheme(darkTheme = false) { DesktopModePage(onBack = {}) } }

    // --- Play Protect certification ---------------------------------------------------

    private val noActions = PlayProtectActions(copy = {}, register = { true }, clear = { PlayProtect.ClearResult.CLEARED }, retry = {})
    private val gms = PlayProtect.GoogleApps(PlayProtect.AppState.INSTALLED, PlayProtect.AppState.INSTALLED, PlayProtect.AppState.INSTALLED)
    private val id = PlayProtect.GsfId.Available("3958210374859362710", "36ee635d4bc21196")

    @Test
    fun playProtectLight() = render("settings_play_protect_light") {
        ExperienceTheme(darkTheme = false) { PlayProtectContent(PlayProtectUi(gms, id, PlayProtect.ClearMethod.DIRECT), noActions, onBack = {}) }
    }

    @Test
    fun playProtectDark() = render("settings_play_protect_dark") {
        ExperienceTheme(darkTheme = true) { PlayProtectContent(PlayProtectUi(gms, id, PlayProtect.ClearMethod.DIRECT), noActions, onBack = {}) }
    }

    /** The whole page: steps, Google apps group and closing notes (cut off in the screen-sized renders). */
    @Test
    fun playProtectFullLight() = render("settings_play_protect_full_light", heightScale = 3) {
        ExperienceTheme(darkTheme = false) { PlayProtectContent(PlayProtectUi(gms, id, PlayProtect.ClearMethod.DIRECT), noActions, onBack = {}) }
    }

    /** 2.0 (ro.experience.base=pe12): the closing note discloses the Pixel Experience base's PixelPropsUtils. */
    @Test
    fun playProtectPe12FullDark() = render("settings_play_protect_pe12_full_dark", heightScale = 3) {
        ExperienceTheme(darkTheme = true) { PlayProtectContent(PlayProtectUi(gms, id, PlayProtect.ClearMethod.DIRECT, base = "pe12"), noActions, onBack = {}) }
    }

    @Test
    fun playProtectNotYet() = render("settings_play_protect_not_yet_light") {
        ExperienceTheme(darkTheme = false) {
            PlayProtectContent(PlayProtectUi(gms, PlayProtect.GsfId.Unavailable(PlayProtect.Reason.NOT_ASSIGNED), PlayProtect.ClearMethod.APP_INFO), noActions, onBack = {})
        }
    }

    @Test
    fun playProtectVanilla() = render("settings_play_protect_vanilla_dark") {
        ExperienceTheme(darkTheme = true) {
            PlayProtectContent(PlayProtectUi(PlayProtect.GoogleApps.NONE, null, PlayProtect.ClearMethod.UNAVAILABLE), noActions, onBack = {})
        }
    }
}
