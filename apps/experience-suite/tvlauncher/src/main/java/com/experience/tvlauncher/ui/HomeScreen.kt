@file:OptIn(ExperimentalComposeUiApi::class)

package com.experience.tvlauncher.ui

import android.text.format.DateFormat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.Image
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
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.outlined.Input
import androidx.compose.material.icons.outlined.Notifications
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material.icons.outlined.SettingsEthernet
import androidx.compose.material.icons.outlined.SignalWifiOff
import androidx.compose.material.icons.outlined.Tune
import androidx.compose.material.icons.outlined.Wifi
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.ExperimentalComposeUiApi
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.focusRestorer
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.experience.design.tv.Tv
import com.experience.design.tv.onMenuKey
import com.experience.tvlauncher.HomeState
import com.experience.tvlauncher.NetStatus
import com.experience.tvlauncher.TvInputItem
import com.experience.tvlauncher.TvNotification
import com.experience.tvlauncher.data.AppVisual
import com.experience.tvlauncher.model.HomeRow
import com.experience.tvlauncher.model.RowContent
import com.experience.tvlauncher.model.TvApp
import kotlinx.coroutines.delay
import java.util.Date
import java.util.Locale

/** What the home screen can ask its host (the activity) to do. */
interface HomeActions {
    fun launch(app: TvApp)
    fun search()
    fun openSettings()
    fun openNetworkSettings()
    fun openInput(input: TvInputItem)
    fun openNotification(n: TvNotification)
    fun dismissNotification(n: TvNotification)
    fun enableNotifications()
    fun appInfo(app: TvApp)
    fun uninstall(app: TvApp)
    fun toggleFavourite(key: String)
    fun hide(key: String)
    fun unhide(key: String)
    fun move(row: HomeRow, shown: List<String>, key: String, delta: Int)
    /** Puts [row] back in the order [keys] (BACK cancels a move). */
    fun setRowOrder(row: HomeRow, keys: List<String>) {}
    fun setRowHidden(row: HomeRow, hidden: Boolean)
    fun resetOrder()
}

enum class Sheet { NONE, NOTIFICATIONS, INPUTS, CUSTOMIZE }

// Native Android TV banner size (160x90dp): about five cards per row on the 960dp canvas.
private val BannerWidth = 160.dp
private val CardHeight = 90.dp
private val IconCardWidth = 112.dp

/**
 * Experience TV Home. Stateless apart from UI state (open panel, menu, move mode):
 * [homeSignal] increments when HOME is pressed while the home is already showing, which
 * scrolls back to the top and focuses the first card.
 */
