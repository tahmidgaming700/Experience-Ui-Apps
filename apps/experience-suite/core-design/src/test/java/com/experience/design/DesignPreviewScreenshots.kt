package com.experience.design

import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.view.PixelCopy
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AutoAwesome
import androidx.compose.material.icons.outlined.BatteryFull
import androidx.compose.material.icons.outlined.Palette
import androidx.compose.material.icons.outlined.Wifi
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.ComposeView
import com.experience.design.components.ExperienceScaffold
import com.experience.design.components.GlassCard
import com.experience.design.components.GroupedRow
import com.experience.design.components.HeroCard
import com.experience.design.components.ScreenColumn
import com.experience.design.components.SectionHeader
import com.experience.design.components.SwitchRow
import com.experience.design.theme.ExperienceBlur
import com.experience.design.theme.ExperienceTheme
import com.experience.design.theme.LocalExperienceBlur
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
 * Renders a typical Experience screen (ambient backdrop, glass hero, grouped glass list)
 * with Robolectric's native graphics at Android 11 (30) and 12L (32), and writes
 * NAME_sdkNN.png to $EXPERIENCE_PREVIEW_DIR (design previews; not assertions). The
 * theme is not given a seed, so it follows the platform: the accent overlay on 11, the
 * wallpaper-derived system palette on 12+.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [30, 32], qualifiers = "w411dp-h891dp-port-xxhdpi")
class DesignPreviewScreenshots {
    private val outDir = File(System.getenv("EXPERIENCE_PREVIEW_DIR") ?: System.getProperty("java.io.tmpdir"))

    private fun render(name: String, content: @Composable () -> Unit) {
        val activity = Robolectric.buildActivity(ComponentActivity::class.java).setup().get()
        val view = ComposeView(activity).apply { setContent(content) }
        activity.setContentView(view)
        val m = activity.resources.displayMetrics
        val decor: View = activity.window.decorView
        repeat(6) {
            shadowOf(Looper.getMainLooper()).idleFor(600, TimeUnit.MILLISECONDS)
            decor.measure(
                View.MeasureSpec.makeMeasureSpec(m.widthPixels, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(m.heightPixels, View.MeasureSpec.EXACTLY),
            )
            decor.layout(0, 0, m.widthPixels, m.heightPixels)
        }
        val bmp = Bitmap.createBitmap(m.widthPixels, m.heightPixels, Bitmap.Config.ARGB_8888)
        if (Build.VERSION.SDK_INT >= 31) {
            // PixelCopy uses Robolectric's hardware renderer, which applies RenderEffect.
            PixelCopy.request(activity.window, bmp, {}, Handler(Looper.getMainLooper()))
            shadowOf(Looper.getMainLooper()).idle()
        } else {
            decor.draw(Canvas(bmp))
        }
        outDir.mkdirs()
        FileOutputStream(File(outDir, "${name}_sdk${Build.VERSION.SDK_INT}.png")).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    @Composable
    private fun Screen() {
        ExperienceScaffold("Experience") { padding ->
            ScreenColumn(padding) {
                HeroCard("Liquid Glass", "Experience UI design preview", icon = Icons.Outlined.AutoAwesome)
                SectionHeader("Connections")
                GroupedRow("Wi-Fi", 0, 3, summary = "Home network", icon = Icons.Outlined.Wifi)
                GroupedRow("Battery", 1, 3, summary = "82% · about 1 day left", icon = Icons.Outlined.BatteryFull)
                GroupedRow("Style & wallpaper", 2, 3, summary = "Colours, icons, fonts", icon = Icons.Outlined.Palette)
                SectionHeader("Display")
                SwitchRow("Dark mode", true, {}, 0, 2)
                SwitchRow("Adaptive brightness", false, {}, 1, 2, summary = "Learns your preferences")
                SectionHeader("About")
                GlassCard { Text("A glass card on the ambient backdrop.", style = MaterialTheme.typography.bodyLarge) }
            }
        }
    }

    @Test
    fun screenLight() = render("design_light") { ExperienceTheme(darkTheme = false) { Screen() } }

    @Test
    fun screenDark() = render("design_dark") { ExperienceTheme(darkTheme = true) { Screen() } }

    /** A chosen Experience accent (Rose) still wins over the system palette. */
    @Test
    fun screenAccent() = render("design_accent_rose") { ExperienceTheme(darkTheme = false, seedOverride = 0xFFB4235A.toInt()) { Screen() } }

    /** Android 12+ fallback (battery saver, reduce transparency): the drawn glass, no blur. */
    @Test
    fun screenNoBlur() {
        if (Build.VERSION.SDK_INT < 31) return
        render("design_light_noblur") {
            ExperienceTheme(darkTheme = false) {
                CompositionLocalProvider(LocalExperienceBlur provides ExperienceBlur.Off) { Screen() }
            }
        }
    }
}
