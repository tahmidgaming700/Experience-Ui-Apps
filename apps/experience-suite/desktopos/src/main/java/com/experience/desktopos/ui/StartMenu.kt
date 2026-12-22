package com.experience.desktopos.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.automirrored.rounded.ArrowForward
import androidx.compose.material.icons.automirrored.rounded.ViewList
import androidx.compose.material.icons.rounded.AccountCircle
import androidx.compose.material.icons.rounded.Apps
import androidx.compose.material.icons.rounded.Bedtime
import androidx.compose.material.icons.rounded.DeleteOutline
import androidx.compose.material.icons.rounded.DesktopWindows
import androidx.compose.material.icons.rounded.GridView
import androidx.compose.material.icons.rounded.Info
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.rounded.PowerSettingsNew
import androidx.compose.material.icons.rounded.PushPin
import androidx.compose.material.icons.rounded.RestartAlt
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.Settings
import androidx.compose.material.icons.rounded.Star
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.experience.desktopos.model.AppIndex
import com.experience.desktopos.model.AppInfo
import com.experience.desktopos.model.AppSearch

/** What the Start menu body shows. */
enum class StartView { HOME, ALL_GRID, ALL_LIST }

/** The power menu entries for [power]. */
fun powerMenu(power: PowerOptions, actions: StartActions): List<MenuItem> = listOf(
    MenuItem("Lock", Icons.Rounded.Lock, enabled = power.lock) { actions.lock() },
    MenuItem("Sleep", Icons.Rounded.Bedtime, enabled = power.sleep) { actions.sleep() },
    MenuItem("Restart", Icons.Rounded.RestartAlt, enabled = power.restart) { actions.restart() },
    MenuItem("Shut down", Icons.Rounded.PowerSettingsNew, enabled = power.shutDown) { actions.shutDown() },
)

/**
 * The Start menu panel: search, pinned and recent apps, all apps as a grid or an alphabetical list,
 * the user and power area. Keyboard: typing searches, Enter opens the best match, Esc closes,
 * Tab / arrow keys move between items.
 */
