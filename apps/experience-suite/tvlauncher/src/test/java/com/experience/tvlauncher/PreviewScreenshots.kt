package com.experience.tvlauncher

import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import android.view.KeyEvent
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.ComposeView
import androidx.core.content.ContextCompat
import androidx.core.graphics.drawable.toBitmap
import com.experience.design.theme.ExperienceTheme
import com.experience.tvlauncher.data.AppVisual
import com.experience.tvlauncher.model.HomeCustomization
import com.experience.tvlauncher.model.HomeModel
import com.experience.tvlauncher.model.TvApp
import com.experience.tvlauncher.ui.AppMenuContent
import com.experience.tvlauncher.ui.HomeActions
import com.experience.tvlauncher.ui.HomeScreen
import com.experience.tvlauncher.ui.SidePanelContent
import com.experience.tvlauncher.ui.TvBackdrop
import com.experience.tvlauncher.ui.customizeItems
import com.experience.tvlauncher.ui.notificationItems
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
 * Run one test at a time (--tests '*PreviewScreenshots.home') if focus does not show:
 * in a shared Robolectric JVM, focus visuals of later tests were seen not to be drawn
 * (render() now leaves touch mode first, which should prevent that).
 *
 * Renders the TV home to $EXPERIENCE_PREVIEW_DIR at 1920x1080 (960x540dp, xhdpi, the
 * tv_1080p profile). Design previews, not assertions: rendered by Robolectric's native
 * graphics, not by an Android TV device.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [30], qualifiers = "w960dp-h540dp-land-television-xhdpi")
class PreviewScreenshots {

    private val outDir = File(System.getenv("EXPERIENCE_PREVIEW_DIR") ?: System.getProperty("java.io.tmpdir"))

    /** Renders [content]; [keys] are D-pad key codes sent once laid out (to show focus). */
    private fun render(name: String, keys: List<Int> = emptyList(), content: @Composable () -> Unit) {
        val activity = Robolectric.buildActivity(ComponentActivity::class.java).setup().get()
        val view = ComposeView(activity).apply { setContent(content) }
        activity.setContentView(view)
        val m = activity.resources.displayMetrics
        val decor: View = activity.window.decorView
        repeat(5) {
            shadowOf(Looper.getMainLooper()).idleFor(600, TimeUnit.MILLISECONDS)
            decor.measure(
                View.MeasureSpec.makeMeasureSpec(m.widthPixels, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(m.heightPixels, View.MeasureSpec.EXACTLY),
            )
            decor.layout(0, 0, m.widthPixels, m.heightPixels)
            if (it == 1) {
                // Focus is drawn only outside touch mode; an earlier test in the same JVM can
                // leave Robolectric in touch mode.
                androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().setInTouchMode(false)
                view.requestFocus()
            }
            // Keys go after the home's own first-card focus request has settled.
            if (it == 3) {
                keys.forEach { code ->
                    view.dispatchKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, code))
                    view.dispatchKeyEvent(KeyEvent(KeyEvent.ACTION_UP, code))
                    shadowOf(Looper.getMainLooper()).idleFor(400, TimeUnit.MILLISECONDS)
                }
            }
        }
        val bmp = Bitmap.createBitmap(m.widthPixels, m.heightPixels, Bitmap.Config.ARGB_8888)
        decor.draw(Canvas(bmp))
        outDir.mkdirs()
        FileOutputStream(File(outDir, "$name.png")).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    private val noActions = object : HomeActions {
        override fun launch(app: TvApp) = Unit
        override fun search() = Unit
        override fun openSettings() = Unit
        override fun openNetworkSettings() = Unit
        override fun openInput(input: TvInputItem) = Unit
        override fun openNotification(n: TvNotification) = Unit
        override fun dismissNotification(n: TvNotification) = Unit
        override fun enableNotifications() = Unit
        override fun appInfo(app: TvApp) = Unit
        override fun uninstall(app: TvApp) = Unit
        override fun toggleFavourite(key: String) = Unit
        override fun hide(key: String) = Unit
        override fun unhide(key: String) = Unit
        override fun move(row: com.experience.tvlauncher.model.HomeRow, shown: List<String>, key: String, delta: Int) = Unit
        override fun setRowHidden(row: com.experience.tvlauncher.model.HomeRow, hidden: Boolean) = Unit
        override fun resetOrder() = Unit
    }

