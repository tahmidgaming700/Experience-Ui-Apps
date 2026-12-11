package com.experience.launcher.ui

import android.annotation.SuppressLint
import android.content.Context
import android.os.Bundle
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.PagerState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Apps
import androidx.compose.material.icons.outlined.TouchApp
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.SideEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.experience.design.theme.ExperienceShape
import com.experience.design.theme.glass
import com.experience.launcher.data.IconLoader
import com.experience.launcher.data.LauncherApp
import com.experience.launcher.data.LauncherPrefs
import com.experience.launcher.model.GridSpec
import com.experience.launcher.model.HomeLayout

/** Callbacks shared by the home grid and the dock. */
class HomeActions(
    val onLaunch: (LauncherApp, android.graphics.Rect?, Bundle?) -> Unit,
    val onAppLongPress: (LauncherApp) -> Unit,
    val onHomeLongPress: () -> Unit,
    val onOpenDrawer: () -> Unit,
)

/**
 * Expands the notification shade (swipe down on home). StatusBarManager is a hidden
 * service; the call needs only the normal EXPAND_STATUS_BAR permission.
 */
@SuppressLint("WrongConstant")
fun expandNotifications(context: Context) {
    runCatching {
        val sbm = context.getSystemService("statusbar") ?: return
        sbm.javaClass.getMethod("expandNotificationsPanel").invoke(sbm)
    }
}

/**
 * One UI Home-style home screen: paged app grid on the wallpaper, page dots, and a
 * floating glass dock. Swipe up opens the app drawer, swipe down the notifications.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun HomeScreen(
    homeApps: List<LauncherApp>,
    dockApps: List<LauncherApp>,
    prefs: LauncherPrefs,
    columns: Int,
    pagerState: PagerState,
    onPageCount: (Int) -> Unit,
    loader: IconLoader,
    actions: HomeActions,
) {
    val context = LocalContext.current
    val threshold = with(LocalDensity.current) { 48.dp.toPx() }
    Column(
        Modifier
            .fillMaxSize()
            .windowInsetsPadding(WindowInsets.safeDrawing)
            .pointerInput(Unit) { detectTapGestures(onLongPress = { actions.onHomeLongPress() }) }
            .pointerInput(Unit) {
                var total = 0f
                detectVerticalDragGestures(
                    onDragStart = { total = 0f },
                    onDragEnd = {
                        if (total < -threshold) actions.onOpenDrawer()
                        else if (total > threshold) expandNotifications(context)
                    },
                    onVerticalDrag = { change, amount -> total += amount; change.consume() },
                )
            },
    ) {
        if (prefs.showClock) ClockHeader()
        BoxWithConstraints(Modifier.weight(1f).fillMaxWidth()) {
            val rows = GridSpec.homeRows(maxHeight.value.toInt() - 24)
            val pages = GridSpec.pages(homeApps, rows * columns)
            SideEffect { onPageCount(pages.size) }
            if (homeApps.isEmpty()) EmptyHomeHint(Modifier.align(Alignment.Center))
            HorizontalPager(state = pagerState, modifier = Modifier.fillMaxSize(), key = { it }) { page ->
                HomePage(pages.getOrElse(page) { emptyList() }, rows, columns, prefs.showLabels, loader, actions)
            }
            if (pages.size > 1) {
                PageDots(pagerState.currentPage, pages.size, Modifier.align(Alignment.BottomCenter).padding(bottom = 6.dp))
            }
        }
        Dock(dockApps, prefs, loader, actions)
    }
}

@Composable
private fun EmptyHomeHint(modifier: Modifier) {
    Column(modifier.padding(32.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Icon(Icons.Outlined.TouchApp, contentDescription = null, tint = Color.White, modifier = Modifier.size(40.dp))
        Text(
            "Swipe up for all apps. Hold an app to add it here.",
            style = wallpaperTextStyle(MaterialTheme.typography.bodyLarge),
            textAlign = TextAlign.Center,
        )
    }
}

@Composable
private fun HomePage(
    items: List<LauncherApp>,
    rows: Int,
    columns: Int,
    showLabels: Boolean,
    loader: IconLoader,
    actions: HomeActions,
) {
    Column(Modifier.fillMaxSize().padding(horizontal = 10.dp, vertical = 4.dp)) {
        for (r in 0 until rows) {
            Row(Modifier.weight(1f).fillMaxWidth()) {
                for (c in 0 until columns) {
                    val app = items.getOrNull(r * columns + c)
                    Box(Modifier.weight(1f).fillMaxHeight(), contentAlignment = Alignment.Center) {
                        if (app != null) {
                            AppTile(
                                app = app, loader = loader, showLabel = showLabels, onWallpaper = true,
                                onLaunch = { b, o -> actions.onLaunch(app, b, o) },
                                onLongPress = { actions.onAppLongPress(app) },
                            )
                        }
                    }
                }
            }
        }
    }
}

/** One UI page dots in a small glass pill; the current page is a wider pill. */
@Composable
internal fun PageDots(current: Int, count: Int, modifier: Modifier = Modifier) {
    Row(
        modifier
            .glass(ExperienceShape.pill, Color.White, alpha = 0.16f, elevation = 0.dp, borderAlpha = 0.25f, sheen = 0.1f)
            .padding(horizontal = 10.dp, vertical = 6.dp)
            .semantics(mergeDescendants = true) { contentDescription = "Page ${current + 1} of $count" },
        horizontalArrangement = Arrangement.spacedBy(6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        repeat(count) { i ->
            Box(
                Modifier
                    .animateContentSize()
                    .height(6.dp)
                    .width(if (i == current) 18.dp else 6.dp)
                    .background(Color.White.copy(alpha = if (i == current) 1f else 0.5f), CircleShape),
            )
        }
    }
}

/** Floating glass dock: up to five favourites and, optionally, an all-apps button. */
@Composable
private fun Dock(apps: List<LauncherApp>, prefs: LauncherPrefs, loader: IconLoader, actions: HomeActions) {
    if (!prefs.dockEnabled && !prefs.appsButton) return
    Box(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 10.dp), contentAlignment = Alignment.Center) {
        Row(
            Modifier
                .widthIn(max = 560.dp)
                .fillMaxWidth()
                .glass(ExperienceShape.bar, Color.White, alpha = 0.20f, elevation = 6.dp, borderAlpha = 0.42f, sheen = 0.2f)
                .padding(horizontal = 10.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.SpaceEvenly,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (prefs.dockEnabled) {
                val slots = HomeLayout.DOCK_CAPACITY
                apps.take(slots).forEach { app ->
                    AppTile(
                        app = app, loader = loader, showLabel = false, onWallpaper = true,
                        onLaunch = { b, o -> actions.onLaunch(app, b, o) },
                        onLongPress = { actions.onAppLongPress(app) },
                        modifier = Modifier.weight(1f),
                        iconSize = 58.dp,
                    )
                }
                // keep the dock evenly spaced while it is being filled
                repeat((slots - apps.size).coerceAtLeast(0)) { Box(Modifier.weight(1f)) }
            }
            if (prefs.appsButton) {
                Box(Modifier.weight(1f), contentAlignment = Alignment.Center) {
                    Box(
                        Modifier
                            .size(58.dp)
                            .glass(CircleShape, Color.White, alpha = 0.26f, elevation = 0.dp, borderAlpha = 0.5f)
                            .clickable(role = Role.Button, onClickLabel = "All apps", onClick = actions.onOpenDrawer),
                        contentAlignment = Alignment.Center,
                    ) { Icon(Icons.Filled.Apps, contentDescription = null, tint = Color.White) }
                }
            }
        }
    }
}