@Composable
fun StartMenu(
    state: StartUiState,
    icons: IconSource,
    actions: StartActions,
    modifier: Modifier = Modifier,
    initialQuery: String = "",
    initialView: StartView = StartView.HOME,
    showPowerMenu: Boolean = false,
    focusSearch: Boolean = true,
) {
    var query by rememberSaveable { mutableStateOf(initialQuery) }
    var view by rememberSaveable { mutableStateOf(initialView) }
    var powerOpen by remember { mutableStateOf(showPowerMenu) }
    val search = remember { FocusRequester() }
    val results = remember(query, state.apps) { if (query.isBlank()) emptyList() else AppSearch.search(state.apps, query) }
    val cs = MaterialTheme.colorScheme
    Column(
        modifier
            .desktopGlass(RoundedCornerShape(24.dp), panelTint(), alpha = 0.90f)
            .onEscape(actions.close)
            .padding(top = 20.dp),
    ) {
        // Search
        Row(
            Modifier
                .padding(horizontal = 24.dp)
                .fillMaxWidth()
                .height(44.dp)
                .background(Color.White.copy(alpha = 0.10f), RoundedCornerShape(22.dp))
                .padding(horizontal = 16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(Icons.Rounded.Search, null, Modifier.size(20.dp), tint = cs.onSurfaceVariant)
            Spacer(Modifier.width(12.dp))
            Box(Modifier.weight(1f)) {
                if (query.isEmpty()) Text("Type to search apps", style = MaterialTheme.typography.bodyLarge, color = cs.onSurfaceVariant)
                BasicTextField(
                    value = query,
                    onValueChange = { query = it },
                    singleLine = true,
                    textStyle = MaterialTheme.typography.bodyLarge.copy(color = cs.onSurface),
                    cursorBrush = SolidColor(cs.primary),
                    // The field has the focus so a hardware keyboard types into it at once; the
                    // on-screen keyboard opens only when the field is tapped (it would cover Start).
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Go, showKeyboardOnFocus = false),
                    keyboardActions = KeyboardActions(onGo = { results.firstOrNull()?.let { actions.launch(it.id) } }),
                    modifier = Modifier
                        .fillMaxWidth()
                        .focusRequester(search)
                        .semantics { contentDescription = "Search apps" }
                        .onPreviewKeyEvent {
                            if (it.type == KeyEventType.KeyDown && (it.key == Key.Enter || it.key == Key.NumPadEnter)) {
                                results.firstOrNull()?.let { r -> actions.launch(r.id) }
                                true
                            } else false
                        },
                )
            }
        }
        Spacer(Modifier.height(16.dp))
        Box(Modifier.weight(1f).fillMaxWidth().padding(horizontal = 16.dp)) {
            when {
                query.isNotBlank() -> SearchResults(results, state, icons, actions)
                view == StartView.HOME -> StartHome(state, icons, actions) { view = StartView.ALL_LIST }
                else -> AllApps(state, icons, actions, grid = view == StartView.ALL_GRID, onView = { view = it })
            }
        }
        // User and power
        Row(
            Modifier
                .fillMaxWidth()
                .background(Color.Black.copy(alpha = 0.16f))
                .padding(horizontal = 24.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Row(Modifier.weight(1f), verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.AccountCircle, null, Modifier.size(32.dp), tint = cs.primary)
                Spacer(Modifier.width(10.dp))
                Text(state.userLabel, style = MaterialTheme.typography.titleSmall, color = cs.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            FooterButton(Icons.Rounded.Settings, "Experience Desktop settings", actions.settings)
            Spacer(Modifier.width(4.dp))
            Box {
                FooterButton(Icons.Rounded.PowerSettingsNew, "Power") { powerOpen = !powerOpen }
                if (powerOpen) {
                    ContextMenuPopup(Offset(0f, -8f), powerMenu(state.power, actions), onDismiss = { powerOpen = false }, title = "Power")
                }
            }
        }
    }
    LaunchedEffect(focusSearch) { if (focusSearch) runCatching { search.requestFocus() } }
}

@Composable
private fun FooterButton(icon: androidx.compose.ui.graphics.vector.ImageVector, description: String, onClick: () -> Unit) {
    Box(
        Modifier.size(40.dp).semantics { contentDescription = description }.desktopItem(RoundedCornerShape(12.dp), onClick = onClick),
        contentAlignment = Alignment.Center,
    ) { Icon(icon, null, Modifier.size(22.dp), tint = MaterialTheme.colorScheme.onSurface) }
}

@Composable
private fun SectionTitle(text: String, modifier: Modifier = Modifier, trailing: @Composable (() -> Unit)? = null) {
    Row(modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(text, style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurface, modifier = Modifier.weight(1f))
        trailing?.invoke()
    }
}

@Composable
private fun SmallButton(text: String, icon: androidx.compose.ui.graphics.vector.ImageVector, onClick: () -> Unit) {
    Row(
        Modifier
            .background(Color.White.copy(alpha = 0.10f), RoundedCornerShape(14.dp))
            .desktopItem(RoundedCornerShape(14.dp), onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(text, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurface)
        Spacer(Modifier.width(6.dp))
        Icon(icon, null, Modifier.size(16.dp), tint = MaterialTheme.colorScheme.onSurface)
    }
}

/** Context menu for an app in the Start menu. */
private fun appMenu(app: AppInfo, state: StartUiState, actions: StartActions): List<MenuItem> {
    val onStart = state.pinned.any { it.id == app.id }
    val onTaskbar = app.id in state.taskbarPins
    val onDesktop = app.id in state.desktopIcons
    return buildList {
        add(MenuItem("Open", Icons.AutoMirrored.Rounded.OpenInNew) { actions.launch(app.id) })
        add(MenuItem(if (onStart) "Unpin from Start" else "Pin to Start", Icons.Rounded.Star) { actions.pinToStart(app.id, !onStart) })
        add(MenuItem(if (onTaskbar) "Unpin from taskbar" else "Pin to taskbar", Icons.Rounded.PushPin) { actions.pinToTaskbar(app.id, !onTaskbar) })
        add(MenuItem(if (onDesktop) "Remove from desktop" else "Add to desktop", Icons.Rounded.DesktopWindows) { actions.addToDesktop(app.id, !onDesktop) })
        add(MenuItem("App info", Icons.Rounded.Info) { actions.appInfo(app.id.packageName) })
        if (!app.isSystem) add(MenuItem("Uninstall", Icons.Rounded.DeleteOutline, danger = true) { actions.uninstall(app.id.packageName) })
    }
}

@Composable
private fun AppTile(app: AppInfo, state: StartUiState, icons: IconSource, actions: StartActions) {
    var menuAt by remember { mutableStateOf<Offset?>(null) }
    Box {
        Column(
            Modifier
                .fillMaxWidth()
                .desktopItem(RoundedCornerShape(14.dp), onSecondary = { menuAt = it }, onLongPress = { menuAt = Offset(40f, 40f) }) { actions.launch(app.id) }
                .padding(vertical = 10.dp, horizontal = 4.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            AppIcon(icons, app.id, app.id.packageName, app.label, 40.dp)
            Spacer(Modifier.height(6.dp))
            Text(
                app.label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurface,
                textAlign = TextAlign.Center, maxLines = 2, overflow = TextOverflow.Ellipsis,
            )
        }
        menuAt?.let { ContextMenuPopup(it, appMenu(app, state, actions), onDismiss = { menuAt = null }, title = app.label) }
    }
}

@Composable
private fun AppRow(app: AppInfo, state: StartUiState, icons: IconSource, actions: StartActions, highlighted: Boolean = false) {
    var menuAt by remember { mutableStateOf<Offset?>(null) }
    Box {
        Row(
            Modifier
                .fillMaxWidth()
                .desktopItem(RoundedCornerShape(12.dp), selected = highlighted, onSecondary = { menuAt = it }, onLongPress = { menuAt = Offset(40f, 20f) }) { actions.launch(app.id) }
                .padding(horizontal = 10.dp, vertical = 7.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            AppIcon(icons, app.id, app.id.packageName, app.label, 32.dp)
            Spacer(Modifier.width(14.dp))
            Text(app.label, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (app.isWork) {
                Spacer(Modifier.width(8.dp))
                Text("Work", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.primary)
            }
        }
        menuAt?.let { ContextMenuPopup(it, appMenu(app, state, actions), onDismiss = { menuAt = null }, title = app.label) }
    }
}

@Composable
private fun StartHome(state: StartUiState, icons: IconSource, actions: StartActions, onAllApps: () -> Unit) {
    LazyVerticalGrid(
        columns = GridCells.Adaptive(96.dp),
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(bottom = 12.dp),
        verticalArrangement = Arrangement.spacedBy(2.dp),
        horizontalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        item(span = { GridItemSpan(maxLineSpan) }) {
            SectionTitle("Pinned") { SmallButton("All apps", Icons.AutoMirrored.Rounded.ArrowForward, onAllApps) }
        }
        if (state.pinned.isEmpty()) {
            item(span = { GridItemSpan(maxLineSpan) }) {
                Text(
                    "Right-click an app in All apps and choose Pin to Start.",
                    style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(8.dp),
                )
            }
        }
        items(state.pinned, key = { "p" + it.id.encode() }) { AppTile(it, state, icons, actions) }
        if (state.recent.isNotEmpty()) {
            item(span = { GridItemSpan(maxLineSpan) }) { SectionTitle("Recent", Modifier.padding(top = 12.dp)) }
            items(state.recent, key = { "r" + it.id.encode() }, span = { GridItemSpan((maxLineSpan / 2).coerceAtLeast(1)) }) {
                AppRow(it, state, icons, actions)
            }
        }
    }
}

@Composable
private fun AllApps(state: StartUiState, icons: IconSource, actions: StartActions, grid: Boolean, onView: (StartView) -> Unit) {
    Column(Modifier.fillMaxSize()) {
        SectionTitle("All apps") {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                SmallButton(if (grid) "List" else "Grid", if (grid) Icons.AutoMirrored.Rounded.ViewList else Icons.Rounded.GridView) {
                    onView(if (grid) StartView.ALL_LIST else StartView.ALL_GRID)
                }
                SmallButton("Back", Icons.AutoMirrored.Rounded.ArrowBack) { onView(StartView.HOME) }
            }
        }
        if (state.apps.isEmpty()) {
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Rounded.Apps, null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
                    Spacer(Modifier.width(8.dp))
                    Text("Loading apps...", color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            return@Column
        }
        if (grid) {
            LazyVerticalGrid(
                columns = GridCells.Adaptive(96.dp), modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(bottom = 12.dp),
            ) {
                items(AppIndex.sorted(state.apps), key = { it.id.encode() }) { AppTile(it, state, icons, actions) }
            }
        } else {
            val sections = remember(state.apps) { AppIndex.sections(state.apps) }
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 12.dp)) {
                for (section in sections) {
                    item(key = "h" + section.letter) {
                        Text(
                            section.letter, style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.primary,
                            modifier = Modifier.padding(start = 14.dp, top = 10.dp, bottom = 4.dp),
                        )
                    }
                    items(section.apps, key = { it.id.encode() }) { AppRow(it, state, icons, actions) }
                }
            }
        }
    }
}

@Composable
private fun SearchResults(results: List<AppInfo>, state: StartUiState, icons: IconSource, actions: StartActions) {
    if (results.isEmpty()) {
        Text("No apps found", color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(12.dp))
        return
    }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 12.dp)) {
        item { SectionTitle("Best match") }
        item(key = "best") { AppRow(results.first(), state, icons, actions, highlighted = true) }
        if (results.size > 1) {
            item { SectionTitle("Apps", Modifier.padding(top = 8.dp)) }
            items(results.drop(1), key = { it.id.encode() }) { AppRow(it, state, icons, actions) }
        }
    }
}
