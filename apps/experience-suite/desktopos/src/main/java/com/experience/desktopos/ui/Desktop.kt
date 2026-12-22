package com.experience.desktopos.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyHorizontalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.DeleteOutline
import androidx.compose.material.icons.rounded.DisplaySettings
import androidx.compose.material.icons.rounded.Folder
import androidx.compose.material.icons.rounded.Info
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.rounded.Palette
import androidx.compose.material.icons.rounded.PushPin
import androidx.compose.material.icons.rounded.Settings
import androidx.compose.material.icons.rounded.SortByAlpha
import androidx.compose.material.icons.rounded.Wallpaper
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shadow
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.experience.desktopos.model.AppInfo
import com.experience.desktopos.model.TaskbarPosition
import com.experience.desktopos.model.WindowGeometry

/** The items of the desktop's own context menu (right-click / long-press on the wallpaper). */
fun desktopMenu(actions: DesktopActions): List<MenuItem> = listOf(
    MenuItem("Open Files", Icons.Rounded.Folder) { actions.openFiles() },
    MenuItem("Change wallpaper", Icons.Rounded.Wallpaper) { actions.changeWallpaper() },
    MenuItem("Restore Experience wallpaper", Icons.Rounded.AutoAwesome) { actions.restoreWallpaper() },
    MenuItem("Sort icons by name", Icons.Rounded.SortByAlpha) { actions.sortDesktop() },
    MenuItem("Display settings", Icons.Rounded.DisplaySettings) { actions.displaySettings() },
    MenuItem("Personalize", Icons.Rounded.Palette) { actions.personalize() },
    MenuItem("Settings", Icons.Rounded.Settings) { actions.systemSettings() },
)

/**
 * The desktop: icons on the wallpaper (the system wallpaper shows through the window), the desktop
 * menu, and the taskbar. [desktopMenuAt] opens the desktop menu inline (screenshots).
 */
@Composable
fun DesktopScreen(
    state: DesktopUiState,
    icons: IconSource,
    actions: DesktopActions,
    modifier: Modifier = Modifier,
    desktopMenuAt: Offset? = null,
    inlineMenus: Boolean = false,
) {
    val left = state.settings.taskbarPosition == TaskbarPosition.LEFT
    val bar = WindowGeometry.TASKBAR_DP.dp
    var menuAt by remember { mutableStateOf(desktopMenuAt) }
    val anchor = rememberWindowAnchor()
    Box(modifier.fillMaxSize().windowInsetsPadding(WindowInsets.systemBars)) {
        // Desktop surface (everything but the taskbar).
        Box(
            Modifier
                .fillMaxSize()
                .padding(start = if (left) bar else 0.dp, bottom = if (left) 0.dp else bar)
                .windowAnchor(anchor)
                .onSecondaryClick(underItems = true) { menuAt = it }
                .pointerInput(Unit) { detectTapGestures(onLongPress = { menuAt = it }) },
        ) {
            if (state.settings.showDesktopIcons) DesktopIcons(state.desktopIcons, icons, actions, state)
            state.notice?.let { Notice(it, actions.dismissNotice, Modifier.align(Alignment.TopEnd)) }
            menuAt?.let { at ->
                if (inlineMenus) {
                    Box(Modifier.padding(start = with(androidx.compose.ui.platform.LocalDensity.current) { at.x.toDp() }, top = with(androidx.compose.ui.platform.LocalDensity.current) { at.y.toDp() })) {
                        MenuCard(desktopMenu(actions), onDismiss = { menuAt = null })
                    }
                } else {
                    DesktopContextMenu(anchor.toWindow(at), desktopMenu(actions), onDismiss = { menuAt = null })
                }
            }
        }
        TaskbarSlot(state, icons, actions)
    }
}

private val IconLabel = TextStyle(
    color = Color.White,
    shadow = Shadow(Color.Black.copy(alpha = 0.75f), Offset(0f, 1.5f), 4f),
)

@Composable
private fun DesktopIcons(apps: List<AppInfo>, icons: IconSource, actions: DesktopActions, state: DesktopUiState) {
    LazyHorizontalGrid(
        rows = GridCells.Adaptive(104.dp),
        contentPadding = PaddingValues(12.dp),
        horizontalArrangement = Arrangement.spacedBy(4.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
        modifier = Modifier.fillMaxSize(),
    ) {
        items(apps, key = { it.id.encode() }) { app ->
            var menuAt by remember { mutableStateOf<Offset?>(null) }
            val anchor = rememberWindowAnchor()
            Box {
                Column(
                    Modifier
                        .width(92.dp)
                        .windowAnchor(anchor)
                        .desktopItem(
                            RoundedCornerShape(12.dp),
                            onSecondary = { menuAt = anchor.toWindow(it) },
                            onLongPress = { menuAt = anchor.toWindow(Offset(46f, 46f)) },
                        ) { actions.openApp(app.id) }
                        .padding(vertical = 8.dp, horizontal = 4.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    AppIcon(icons, app.id, app.id.packageName, app.label, 48.dp)
                    Spacer(Modifier.height(6.dp))
                    Text(
                        app.label, style = MaterialTheme.typography.labelMedium.merge(IconLabel), textAlign = TextAlign.Center,
                        maxLines = 2, overflow = TextOverflow.Ellipsis,
                    )
                }
                menuAt?.let { at ->
                    val pinned = app.id in state.taskbarPins
                    DesktopContextMenu(
                        at,
                        listOf(
                            MenuItem("Open", Icons.AutoMirrored.Rounded.OpenInNew) { actions.openApp(app.id) },
                            MenuItem(if (pinned) "Unpin from taskbar" else "Pin to taskbar", Icons.Rounded.PushPin) { actions.pinToTaskbar(app.id, !pinned) },
                            MenuItem("Remove from desktop", Icons.Rounded.DeleteOutline) { actions.removeFromDesktop(app.id) },
                            MenuItem("App info", Icons.Rounded.Info) { actions.appInfo(app.id.packageName) },
                        ),
                        onDismiss = { menuAt = null },
                        title = app.label,
                    )
                }
            }
        }
    }
}

@Composable
private fun Notice(text: String, onDismiss: () -> Unit, modifier: Modifier = Modifier) {
    Row(
        modifier
            .padding(16.dp)
            .widthIn(max = 460.dp)
            .desktopGlass(RoundedCornerShape(18.dp), panelTint(), alpha = 0.90f)
            .padding(start = 16.dp, top = 8.dp, bottom = 8.dp, end = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurface, modifier = Modifier.weight(1f, fill = false))
        IconButton(onClick = onDismiss) { Icon(Icons.Rounded.Close, contentDescription = "Dismiss", modifier = Modifier.size(18.dp)) }
    }
}