@Composable
fun HomeScreen(
    state: HomeState,
    net: NetStatus,
    inputs: List<TvInputItem>,
    notifications: List<TvNotification>,
    notificationAccess: Boolean,
    homeSignal: Int,
    actions: HomeActions,
    modifier: Modifier = Modifier,
    nowOverride: Long? = null,
) {
    var sheet by remember { mutableStateOf(Sheet.NONE) }
    var menu by remember { mutableStateOf<Pair<HomeRow, TvApp>?>(null) }
    var moving by remember { mutableStateOf<Pair<HomeRow, String>?>(null) }
    // Order of the row when move mode started: BACK restores it, OK keeps the new order.
    var orderBeforeMove by remember { mutableStateOf<List<String>>(emptyList()) }
    val columnState = rememberLazyListState()
    val rowStates = remember { mutableMapOf<HomeRow, LazyListState>() }
    val firstCard = remember { FocusRequester() }
    val searchFocus = remember { FocusRequester() }
    val customizeFocus = remember { FocusRequester() }

    var hasFocus by remember { mutableStateOf(false) }
    // First focus, and HOME pressed again: back to the top, first card focused. Retried
    // briefly: right after start the first row may not be laid out yet.
    LaunchedEffect(homeSignal, state.loaded) {
        moving = null
        columnState.scrollToItem(0)
        state.rows.firstOrNull()?.let { rowStates[it.row]?.scrollToItem(0) }
        repeat(10) { attempt ->
            delay(if (attempt == 0) 50 else 150)
            // Nothing to show (every app or row hidden): focus Customize, which can undo that.
            val target = if (state.rows.isNotEmpty()) firstCard else customizeFocus
            runCatching { target.requestFocus() }
            if (hasFocus) return@LaunchedEffect
        }
    }

    Box(
        modifier
            .fillMaxSize()
            .onFocusChanged { hasFocus = it.hasFocus }
            .semantics { testTagsAsResourceId = true },
    ) {
        TvBackdrop()
        Column(Modifier.fillMaxSize()) {
            TopBar(
                net = net, hasInputs = inputs.isNotEmpty(), notificationCount = notifications.size,
                nowOverride = nowOverride, searchFocus = searchFocus, customizeFocus = customizeFocus, actions = actions,
                onSheet = { sheet = it },
            )
            LazyColumn(
                state = columnState,
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(top = 4.dp, bottom = Tv.SafeVertical + 24.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                state.rows.forEachIndexed { rowIndex, content ->
                    item(key = content.row.id) {
                        AppRow(
                            content = content,
                            visuals = state.visuals,
                            rowState = rowStates.getOrPut(content.row) { LazyListState() },
                            favourites = state.customization.favourites,
                            moving = moving,
                            firstCard = if (rowIndex == 0) firstCard else null,
                            onLaunch = actions::launch,
                            onMenu = { app -> menu = content.row to app },
                            onMove = { key, delta -> actions.move(content.row, content.apps.map { it.key }, key, delta) },
                            onDrop = { moving = null },
                            onCancelMove = {
                                moving = null
                                if (orderBeforeMove.isNotEmpty()) actions.setRowOrder(content.row, orderBeforeMove)
                            },
                        )
                    }
                }
                if (state.rows.isNotEmpty()) {
                    // End of the rows (also lets the runtime test tell the last row apart
                    // from rows that are not laid out yet).
                    item(key = "end") {
                        Text(
                            "Hold OK or press MENU on an app to move, hide or favourite it",
                            color = TvHomeColors.OnGlassMuted, style = MaterialTheme.typography.bodyMedium,
                            modifier = Modifier.padding(horizontal = Tv.SafeHorizontal, vertical = 8.dp).testTag("tv_rows_end"),
                        )
                    }
                }
                if (state.rows.isEmpty() && state.loaded) {
                    item {
                        Text(
                            "All apps are hidden. Customize home (focused, top right) shows them again.",
                            color = TvHomeColors.OnGlassMuted, style = MaterialTheme.typography.titleMedium,
                            modifier = Modifier.padding(horizontal = Tv.SafeHorizontal, vertical = 24.dp),
                        )
                    }
                }
            }
        }
    }

    menu?.let { (row, app) ->
        AppMenu(
            app = app,
            favourite = app.key in state.customization.favourites,
            canMove = state.rows.firstOrNull { it.row == row }?.apps?.size?.let { it > 1 } == true,
            onDismiss = { menu = null },
            onOpen = { menu = null; actions.launch(app) },
            onMove = {
                menu = null
                orderBeforeMove = state.rows.firstOrNull { it.row == row }?.apps?.map { it.key }.orEmpty()
                moving = row to app.key
            },
            onFavourite = { menu = null; actions.toggleFavourite(app.key) },
            onHide = { menu = null; actions.hide(app.key) },
            onInfo = { menu = null; actions.appInfo(app) },
            onUninstall = { menu = null; actions.uninstall(app) },
        )
    }
    when (sheet) {
        Sheet.NONE -> Unit
        Sheet.NOTIFICATIONS -> NotificationsSheet(notifications, notificationAccess, actions) { sheet = Sheet.NONE }
        Sheet.INPUTS -> InputsSheet(inputs, actions) { sheet = Sheet.NONE }
        Sheet.CUSTOMIZE -> CustomizeSheet(state, actions) { sheet = Sheet.NONE }
    }
}

@Composable
private fun TopBar(
    net: NetStatus,
    hasInputs: Boolean,
    notificationCount: Int,
    nowOverride: Long?,
    searchFocus: FocusRequester,
    customizeFocus: FocusRequester,
    actions: HomeActions,
    onSheet: (Sheet) -> Unit,
) {
    val now = rememberNow(nowOverride)
    val context = LocalContext.current
    val date = remember(now / 60_000) {
        val best = DateFormat.getBestDateTimePattern(Locale.getDefault(), "EEEEdMMMM")
        // Some ICU builds (seen in Robolectric) hand the skeleton back unchanged, with no
        // separators ("Saturday6December"): use an explicit pattern then.
        val pattern = if (best.any { !it.isLetter() }) best else "EEEE, d MMMM"
        DateFormat.format(pattern, Date(now)).toString()
    }
    val time = remember(now / 60_000) { DateFormat.getTimeFormat(context).format(Date(now)) }
    Row(
        Modifier
            .fillMaxWidth()
            .padding(start = Tv.SafeHorizontal, end = Tv.SafeHorizontal, top = Tv.SafeVertical, bottom = 8.dp)
            .testTag("tv_topbar"),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text("Experience", style = MaterialTheme.typography.headlineSmall, color = TvHomeColors.OnGlass, fontWeight = FontWeight.SemiBold, maxLines = 1)
            Text(date, style = MaterialTheme.typography.bodyMedium, color = TvHomeColors.OnGlassMuted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        Spacer(Modifier.width(16.dp))
        GlassSurface(
            onClick = actions::search,
            shape = RoundedCornerShape(percent = 50),
            focusedScale = 1.06f,
            modifier = Modifier.width(260.dp).height(44.dp).focusRequester(searchFocus).testTag("tv_topbar_search"),
        ) {
            val c = androidx.tv.material3.LocalContentColor.current
            Row(Modifier.fillMaxSize().padding(horizontal = 18.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Filled.Search, null, tint = c, modifier = Modifier.size(22.dp))
                Spacer(Modifier.width(10.dp))
                Text("Search", color = c.copy(alpha = 0.8f), style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
        Spacer(Modifier.width(20.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
            TopBarButton(Icons.Outlined.Notifications, "Notifications", { onSheet(Sheet.NOTIFICATIONS) }, Modifier.testTag("tv_topbar_notifications"), badge = notificationCount)
            if (hasInputs) TopBarButton(Icons.Outlined.Input, "Inputs", { onSheet(Sheet.INPUTS) }, Modifier.testTag("tv_topbar_inputs"))
            val netIcon = when (net) {
                NetStatus.ETHERNET -> Icons.Outlined.SettingsEthernet
                NetStatus.NONE -> Icons.Outlined.SignalWifiOff
                else -> Icons.Outlined.Wifi
            }
            val netLabel = when (net) {
                NetStatus.WIFI -> "Wi-Fi connected"
                NetStatus.ETHERNET -> "Ethernet connected"
                NetStatus.OTHER -> "Connected"
                NetStatus.NONE -> "Not connected"
            }
            TopBarButton(netIcon, netLabel, actions::openNetworkSettings, Modifier.testTag("tv_topbar_network"))
            TopBarButton(Icons.Outlined.Tune, "Customize home", { onSheet(Sheet.CUSTOMIZE) }, Modifier.focusRequester(customizeFocus).testTag("tv_topbar_customize"))
            TopBarButton(Icons.Outlined.Settings, "Settings", actions::openSettings, Modifier.testTag("tv_topbar_settings"))
            Text(time, style = MaterialTheme.typography.headlineSmall, color = TvHomeColors.OnGlass, maxLines = 1, softWrap = false, modifier = Modifier.padding(start = 10.dp).testTag("tv_topbar_clock"))
        }
    }
}

/** Wall-clock time, updated at each minute boundary. */
@Composable
private fun rememberNow(override: Long?): Long {
    var now by remember { mutableLongStateOf(override ?: System.currentTimeMillis()) }
    if (override == null) {
        LaunchedEffect(Unit) {
            while (true) {
                now = System.currentTimeMillis()
                delay(60_000 - now % 60_000 + 50)
            }
        }
    }
    return now
}

@Composable
private fun AppRow(
    content: RowContent,
    visuals: Map<String, AppVisual>,
    rowState: LazyListState,
    favourites: List<String>,
    moving: Pair<HomeRow, String>?,
    firstCard: FocusRequester?,
    onLaunch: (TvApp) -> Unit,
    onMenu: (TvApp) -> Unit,
    onMove: (String, Int) -> Unit,
    onDrop: () -> Unit,
    onCancelMove: () -> Unit,
) {
    // Keep the card being moved on screen: focus does not change while moving, so the
    // LazyRow would not scroll by itself.
    val movingKey = moving?.takeIf { it.first == content.row }?.second
    val movingIndex = movingKey?.let { k -> content.apps.indexOfFirst { it.key == k } } ?: -1
    LaunchedEffect(movingKey, movingIndex) {
        if (movingIndex < 0) return@LaunchedEffect
        val info = rowState.layoutInfo
        val item = info.visibleItemsInfo.firstOrNull { it.index == movingIndex }
        if (item == null || item.offset < info.viewportStartOffset || item.offset + item.size > info.viewportEndOffset) {
            rowState.animateScrollToItem((movingIndex - 1).coerceAtLeast(0))
        }
    }
    Column(Modifier.fillMaxWidth()) {
        RowHeader(content.row.title, Modifier.padding(start = Tv.SafeHorizontal, top = 8.dp))
        LazyRow(
            state = rowState,
            modifier = Modifier.fillMaxWidth().focusRestorer().testTag("tv_row_${content.row.id}"),
            contentPadding = PaddingValues(horizontal = Tv.SafeHorizontal, vertical = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(18.dp),
        ) {
            items(content.apps, key = { it.key }) { app ->
                val first = firstCard != null && app.key == content.apps.first().key
                AppCard(
                    app = app,
                    visual = visuals[app.key],
                    banner = content.row != HomeRow.MORE,
                    favourite = content.row != HomeRow.FAVOURITES && app.key in favourites,
                    moving = moving?.first == content.row && moving.second == app.key,
                    modifier = if (first) Modifier.focusRequester(firstCard!!) else Modifier,
                    onClick = { onLaunch(app) },
                    onMenu = { onMenu(app) },
                    onMove = { onMove(app.key, it) },
                    onDrop = onDrop,
                    onCancelMove = onCancelMove,
                )
            }
        }
    }
}

@Composable
private fun AppCard(
    app: TvApp,
    visual: AppVisual?,
    banner: Boolean,
    favourite: Boolean,
    moving: Boolean,
    modifier: Modifier,
    onClick: () -> Unit,
    onMenu: () -> Unit,
    onMove: (Int) -> Unit,
    onDrop: () -> Unit,
    onCancelMove: () -> Unit,
) {
    var focused by remember { mutableStateOf(false) }
    val width: Dp = if (banner) BannerWidth else IconCardWidth
    val labelAlpha by animateFloatAsState(if (focused || moving) 1f else 0f, label = "label")
    Column(Modifier.width(width)) {
        GlassSurface(
            onClick = onClick,
            onLongClick = onMenu,
            shape = RoundedCornerShape(14.dp),
            // Cards keep their face on focus (banners carry their own colours): focus is
            // shown by the scale, the accent glow and the ring.
            focusedContainer = Color.White.copy(alpha = 0.22f),
            focusedContent = TvHomeColors.OnGlass,
            modifier = modifier
                .size(width, CardHeight)
                .onFocusChanged { focused = it.isFocused }
                .onMenuKey(onMenu)
                .onPreviewKeyEvent { e ->
                    if (!moving) return@onPreviewKeyEvent false
                    if (e.type == KeyEventType.KeyDown) {
                        when (e.key) {
                            Key.DirectionLeft -> onMove(-1)
                            Key.DirectionRight -> onMove(1)
                            Key.DirectionCenter, Key.Enter, Key.NumPadEnter -> onDrop()
                            Key.Back -> onCancelMove()
                        }
                    }
                    true // in move mode the card keeps focus
                }
                .testTag("tv_app_${app.packageName}"),
        ) {
            val bannerImage = visual?.banner
            if (banner && bannerImage != null) {
                Image(bannerImage, contentDescription = app.label, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
            } else {
                FallbackTile(visual?.icon, app.label, iconSize = if (banner) 36.dp else 44.dp, showLabel = banner && !focused)
            }
            if (moving) {
                Row(
                    Modifier.fillMaxSize().background(Color.Black.copy(alpha = 0.45f)),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Icon(Icons.AutoMirrored.Filled.KeyboardArrowLeft, "Move left", tint = Color.White, modifier = Modifier.size(36.dp))
                    Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, "Move right", tint = Color.White, modifier = Modifier.size(36.dp))
                }
            }
            if (favourite) {
                Box(Modifier.align(Alignment.TopEnd).padding(6.dp).size(8.dp).background(MaterialTheme.colorScheme.primary, RoundedCornerShape(50)))
            }
        }
        Text(
            if (moving) "◀ ▶ move · OK keep · BACK cancel" else app.label,
            color = TvHomeColors.OnGlass,
            style = MaterialTheme.typography.titleSmall,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth().padding(top = 10.dp).alpha(labelAlpha),
        )
    }
}
