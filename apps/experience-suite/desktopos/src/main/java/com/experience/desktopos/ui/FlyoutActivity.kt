package com.experience.desktopos.ui

import android.app.Activity
import android.app.ActivityOptions
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.unit.dp
import com.experience.design.theme.ExperienceTheme
import com.experience.desktopos.desktop
import com.experience.desktopos.model.TaskbarPosition
import com.experience.desktopos.model.WindowGeometry
import com.experience.desktopos.system.Hidden
import com.experience.desktopos.system.PowerResult
import com.experience.desktopos.system.SystemPanels
import java.time.LocalDate
import java.time.ZoneId
import kotlin.math.min

/**
 * Start menu, tray flyouts and the desktop's context menus in a translucent full-screen task above
 * all windows, so they get keyboard focus and are never covered by a window. A click outside the
 * panel, Esc, or leaving (another window, Home) closes it.
 */
class FlyoutActivity : ComponentActivity() {
    enum class Panel { START, CALENDAR, VOLUME, MENU }

    /** A context menu to show: its items, title and where (px, display coordinates). */
    class MenuRequest(val screenPosition: Offset, val items: List<MenuItem>, val title: String?)

    private var panel by mutableStateOf(Panel.START)
    private var query by mutableStateOf("")
    private var menu by mutableStateOf<MenuRequest?>(null)
    private var generation by mutableStateOf(0)
    private val handler = Handler(Looper.getMainLooper())
    private var resumed = false
    private val services get() = desktop

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        read(intent)
        setContent {
            val settings by services.store.settings.collectAsState()
            ExperienceTheme(seedOverride = settings.accentSeed) {
                FlyoutRoot(panel, settings.taskbarPosition)
            }
        }
    }

    private fun read(i: Intent?) {
        panel = runCatching { Panel.valueOf(i?.getStringExtra(EXTRA_PANEL) ?: "") }.getOrDefault(Panel.START)
        query = i?.getStringExtra(EXTRA_QUERY).orEmpty()
        menu = if (panel == Panel.MENU) pendingMenu.also { pendingMenu = null } else null
        // A menu request that is gone (process restarted) shows nothing.
        if (panel == Panel.MENU && menu == null) finish()
        generation++
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        val next = runCatching { Panel.valueOf(intent.getStringExtra(EXTRA_PANEL) ?: "") }.getOrDefault(Panel.START)
        if (next != Panel.MENU && next == panel && intent.getStringExtra(EXTRA_QUERY).isNullOrEmpty()) { finish(); return }
        read(intent)
    }

    override fun onStart() {
        super.onStart()
        // Balanced with onStop (a pause/resume, e.g. for the Meta key's assist activity, must not
        // start the pollers a second time).
        services.start()
    }

    override fun onResume() {
        super.onResume()
        current = java.lang.ref.WeakReference(this)
        resumed = true
        showing = panel
    }

    override fun onPause() {
        super.onPause()
        resumed = false
        showing = null
        lastPanel = panel
        hiddenAt = SystemClock.uptimeMillis()
        // Leaving closes the flyout; a pause that is only for a new intent resumes at once.
        handler.postDelayed({ if (!resumed && !isFinishing) finish() }, 150)
    }

    override fun onStop() {
        services.stop()
        super.onStop()
        if (!isChangingConfigurations && !isFinishing) finish()
    }

    override fun finish() {
        super.finish()
        @Suppress("DEPRECATION") overridePendingTransition(0, 0)
    }

    private fun toast(text: String) = Toast.makeText(this, text, Toast.LENGTH_LONG).show()

    private fun powerMessage(r: PowerResult) {
        when (r) {
            PowerResult.NOT_PERMITTED -> toast("This needs Experience Desktop OS (the shell is not a privileged system app here).")
            PowerResult.FAILED -> toast("That did not work on this device.")
            else -> Unit
        }
    }

    private fun startActions() = StartActions(
        launch = { id -> if (services.launcher.launch(this, id)) finish() else toast("This app cannot be opened.") },
        pinToStart = { id, pin -> services.pinToStart(id, pin) },
        pinToTaskbar = { id, pin -> services.pinToTaskbar(id, pin) },
        addToDesktop = { id, add -> services.addToDesktop(id, add) },
        appInfo = { pkg -> services.launcher.open(this, SystemPanels.appInfo(pkg)); finish() },
        // New tasks: started into this flyout's task they would stay full screen above the desktop.
        uninstall = { pkg -> runCatching { startActivity(SystemPanels.uninstall(pkg).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }; finish() },
        settings = {
            if (!services.launcher.open(this, Intent(this, SettingsActivity::class.java))) toast("Experience Desktop settings cannot be opened.")
            finish()
        },
        lock = { powerMessage(services.power.lock(this)); finish() },
        sleep = { powerMessage(services.power.sleep(this)); finish() },
        restart = { powerMessage(services.power.restart()) },
        shutDown = { powerMessage(services.power.shutDown()) },
        close = { finish() },
    )

    @Composable
    private fun FlyoutRoot(panel: Panel, position: TaskbarPosition) {
        val none = remember { MutableInteractionSource() }
        if (panel == Panel.MENU) {
            menu?.let { MenuLayer(it, none) }
            return
        }
        val bar = WindowGeometry.TASKBAR_DP.dp
        BoxWithConstraints(
            Modifier
                .fillMaxSize()
                .clickable(interactionSource = none, indication = null) { finish() }
                .windowInsetsPadding(WindowInsets.systemBars)
                .padding(start = if (position == TaskbarPosition.LEFT) bar else 0.dp, bottom = if (position == TaskbarPosition.BOTTOM) bar else 0.dp)
                .padding(10.dp),
        ) {
            val swallow = Modifier.pointerInput(Unit) { detectTapGestures { } }
            // Tray flyouts open next to the tray: bottom right, or bottom left beside a left taskbar.
            val trayCorner = if (position == TaskbarPosition.LEFT) Alignment.BottomStart else Alignment.BottomEnd
            when (panel) {
                Panel.START -> {
                    val state by services.startState.collectAsState()
                    val w = min(maxWidth.value, 720f).dp
                    val h = min(maxHeight.value, 760f).dp
                    Box(Modifier.align(Alignment.BottomStart).then(swallow)) {
                        androidx.compose.runtime.key(generation) {
                            StartMenu(state, services.apps, startActions(), Modifier.size(w, h), initialQuery = query)
                        }
                    }
                }
                Panel.CALENDAR -> {
                    val tray by services.desktopState.collectAsState()
                    val now by services.status.now.collectAsState()
                    Box(Modifier.align(trayCorner).then(swallow)) {
                        CalendarFlyout(
                            time = tray.tray.time,
                            longDate = com.experience.desktopos.model.ClockFormat.longDate(now, ZoneId.systemDefault()),
                            today = LocalDate.now(),
                            onDateSettings = { services.launcher.open(this@FlyoutActivity, SystemPanels.dateSettings); finish() },
                        )
                    }
                }
                Panel.VOLUME -> {
                    val v by services.status.volume.collectAsState()
                    Box(Modifier.align(trayCorner).then(swallow)) {
                        VolumeFlyout(
                            v.level, v.max, v.muted,
                            onLevel = { services.status.setVolume(it) },
                            onMute = { services.status.toggleMute() },
                            onSoundSettings = { services.launcher.open(this@FlyoutActivity, SystemPanels.soundSettings); finish() },
                        )
                    }
                }
                Panel.MENU -> Unit // drawn by MenuLayer above
            }
        }
    }

    /**
     * A context menu of the desktop at the place it was asked for (the flyout's window covers the
     * display like the desktop's, so only the window origins differ). An item that asks first
     * ([MenuItem.confirm]) shows its question in the middle of the screen.
     */
    @Composable
    private fun MenuLayer(request: MenuRequest, none: MutableInteractionSource) {
        var confirming by remember(request) { mutableStateOf<MenuItem?>(null) }
        val view = LocalView.current
        val focus = remember(request) { FocusRequester() }
        Box(
            Modifier
                .fillMaxSize()
                .clickable(interactionSource = none, indication = null) { finish() }
                .onEscape { finish() },
        ) {
            val swallow = Modifier.pointerInput(Unit) { detectTapGestures { } }
            val c = confirming
            if (c?.confirm != null) {
                ConfirmCard(c.confirm, onCancel = { finish() }, onConfirm = { c.onClick(); finish() }, modifier = Modifier.align(Alignment.Center).then(swallow))
            } else {
                AtWindowPositionLayout(request.screenPosition - windowOrigin(view), Modifier.fillMaxSize()) {
                    MenuCard(
                        request.items, onDismiss = { finish() }, modifier = swallow, title = request.title, firstFocus = focus,
                        onItem = { if (it.confirm != null) confirming = it else { it.onClick(); finish() } },
                    )
                }
                LaunchedEffect(request) { runCatching { focus.requestFocus() } }
            }
        }
    }

    companion object {
        const val EXTRA_PANEL = "com.experience.desktopos.PANEL"
        const val EXTRA_QUERY = "com.experience.desktopos.QUERY"
        @Volatile private var current: java.lang.ref.WeakReference<FlyoutActivity>? = null

        @Volatile private var showing: Panel? = null
        @Volatile private var lastPanel: Panel? = null
        @Volatile private var hiddenAt = 0L

        /** A flyout hidden this recently was closed by the same key press that asks to toggle it. */
        private const val TOGGLE_WINDOW_MS = 500L

        /**
         * Opens [panel], or closes it when it is showing (or was closed by this very key press).
         * Started in a full-screen task even on a freeform (PC mode) display.
         */
        fun toggle(context: Context, panel: Panel, query: String? = null) {
            val justHidden = showing == null && lastPanel == panel && SystemClock.uptimeMillis() - hiddenAt < TOGGLE_WINDOW_MS
            if (query == null && (showing == panel || justHidden)) {
                // Close it. A flyout paused by this very key press (Home, the Meta key's assist
                // activity) would otherwise come back when that one finishes.
                current?.get()?.takeIf { !it.isFinishing && !it.isDestroyed }?.finish()
                return
            }
            val opts = ActivityOptions.makeBasic().also { Hidden.setLaunchWindowingMode(it, Hidden.WINDOWING_MODE_FULLSCREEN) }
            runCatching { context.startActivity(intent(context, panel, query), opts.toBundle()) }
        }

        /** The menu [showMenu] asked for, taken by the flyout when it reads its intent. */
        @Volatile private var pendingMenu: MenuRequest? = null

        /** Shows a context menu of the desktop above every window (see [MenuHost]). */
        fun showMenu(context: Context, screenPosition: Offset, items: List<MenuItem>, title: String?) {
            pendingMenu = MenuRequest(screenPosition, items, title)
            val opts = ActivityOptions.makeBasic().also { Hidden.setLaunchWindowingMode(it, Hidden.WINDOWING_MODE_FULLSCREEN) }
            runCatching { context.startActivity(intent(context, Panel.MENU, null), opts.toBundle()) }
                .onFailure { pendingMenu = null }
        }

        private fun intent(context: Context, panel: Panel, query: String?) =
            Intent(context, FlyoutActivity::class.java)
                .putExtra(EXTRA_PANEL, panel.name)
                .apply { if (query != null) putExtra(EXTRA_QUERY, query) }
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or (if (context is Activity) 0 else Intent.FLAG_ACTIVITY_NO_ANIMATION))
    }
}

/**
 * Target of the assist action (a lone Meta key press, via Settings.Secure.ASSISTANT) and of the
 * keyboard's All apps key: toggles Start and finishes at once (Theme.NoDisplay).
 */
class StartKeyActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        FlyoutActivity.toggle(this, FlyoutActivity.Panel.START)
        finish()
    }
}
