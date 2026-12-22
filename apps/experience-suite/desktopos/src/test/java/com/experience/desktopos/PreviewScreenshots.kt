package com.experience.desktopos

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.drawable.GradientDrawable
import android.os.Looper
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.unit.dp
import com.experience.desktopos.model.AppId
import com.experience.desktopos.model.AppInfo
import com.experience.desktopos.model.BatteryStatus
import com.experience.desktopos.model.DesktopSettings
import com.experience.desktopos.model.Grants
import com.experience.desktopos.model.Capabilities
import com.experience.desktopos.model.NetworkKind
import com.experience.desktopos.model.NetworkStatus
import com.experience.desktopos.model.TaskModel
import com.experience.desktopos.model.TaskbarPosition
import com.experience.desktopos.model.VolumeStatus
import com.experience.desktopos.model.WallpaperRenderer
import com.experience.desktopos.model.WindowGeometry
import com.experience.desktopos.model.WindowTask
import com.experience.desktopos.ui.AboutScreen
import com.experience.desktopos.ui.AboutUiState
import com.experience.desktopos.ui.CalendarFlyout
import com.experience.desktopos.ui.DesktopActions
import com.experience.desktopos.ui.DesktopScreen
import com.experience.desktopos.ui.DesktopUiState
import com.experience.desktopos.ui.IconSource
import com.experience.desktopos.ui.LicencesScreen
import com.experience.desktopos.ui.ConfirmCard
import com.experience.desktopos.ui.MenuCard
import com.experience.desktopos.ui.taskbarMenu
import com.experience.desktopos.ui.PowerOptions
import com.experience.desktopos.ui.SettingsActions
import com.experience.desktopos.ui.SettingsScreen
import com.experience.desktopos.ui.SettingsUiState
import com.experience.desktopos.ui.StartActions
import com.experience.desktopos.ui.StartMenu
import com.experience.desktopos.ui.StartUiState
import com.experience.desktopos.ui.StartView
import com.experience.desktopos.ui.TrayState
import com.experience.desktopos.ui.VolumeFlyout
import com.experience.desktopos.ui.powerMenu
import com.experience.desktopos.model.AboutInfo
import com.experience.design.theme.ExperienceTheme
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
import java.time.LocalDate
import java.util.concurrent.TimeUnit
import kotlin.math.min