    /**
     * The real TV banner of an Experience app, read from its module's sources (the Gradle
     * test working directory is this module's directory); null (icon tile) if not found.
     */
    private fun moduleBanner(pkg: String): ImageBitmap? {
        val module = pkg.removePrefix("com.experience.")
        val f = File("../$module/src/main/res/drawable-xhdpi/tv_banner.png")
        return if (f.isFile) android.graphics.BitmapFactory.decodeFile(f.path)?.asImageBitmap() else null
    }

    /** Sample apps; each Experience app shows its own banner, other apps an icon tile. */
    private fun sample(): HomeState {
        val ctx = org.robolectric.RuntimeEnvironment.getApplication()
        val icon: ImageBitmap = ContextCompat.getDrawable(ctx, R.mipmap.ic_launcher)!!.toBitmap(144, 144).asImageBitmap()
        val apps = listOf(
            TvApp("com.experience.settings/.MainActivity", "com.experience.settings", "Experience Settings", true, true),
            TvApp("com.experience.files/.MainActivity", "com.experience.files", "Files", true, true),
            TvApp("com.experience.gallery/.MainActivity", "com.experience.gallery", "Gallery", true, true),
            TvApp("com.experience.notes/.MainActivity", "com.experience.notes", "Notes", true, true),
            TvApp("com.experience.clock/.MainActivity", "com.experience.clock", "Clock", true, true),
            TvApp("com.android.vending/.TvMain", "com.android.vending", "Google Play Store", true, true),
            TvApp("com.android.tv/.MainActivity", "com.android.tv", "Live Channels", true, true),
            TvApp("org.example.video/.Main", "org.example.video", "Video player", true, false),
            TvApp("com.google.android.gms/.Settings", "com.google.android.gms", "Google settings", false, true),
            TvApp("org.example.browser/.Main", "org.example.browser", "Browser", false, false),
        )
        val visuals = apps.associate { it.key to AppVisual(if (it.experience) moduleBanner(it.packageName) else null, icon) }
        val c = HomeCustomization(favourites = listOf("com.android.tv/.MainActivity", "com.experience.notes/.MainActivity"))
        return HomeState(HomeModel.rows(apps, c), visuals, apps, c, loaded = true)
    }

    private val now = 1_765_000_000_000L

    @Composable
    fun HomeContent() {
        val s = remember { sample() }
        HomeScreen(s, NetStatus.WIFI, listOf(TvInputItem("hdmi1", "HDMI 1", true)), emptyList(), true, 0, noActions, nowOverride = now)
    }

    @Test
    fun home() = render("tv_home") { ExperienceTheme(darkTheme = true) { HomeContent() } }

    @Test
    fun homeCardFocused() = render("tv_home_focus", listOf(KeyEvent.KEYCODE_DPAD_RIGHT)) {
        ExperienceTheme(darkTheme = true) { HomeContent() }
    }

    @Test
    fun homeLightSeed() = render("tv_home_accent") {
        ExperienceTheme(darkTheme = true, seedOverride = 0xFF1F7A4D.toInt()) {
            HomeScreen(sample(), NetStatus.ETHERNET, emptyList(), listOf(notification()), true, 0, noActions, nowOverride = now)
        }
    }

    private fun notification() = TvNotification("k", "com.experience.clock", "Clock", "Alarm in 10 minutes", "07:30 · Weekdays", now, true, null)

    @Test
    fun menu() = render("tv_menu") {
        ExperienceTheme(darkTheme = true) {
            Box(Modifier.fillMaxSize()) {
                TvBackdrop()
                Box(Modifier.align(Alignment.Center)) {
                    AppMenuContent(sample().apps[7], favourite = false, canMove = true, {}, {}, {}, {}, {}, {})
                }
            }
        }
    }

    @Test
    fun sheets() = render("tv_sheets") {
        ExperienceTheme(darkTheme = true) {
            val s = sample()
            Box(Modifier.fillMaxSize()) {
                TvBackdrop()
                Box(Modifier.align(Alignment.CenterStart)) { SidePanelContent("n", "Notifications") { notificationItems(listOf(notification()), true, noActions) } }
                Box(Modifier.align(Alignment.CenterEnd)) { SidePanelContent("c", "Customize home") { customizeItems(s, noActions) } }
            }
        }
    }
}
