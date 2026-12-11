package com.experience.launcher

import android.content.ComponentName
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.Process
import android.view.PixelCopy
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.draw.blur
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.ComposeView
import androidx.test.core.app.ApplicationProvider
import com.experience.design.theme.ExperienceBlur
import com.experience.design.theme.ExperienceTheme
import com.experience.design.theme.LocalExperienceBlur
import com.experience.launcher.data.AppRepository
import com.experience.launcher.data.IconLoader
import com.experience.launcher.data.LauncherApp
import com.experience.launcher.data.LauncherPrefs
import com.experience.launcher.model.AppKey
import com.experience.launcher.ui.AppDrawer
import com.experience.launcher.ui.HomeActions
import com.experience.launcher.ui.HomeScreen
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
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
 * Renders the One UI Home screens with Robolectric's native graphics and writes PNGs
 * to $EXPERIENCE_PREVIEW_DIR as NAME_sdkNN.png, at Android 11 (30) and 12L (32) (design
 * previews; not assertions). Draws the window's
 * decor view directly, so no Compose idle-sync is needed.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [30, 32], qualifiers = "w411dp-h891dp-port-xxhdpi")
class PreviewScreenshots {
    private val context: Context = ApplicationProvider.getApplicationContext()
    private val outDir = File(System.getenv("EXPERIENCE_PREVIEW_DIR") ?: System.getProperty("java.io.tmpdir"))
    private val loader = IconLoader(context, AppRepository(context, CoroutineScope(Dispatchers.Default)))

    private val names = listOf(
        "Phone", "Messages", "Camera", "Gallery", "Settings", "Files", "Clock", "Calendar", "Notes", "Calculator",
        "Converter", "Desktop", "Browser", "Music", "Maps", "Mail", "Weather", "Store", "Wallet", "Health",
        "Translate", "Podcasts", "Photos", "Drive", "Keep", "Sheets", "Docs", "Meet", "News", "Books",
    )
    private val palette = listOf(0xFF4355B9, 0xFF53DBC9, 0xFFF56ED6, 0xFFFFB4A5, 0xFF7A3FF2, 0xFFDDB8FF, 0xFF2EC4B6, 0xFFFF8FA3)

    private fun apps(count: Int): List<LauncherApp> = names.take(count).mapIndexed { i, n ->
        val key = AppKey("com.example.${n.lowercase()}", "Main", 0L)
        val app = LauncherApp(key, n, ComponentName(key.packageName, key.className), Process.myUserHandle(),
            isWork = false, isSystem = true, isSuspended = false, section = n.first().uppercase())
        val d = GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            colors = intArrayOf(palette[i % palette.size].toInt(), palette[(i + 3) % palette.size].toInt())
            orientation = GradientDrawable.Orientation.TL_BR
            setSize(256, 256)
        }
        runBlocking { loader.loadDrawable(key.encode(), d) }
        app
    }

    /**
     * [compositorBlur] simulates Android 12 cross-window blur, which Robolectric has no
     * compositor for: the theme reports it available and the wallpaper is blurred in-app
     * as SurfaceFlinger would blur it behind the launcher window.
     */
    @Composable
    private fun OnWallpaper(compositorBlur: Boolean = false, content: @Composable () -> Unit) {
        val wp = File(System.getProperty("user.dir")).resolve("../../../rom/vendor/experience/wallpapers/experience_glass.png")
        ExperienceTheme(darkTheme = true) {
            val blur = if (compositorBlur) ExperienceBlur(content = true, crossWindow = true) else LocalExperienceBlur.current
            CompositionLocalProvider(LocalExperienceBlur provides blur) {
                Box(Modifier.fillMaxSize()) {
                    BitmapFactory.decodeFile(wp.path)?.let {
                        Image(
                            it.asImageBitmap(), null,
                            Modifier.fillMaxSize().then(if (compositorBlur) Modifier.blur(ExperienceBlur.DRAWER_RADIUS) else Modifier),
                            contentScale = ContentScale.Crop,
                        )
                    }
                    content()
                }
            }
        }
    }

    private fun render(name: String, content: @Composable () -> Unit) {
        val activity = Robolectric.buildActivity(ComponentActivity::class.java).setup().get()
        val view = ComposeView(activity).apply { setContent(content) }
        activity.setContentView(view)
        val m = activity.resources.displayMetrics
        val decor: View = activity.window.decorView
        repeat(4) {
            shadowOf(Looper.getMainLooper()).idleFor(600, TimeUnit.MILLISECONDS)
            decor.measure(
                View.MeasureSpec.makeMeasureSpec(m.widthPixels, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(m.heightPixels, View.MeasureSpec.EXACTLY),
            )
            decor.layout(0, 0, m.widthPixels, m.heightPixels)
        }
        val bmp = Bitmap.createBitmap(m.widthPixels, m.heightPixels, Bitmap.Config.ARGB_8888)
        if (Build.VERSION.SDK_INT >= 31) {
            // Android 12+: PixelCopy goes through Robolectric's hardware renderer, which
            // applies RenderEffect (Modifier.blur); a software Canvas would ignore it.
            PixelCopy.request(activity.window, bmp, {}, Handler(Looper.getMainLooper()))
            shadowOf(Looper.getMainLooper()).idle()
        } else {
            decor.draw(Canvas(bmp))
        }
        outDir.mkdirs()
        FileOutputStream(File(outDir, "${name}_sdk${Build.VERSION.SDK_INT}.png")).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    private val noActions = HomeActions(onLaunch = { _, _, _ -> }, onAppLongPress = {}, onHomeLongPress = {}, onOpenDrawer = {})

    @Test
    fun home() {
        val all = apps(17)
        render("launcher_home") {
            OnWallpaper {
                HomeScreen(
                    homeApps = all.drop(5).take(12), dockApps = all.take(5), prefs = LauncherPrefs(), columns = 4,
                    pagerState = rememberPagerState { 2 }, onPageCount = {}, loader = loader, actions = noActions,
                )
            }
        }
    }

    /** Android 12+ only: the drawer over the compositor-blurred wallpaper (simulated). */
    @Test
    fun drawerBlurred() {
        if (Build.VERSION.SDK_INT < 31) return
        val all = apps(30)
        render("launcher_drawer_blur") {
            OnWallpaper(compositorBlur = true) {
                AppDrawer(apps = all, profiles = emptyList(), loader = loader, showLabels = true,
                    onLaunch = { _, _, _ -> }, onLongPress = {}, onClose = {}, onQuietMode = { _, _ -> }, wallpaperBlurred = true)
            }
        }
    }

    @Test
    fun drawer() {
        val all = apps(30)
        render("launcher_drawer") {
            OnWallpaper {
                AppDrawer(apps = all, profiles = emptyList(), loader = loader, showLabels = true,
                    onLaunch = { _, _, _ -> }, onLongPress = {}, onClose = {}, onQuietMode = { _, _ -> })
            }
        }
    }
}
