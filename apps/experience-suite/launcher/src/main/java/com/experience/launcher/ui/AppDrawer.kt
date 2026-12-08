package com.experience.launcher.ui

import android.os.Bundle
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.outlined.SearchOff
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import com.experience.design.components.EmptyState
import com.experience.design.theme.ExperienceShape
import com.experience.design.theme.glass
import com.experience.launcher.data.IconLoader
import com.experience.launcher.data.LauncherApp
import com.experience.launcher.data.Profile
import com.experience.launcher.model.AppSearch
import com.experience.launcher.model.GridSpec

private enum class ProfileFilter(val label: String) { ALL("All"), PERSONAL("Personal"), WORK("Work") }

/**
 * One UI Home-style app drawer: the wallpaper shows through a dimmed glass veil (blurred
 * by the compositor on Android 12+ when [wallpaperBlurred]), a glass
 * search pill sits at the top, and apps are laid out alphabetically across horizontal
 * pages with page dots. Typing switches to a single filtered grid. Dragging down,
 * Back, HOME or the handle closes it.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun AppDrawer(
    apps: List<LauncherApp>,
    profiles: List<Profile>,
    loader: IconLoader,
    showLabels: Boolean,
    onLaunch: (LauncherApp, android.graphics.Rect?, Bundle?) -> Unit,
    onLongPress: (LauncherApp) -> Unit,
    onClose: () -> Unit,
    onQuietMode: (Profile, Boolean) -> Unit,
    wallpaperBlurred: Boolean = false,
) {
    var query by rememberSaveable { mutableStateOf("") }
    var filter by rememberSaveable { mutableStateOf(ProfileFilter.ALL) }
    val workProfile = profiles.firstOrNull { it.isWork }
    val focus = LocalFocusManager.current
    val closeDistance = with(LocalDensity.current) { 96.dp.toPx() }

    val visible = remember(apps, query, filter) {
        val byProfile = when (filter) {
            ProfileFilter.ALL -> apps
            ProfileFilter.PERSONAL -> apps.filter { !it.isWork }
            ProfileFilter.WORK -> apps.filter { it.isWork }
        }
        if (query.isBlank()) byProfile.sortedBy { it.label.lowercase() }
        else AppSearch.search(byProfile, query, label = { it.label }, packageName = { it.component.packageName })
    }
    val searching = query.isNotBlank()

    Box(
        Modifier
            .fillMaxSize()
            // Android 12+ with cross-window blur the wallpaper behind is blurred by the
            // compositor (see LauncherRoot), so a lighter veil keeps its colour; otherwise
            // the 1.x dimmed veil carries the glass on its own.
            .background(
                if (wallpaperBlurred) Brush.verticalGradient(listOf(Color.Black.copy(alpha = 0.20f), Color.Black.copy(alpha = 0.46f)))
                else Brush.verticalGradient(listOf(Color.Black.copy(alpha = 0.42f), Color.Black.copy(alpha = 0.70f))),
            )
            .then(
                if (!searching) Modifier.pointerInput(onClose) {
                    var total = 0f
                    detectVerticalDragGestures(
                        onDragStart = { total = 0f },
                        onDragEnd = { if (total > closeDistance) onClose() },
                        onVerticalDrag = { change, amount -> total += amount; change.consume() },
                    )
                } else Modifier,
            ),
    ) {
        Column(
            Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing.union(WindowInsets.ime)),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            // Drag handle doubling as an accessible "close" control.
            Box(
                Modifier.size(width = 72.dp, height = 22.dp)
                    .clickable(role = Role.Button, onClickLabel = "Close app drawer", onClick = onClose),
                contentAlignment = Alignment.Center,
            ) {
                Box(Modifier.size(width = 36.dp, height = 4.dp).background(Color.White.copy(alpha = 0.6f), RoundedCornerShape(2.dp)))
            }
            SearchPill(
                query = query,
                onQuery = { query = it },
                onGo = { visible.firstOrNull()?.let { onLaunch(it, null, null) }; focus.clearFocus() },
            )
            if (workProfile != null) {
                Row(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    ProfileFilter.entries.forEach { f ->
                        GlassChip(f.label, selected = filter == f) { filter = f }
                    }
                }
                if (filter == ProfileFilter.WORK) WorkProfileSwitch(workProfile, onQuietMode)
            }
            Spacer(Modifier.height(8.dp))
            if (visible.isEmpty()) {
                EmptyState(Icons.Outlined.SearchOff, title = if (query.isEmpty()) "No apps" else "No apps match “$query”")
            } else if (searching) {
                SearchResultsGrid(visible, loader, showLabels, onLaunch, onLongPress)
            } else {
                PagedAppGrid(visible, loader, showLabels, onLaunch, onLongPress)
            }
        }
    }
}

@Composable
private fun SearchPill(query: String, onQuery: (String) -> Unit, onGo: () -> Unit) {
    Row(
        Modifier
            .widthIn(max = 560.dp)
            .fillMaxWidth()
            .padding(horizontal = 18.dp)
            .glass(ExperienceShape.pill, Color.White, alpha = 0.22f, elevation = 4.dp, borderAlpha = 0.45f, sheen = 0.18f)
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(Icons.Filled.Search, contentDescription = null, tint = Color.White)
        Spacer(Modifier.width(10.dp))
        Box(Modifier.weight(1f)) {
            if (query.isEmpty()) Text("Search apps", style = wallpaperTextStyle(MaterialTheme.typography.bodyLarge).copy(color = Color.White.copy(alpha = 0.75f)))
            BasicTextField(
                value = query, onValueChange = onQuery, singleLine = true,
                textStyle = wallpaperTextStyle(MaterialTheme.typography.bodyLarge),
                cursorBrush = SolidColor(Color.White),
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Go),
                keyboardActions = KeyboardActions(onGo = { onGo() }),
                modifier = Modifier.fillMaxWidth(),
            )
        }
        if (query.isNotEmpty()) {
            Icon(Icons.Filled.Close, contentDescription = "Clear search", tint = Color.White,
                modifier = Modifier.size(22.dp).clickable(role = Role.Button) { onQuery("") })
        }
    }
}

@Composable
private fun GlassChip(label: String, selected: Boolean, onClick: () -> Unit) {
    Text(
        label,
        style = wallpaperTextStyle(MaterialTheme.typography.labelLarge),
        modifier = Modifier
            .glass(ExperienceShape.pill, Color.White, alpha = if (selected) 0.42f else 0.16f, elevation = 0.dp, borderAlpha = 0.4f)
            .clickable(role = Role.Tab, onClick = onClick)
            .padding(horizontal = 16.dp, vertical = 8.dp),
    )
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun PagedAppGrid(
    items: List<LauncherApp>,
    loader: IconLoader,
    showLabels: Boolean,
    onLaunch: (LauncherApp, android.graphics.Rect?, Bundle?) -> Unit,
    onLongPress: (LauncherApp) -> Unit,
) {
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val columns = GridSpec.drawerColumns(maxWidth.value.toInt())
        val rows = GridSpec.homeRows(maxHeight.value.toInt() - 36)
        val pages = GridSpec.pages(items, rows * columns)
        val pager = rememberPagerState { pages.size }
        Column(Modifier.fillMaxSize()) {
            HorizontalPager(state = pager, modifier = Modifier.weight(1f).fillMaxWidth(), key = { it }) { page ->
                Column(Modifier.fillMaxSize().padding(horizontal = 10.dp)) {
                    val pageItems = pages.getOrElse(page) { emptyList() }
                    for (r in 0 until rows) {
                        Row(Modifier.weight(1f).fillMaxWidth()) {
                            for (c in 0 until columns) {
                                val app = pageItems.getOrNull(r * columns + c)
                                Box(Modifier.weight(1f).fillMaxHeight(), contentAlignment = Alignment.Center) {
                                    if (app != null) {
                                        AppTile(
                                            app = app, loader = loader, showLabel = showLabels, onWallpaper = true,
                                            onLaunch = { b, o -> onLaunch(app, b, o) },
                                            onLongPress = { onLongPress(app) },
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }
            if (pages.size > 1) {
                Box(Modifier.fillMaxWidth().padding(bottom = 10.dp), contentAlignment = Alignment.Center) {
                    PageDots(pager.currentPage, pages.size)
                }
            }
        }
    }
}

@Composable
private fun SearchResultsGrid(
    items: List<LauncherApp>,
    loader: IconLoader,
    showLabels: Boolean,
    onLaunch: (LauncherApp, android.graphics.Rect?, Bundle?) -> Unit,
    onLongPress: (LauncherApp) -> Unit,
) {
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val columns = GridSpec.drawerColumns(maxWidth.value.toInt())
        LazyVerticalGrid(
            columns = GridCells.Fixed(columns),
            modifier = Modifier.fillMaxSize(),
            contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 10.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            items(items, key = { it.key.encode() }) { app ->
                AppTile(
                    app = app, loader = loader, showLabel = showLabels, onWallpaper = true,
                    onLaunch = { b, o -> onLaunch(app, b, o) },
                    onLongPress = { onLongPress(app) },
                )
            }
        }
    }
}

@Composable
private fun WorkProfileSwitch(profile: Profile, onQuietMode: (Profile, Boolean) -> Unit) {
    Row(
        Modifier
            .widthIn(max = 560.dp)
            .fillMaxWidth()
            .padding(horizontal = 18.dp, vertical = 8.dp)
            .glass(ExperienceShape.card, Color.White, alpha = 0.18f, elevation = 0.dp, borderAlpha = 0.4f)
            .clickable(role = Role.Switch) { onQuietMode(profile, !profile.isQuiet) }
            .padding(horizontal = 16.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text("Work apps", style = wallpaperTextStyle(MaterialTheme.typography.titleMedium))
            Text(
                if (profile.isQuiet) "Paused: no notifications or background activity" else "On",
                style = wallpaperTextStyle(MaterialTheme.typography.bodySmall),
            )
        }
        Spacer(Modifier.width(8.dp))
        Switch(checked = !profile.isQuiet, onCheckedChange = { on -> onQuietMode(profile, !on) })
    }
}