/**
 * Renders the desktop, the Start menu, the flyouts and the settings with Robolectric's native
 * graphics (Android 13) and writes PNGs to $EXPERIENCE_PREVIEW_DIR (design previews: they also
 * prove every screen composes with sample data). Desktop at 1920x1080 (1280x720 dp at 1.5x), plus
 * 1280x720 and 3840x2160 renders of the desktop to check scaling. Not a device test.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [33], qualifiers = "w1280dp-h720dp-land-hdpi")
class PreviewScreenshots {
    private val outDir = File(System.getenv("EXPERIENCE_PREVIEW_DIR") ?: System.getProperty("java.io.tmpdir"))

    private val names = listOf(
        "Files", "Jellyfish", "Notes", "Calculator", "Calendar", "Clock", "Gallery", "Converter", "Music", "Droid-ify",
        "Settings", "Camera", "Email", "Etar", "Messaging", "F-Droid Privileged", "Phonograph", "Recorder", "Terminal", "Weather",
        "Contacts", "Maps", "Podcasts", "Keyboard", "Photos editor", "Documents", "Clock widget", "Updater", "Video player", "Books",
    )
    private val palette = intArrayOf(0xFF4355B9.toInt(), 0xFF53DBC9.toInt(), 0xFFF56ED6.toInt(), 0xFFFFB4A5.toInt(), 0xFF7A3FF2.toInt(), 0xFFDDB8FF.toInt(), 0xFF2EC4B6.toInt(), 0xFFFF8FA3.toInt())

    private val apps: List<AppInfo> = names.map { n ->
        val pkg = "org.example." + n.lowercase().replace(Regex("[^a-z]"), "")
        AppInfo(AppId(pkg, "$pkg.Main"), n, isSystem = n == "Settings")
    }

    /** Sample icons: rounded gradient squares with the app's initial. */
    private val icons = object : IconSource {
        private val cache = HashMap<String, ImageBitmap>()
        private fun make(packageName: String): ImageBitmap = cache.getOrPut(packageName) {
            val i = (packageName.hashCode() and 0x7fffffff) % palette.size
            val b = Bitmap.createBitmap(144, 144, Bitmap.Config.ARGB_8888)
            val c = Canvas(b)
            GradientDrawable(GradientDrawable.Orientation.TL_BR, intArrayOf(palette[i], palette[(i + 3) % palette.size])).apply {
                cornerRadius = 40f; setBounds(0, 0, 144, 144); draw(c)
            }
            val p = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xFFFFFFFF.toInt(); textSize = 72f; textAlign = Paint.Align.CENTER; isFakeBoldText = true }
            val label = apps.firstOrNull { it.id.packageName == packageName }?.label ?: "?"
            c.drawText(label.take(1), 72f, 98f, p)
            b.asImageBitmap()
        }
        override fun peek(id: AppId?, packageName: String) = make(packageName)
        override suspend fun load(id: AppId?, packageName: String) = make(packageName)
    }

    private fun app(label: String) = apps.first { it.label == label }

    private fun desktopState(settings: DesktopSettings = DesktopSettings(), notice: String? = null): DesktopUiState {
        val pins = listOf("Files", "Jellyfish", "Settings").map { app(it).id }
        val windows = listOf(
            WindowTask(11, app("Files").id.packageName, null, null),
            WindowTask(12, app("Jellyfish").id.packageName, null, "Experience Desktop OS"),
            WindowTask(13, app("Notes").id.packageName, null, null),
            WindowTask(14, app("Files").id.packageName, null, null),
        )
        return DesktopUiState(
            settings = settings,
            desktopIcons = listOf("Files", "Jellyfish", "Notes", "Droid-ify", "Settings").map { app(it) },
            taskbar = TaskModel.taskbarItems(pins, windows, activeTaskId = 12, labelOf = { id, p -> apps.firstOrNull { it.id == id || it.id.packageName == p }?.label ?: p }),
            tray = TrayState(
                time = "14:32", date = "22/12/2026",
                battery = BatteryStatus(present = true, percent = 76, charging = false),
                network = NetworkStatus(NetworkKind.WIFI, 3, validated = true),
                volume = VolumeStatus(9, 15, false),
                notificationCount = 3,
            ),
            notice = notice,
            canForceStop = true,
            taskbarPins = pins,
        )
    }

    private val startState = StartUiState(
        apps = apps,
        pinned = listOf("Files", "Jellyfish", "Notes", "Calculator", "Calendar", "Clock", "Gallery", "Converter", "Music", "Droid-ify", "Camera", "Settings").map { app(it) },
        recent = listOf("Notes", "Jellyfish", "Files", "Calculator").map { app(it) },
        taskbarPins = listOf(app("Files").id),
        desktopIcons = listOf(app("Files").id),
        userLabel = "Experience PC",
        power = PowerOptions(lock = true, sleep = true, restart = true, shutDown = true),
    )

    private val wallpaper: ImageBitmap by lazy {
        Bitmap.createBitmap(WallpaperRenderer.render(960, 540), 960, 540, Bitmap.Config.ARGB_8888).asImageBitmap()
    }

    /** The system wallpaper, which the real desktop window shows through its transparent background. */
    @Composable
    private fun OnWallpaper(content: @Composable () -> Unit) {
        ExperienceTheme(darkTheme = true, seedOverride = 0xFF4355B9.toInt()) {
            Box(Modifier.fillMaxSize()) {
                Image(wallpaper, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
                content()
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
        decor.draw(Canvas(bmp))
        outDir.mkdirs()
        val f = File(outDir, "${name}_${m.widthPixels}x${m.heightPixels}.png")
        FileOutputStream(f).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
        assertTrue(f.length() > 0)
    }

    @Test fun desktop() = render("desktopos_desktop") {
        OnWallpaper { DesktopScreen(desktopState(), icons, DesktopActions()) }
    }

    @Test fun desktopWithMenuAndNotice() = render("desktopos_desktop_menu") {
        val notice = "Experience Desktop is running as a normal app, so some features are limited: " +
            Capabilities.limitations(Grants()).take(3).joinToString("; ") { it.feature } + ". See Experience Desktop settings."
        OnWallpaper { DesktopScreen(desktopState(notice = notice), icons, DesktopActions(), desktopMenuAt = Offset(900f, 420f), inlineMenus = true) }
    }

    /** A taskbar button's menu and the force-stop question, as the flyout shows them. */
    @Test fun taskbarMenuAndForceStop() = render("desktopos_taskbar_menu") {
        val state = desktopState()
        val item = state.taskbar.first { it.running }.copy(canForceStop = true)
        val menu = taskbarMenu(item, DesktopActions(), canForceStop = true)
        OnWallpaper {
            DesktopScreen(state, icons, DesktopActions())
            Box(Modifier.fillMaxSize()) {
                Box(Modifier.align(Alignment.BottomStart).padding(start = 380.dp, bottom = 72.dp)) {
                    MenuCard(menu, onDismiss = {}, title = item.label)
                }
                Box(Modifier.align(Alignment.TopCenter).padding(top = 160.dp)) {
                    ConfirmCard(menu.last().confirm!!, onCancel = {}, onConfirm = {})
                }
            }
        }
    }

    @Test fun desktopLeftTaskbar() = render("desktopos_desktop_left") {
        OnWallpaper { DesktopScreen(desktopState(DesktopSettings(taskbarPosition = TaskbarPosition.LEFT)), icons, DesktopActions()) }
    }

    @Config(qualifiers = "w1280dp-h720dp-land-mdpi")
    @Test fun desktop720p() = render("desktopos_desktop") {
        OnWallpaper { DesktopScreen(desktopState(), icons, DesktopActions()) }
    }

    @Config(qualifiers = "w1920dp-h1080dp-land-xhdpi")
    @Test fun desktop4k() = render("desktopos_desktop") {
        OnWallpaper { DesktopScreen(desktopState(), icons, DesktopActions()) }
    }

    /** The Start menu as the flyout shows it: over the desktop, above the taskbar. */
    @Composable
    private fun StartOver(view: StartView = StartView.HOME, query: String = "", power: Boolean = false) {
        OnWallpaper {
            DesktopScreen(desktopState(), icons, DesktopActions())
            BoxWithConstraints(Modifier.fillMaxSize().padding(bottom = WindowGeometry.TASKBAR_DP.dp).padding(10.dp)) {
                val w = min(maxWidth.value, 720f).dp
                val h = min(maxHeight.value, 760f).dp
                Box(Modifier.align(Alignment.BottomStart)) {
                    StartMenu(startState, icons, StartActions(), Modifier.size(w, h), initialQuery = query, initialView = view, focusSearch = false)
                    if (power) {
                        Box(Modifier.align(Alignment.BottomEnd).padding(end = 16.dp, bottom = 64.dp)) {
                            MenuCard(powerMenu(startState.power, StartActions()), onDismiss = {}, title = "Power")
                        }
                    }
                }
            }
        }
    }

    @Test fun startMenu() = render("desktopos_start") { StartOver() }
    @Test fun startMenuPower() = render("desktopos_start_power") { StartOver(power = true) }
    @Test fun startAllAppsList() = render("desktopos_start_allapps") { StartOver(view = StartView.ALL_LIST) }
    @Test fun startAllAppsGrid() = render("desktopos_start_allapps_grid") { StartOver(view = StartView.ALL_GRID) }
    @Test fun startSearch() = render("desktopos_start_search") { StartOver(query = "cal") }

    @Test fun trayFlyouts() = render("desktopos_flyouts") {
        OnWallpaper {
            DesktopScreen(desktopState(), icons, DesktopActions())
            Box(Modifier.fillMaxSize().padding(bottom = WindowGeometry.TASKBAR_DP.dp).padding(10.dp)) {
                Box(Modifier.align(Alignment.BottomEnd)) {
                    CalendarFlyout("14:32", "Tuesday, 22 December 2026", LocalDate.of(2026, 12, 22), onDateSettings = {}, locale = java.util.Locale.UK)
                }
                Box(Modifier.align(Alignment.BottomEnd).padding(end = 360.dp)) {
                    VolumeFlyout(9, 15, false, onLevel = {}, onMute = {}, onSoundSettings = {})
                }
            }
        }
    }

    private val settingsState = SettingsUiState(
        settings = DesktopSettings(accentSeed = 0xFF4355B9.toInt()),
        taskbarPins = listOf("Files", "Jellyfish", "Settings").map { app(it) },
        limitations = emptyList(),
        freeform = true,
        canWriteSecure = true,
    )

    @Test fun settings() = render("desktopos_settings") {
        ExperienceTheme(darkTheme = true, seedOverride = 0xFF4355B9.toInt()) { SettingsScreen(settingsState, SettingsActions()) }
    }

    @Test fun settingsSideloaded() = render("desktopos_settings_sideloaded") {
        ExperienceTheme(darkTheme = false, seedOverride = 0xFF4355B9.toInt()) {
            SettingsScreen(settingsState.copy(limitations = Capabilities.limitations(Grants()), freeform = false, canWriteSecure = false), SettingsActions())
        }
    }

    @Test fun about() = render("desktopos_about") {
        ExperienceTheme(darkTheme = true, seedOverride = 0xFF4355B9.toInt()) {
            AboutScreen(
                AboutUiState(
                    osVersion = "1.0", shellVersion = "1.0", base = AboutInfo.BASE, android = "13 (API 33)",
                    kernel = "6.1.112-gloria-xanmod1", kernelSource = AboutInfo.KERNEL_SOURCE,
                ),
                onLicences = {}, onBack = {},
            )
        }
    }

    @Test fun licences() = render("desktopos_licences") {
        ExperienceTheme(darkTheme = true, seedOverride = 0xFF4355B9.toInt()) { LicencesScreen(onBack = {}) }
    }
}
