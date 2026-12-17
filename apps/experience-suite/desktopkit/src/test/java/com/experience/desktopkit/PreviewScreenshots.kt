package com.experience.desktopkit

import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.ComposeView
import com.experience.design.theme.ExperienceTheme
import com.experience.desktopkit.logic.Palette
import com.experience.desktopkit.logic.WallpaperRenderer
import com.experience.desktopkit.ui.DesktopKitContent
import com.experience.desktopkit.ui.UiActions
import com.experience.desktopkit.ui.UiState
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

/**
 * Renders the Desktop Kit screen to $EXPERIENCE_PREVIEW_DIR (design previews; they also check the
 * screen composes), plus the wallpaper itself. Not a device test.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class PreviewScreenshots {
    private val outDir = File(System.getenv("EXPERIENCE_PREVIEW_DIR") ?: System.getProperty("java.io.tmpdir"))

    private fun save(name: String, bmp: Bitmap) {
        outDir.mkdirs()
        val f = File(outDir, "$name.png")
        FileOutputStream(f).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
        assertTrue(f.length() > 0)
    }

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
        save(name, bmp)
    }

    private fun wallpaper(w: Int, h: Int) = Bitmap.createBitmap(WallpaperRenderer.render(w, h), w, h, Bitmap.Config.ARGB_8888)

    private fun state(canWrite: Boolean, w: Int, h: Int) = UiState(
        versionName = BuildConfig.VERSION_NAME,
        canWriteSecure = canWrite,
        currentAccent = if (canWrite) Palette.ACCENTS[0].seed else null,
        currentDeviceName = if (canWrite) "Experience UI Desktop" else null,
        wallpaperSize = WallpaperRenderer.targetSize(w, h),
        wallpaperPreview = wallpaper(480, 480 * h / w).asImageBitmap(),
    )

    @Config(qualifiers = "w1280dp-h800dp-land-mdpi")
    @Test fun desktopLandscape() {
        render("desktopkit_desktop_landscape", heightScale = 2) {
            ExperienceTheme(darkTheme = true) { DesktopKitContent(state(canWrite = false, 1920, 1080), UiActions()) }
        }
    }

    @Config(qualifiers = "w1280dp-h800dp-land-mdpi")
    @Test fun desktopGranted() {
        render("desktopkit_desktop_granted", heightScale = 2) {
            ExperienceTheme(darkTheme = false) { DesktopKitContent(state(canWrite = true, 1920, 1080), UiActions()) }
        }
    }

    @Config(qualifiers = "w411dp-h891dp-port-xxhdpi")
    @Test fun phonePortrait() {
        render("desktopkit_portrait", heightScale = 4) {
            ExperienceTheme(darkTheme = false) { DesktopKitContent(state(canWrite = false, 1080, 2340), UiActions()) }
        }
    }

    @Test fun wallpaperPreview() {
        save("desktopkit_wallpaper_1920x1080", wallpaper(1920, 1080))
    }
}
