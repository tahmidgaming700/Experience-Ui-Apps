package com.experience.desktopos.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.BatteryChargingFull
import androidx.compose.material.icons.rounded.Battery1Bar
import androidx.compose.material.icons.rounded.Battery3Bar
import androidx.compose.material.icons.rounded.Battery5Bar
import androidx.compose.material.icons.rounded.BatteryFull
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Info
import androidx.compose.material.icons.rounded.Notifications
import androidx.compose.material.icons.rounded.NotificationsNone
import androidx.compose.material.icons.rounded.PushPin
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.SettingsEthernet
import androidx.compose.material.icons.rounded.SignalCellularAlt
import androidx.compose.material.icons.rounded.SignalWifi0Bar
import androidx.compose.material.icons.rounded.SignalWifiOff
import androidx.compose.material.icons.rounded.Tune
import androidx.compose.material.icons.automirrored.rounded.VolumeDown
import androidx.compose.material.icons.automirrored.rounded.VolumeOff
import androidx.compose.material.icons.automirrored.rounded.VolumeUp
import androidx.compose.material.icons.rounded.NetworkWifi
import androidx.compose.material.icons.rounded.NetworkWifi1Bar
import androidx.compose.material.icons.rounded.NetworkWifi3Bar
import androidx.compose.material.icons.rounded.SignalWifi4Bar
import androidx.compose.material3.Icon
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
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.experience.desktopos.model.BatteryStatus
import com.experience.desktopos.model.NetworkKind
import com.experience.desktopos.model.NetworkStatus
import com.experience.desktopos.model.NotificationCount
import com.experience.desktopos.model.TaskbarItem
import com.experience.desktopos.model.TaskbarPosition
import com.experience.desktopos.model.VolumeStatus
import com.experience.desktopos.model.WindowGeometry

private val ButtonShape = RoundedCornerShape(10.dp)

/** The taskbar: Start, search, pinned and running apps, and the system tray. */
@Composable
fun Taskbar(state: DesktopUiState, icons: IconSource, actions: DesktopActions, modifier: Modifier = Modifier) {
    val vertical = state.settings.taskbarPosition == TaskbarPosition.LEFT
    val bar = WindowGeometry.TASKBAR_DP.dp
    val tint = panelTint()
    if (!vertical) {
        Row(
            modifier.fillMaxWidth().height(bar).desktopGlass(RectangleShape, tint, alpha = 0.80f).padding(horizontal = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            StartButton(actions.toggleStart)
            SearchPill(actions.openSearch)
            Row(
                Modifier.weight(1f).horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(2.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                for (item in state.taskbar) TaskButton(item, icons, actions, state.canForceStop, vertical = false)
            }
            Tray(state.tray, actions, vertical = false)
        }
    } else {
        Column(
            modifier.fillMaxHeight().width(bar).desktopGlass(RectangleShape, tint, alpha = 0.80f).padding(vertical = 8.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            StartButton(actions.toggleStart)
            TrayButton(Icons.Rounded.Search, "Search", actions.openSearch)
            Column(
                Modifier.weight(1f).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(2.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                for (item in state.taskbar) TaskButton(item, icons, actions, state.canForceStop, vertical = true)
            }
            Tray(state.tray, actions, vertical = true)
        }
    }
}

@Composable
private fun StartButton(onClick: () -> Unit) {
    Box(
        Modifier.size(44.dp).semantics { contentDescription = "Start" }.desktopItem(ButtonShape, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) { MarkIcon(30.dp) }
}

@Composable
private fun SearchPill(onClick: () -> Unit) {
    Row(
        Modifier
            .padding(horizontal = 4.dp)
            .height(38.dp)
            .widthIn(min = 180.dp, max = 260.dp)
            .background(Color.White.copy(alpha = 0.10f), RoundedCornerShape(19.dp))
            .desktopItem(RoundedCornerShape(19.dp), onClick = onClick)
            .padding(horizontal = 14.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(Icons.Rounded.Search, null, Modifier.size(20.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.width(10.dp))
        Text("Search apps", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
    }
}

@Composable
private fun TaskButton(item: TaskbarItem, icons: IconSource, actions: DesktopActions, canForceStop: Boolean, vertical: Boolean) {
    var menuAt by remember { mutableStateOf<Offset?>(null) }
    val anchor = rememberWindowAnchor()
    val cs = MaterialTheme.colorScheme
    Box(
        Modifier
            .size(48.dp)
            .semantics { contentDescription = item.label + if (item.running) ", running" else "" }
            .windowAnchor(anchor)
            .desktopItem(
                ButtonShape,
                selected = item.active,
                onSecondary = { menuAt = anchor.toWindow(it) },
                onLongPress = { menuAt = anchor.toWindow(Offset(24f, 24f)) },
            ) { actions.taskbarClick(item) },
        contentAlignment = Alignment.Center,
    ) {
        AppIcon(icons, item.app, item.packageName, item.label, 30.dp)
        if (item.running) {
            // Running indicator: a short bar, longer and in the accent for the focused window.
            val len = if (item.active) 18.dp else 6.dp
            val color = if (item.active) cs.primary else cs.onSurface.copy(alpha = 0.6f)
            Box(
                Modifier
                    .align(if (vertical) Alignment.CenterStart else Alignment.BottomCenter)
                    .padding(2.dp)
                    .then(if (vertical) Modifier.size(3.dp, len) else Modifier.size(len, 3.dp))
                    .background(color, RoundedCornerShape(2.dp)),
            )
        }
        menuAt?.let { at ->
            DesktopContextMenu(at, taskbarMenu(item, actions, canForceStop), onDismiss = { menuAt = null }, title = item.label)
        }
    }
}

/**
 * A taskbar button's menu. "Open" starts the app or, when it runs, brings its window forward (an
 * app decides itself whether it can have more windows). Android 13 lets no app close another app's
 * single window, so the only way to end a running app is "Force stop", which asks first and is not
 * offered for apps it would break silently (TaskModel.canForceStop).
 */
fun taskbarMenu(item: TaskbarItem, actions: DesktopActions, canForceStop: Boolean): List<MenuItem> = buildList {
    item.app?.let { app -> add(MenuItem("Open", Icons.Rounded.Add) { actions.openApp(app) }) }
    item.app?.let { app ->
        add(MenuItem(if (item.pinned) "Unpin from taskbar" else "Pin to taskbar", Icons.Rounded.PushPin) { actions.pinToTaskbar(app, !item.pinned) })
    }
    add(MenuItem("App info", Icons.Rounded.Info) { actions.appInfo(item.packageName) })
    if (item.running && canForceStop && item.canForceStop) {
        add(
            MenuItem(
                "Force stop", Icons.Rounded.Close, danger = true,
                confirm = Confirmation(
                    title = "Force stop ${item.label}?",
                    message = "Every window of ${item.label} closes at once without saving, so unsaved work is lost. " +
                        "Its alarms, reminders and background work stop until you open it again.",
                    action = "Force stop",
                ),
            ) { actions.forceStop(item.packageName) },
        )
    }
}

@Composable
private fun TrayButton(icon: ImageVector, description: String, onClick: () -> Unit, badge: String = "", content: (@Composable BoxScope.() -> Unit)? = null) {
    Box(
        Modifier.size(40.dp).semantics { contentDescription = description }.desktopItem(ButtonShape, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(icon, null, Modifier.size(20.dp), tint = MaterialTheme.colorScheme.onSurface)
        if (badge.isNotEmpty()) CountBadge(badge, Modifier.align(Alignment.TopEnd).padding(top = 3.dp, end = 2.dp))
        content?.invoke(this)
    }
}

fun networkIcon(n: NetworkStatus): ImageVector = when (n.kind) {
    NetworkKind.NONE -> Icons.Rounded.SignalWifiOff
    NetworkKind.ETHERNET -> Icons.Rounded.SettingsEthernet
    NetworkKind.OTHER -> Icons.Rounded.SignalCellularAlt
    NetworkKind.WIFI -> when (n.wifiLevel) {
        0 -> Icons.Rounded.SignalWifi0Bar
        1 -> Icons.Rounded.NetworkWifi1Bar
        2 -> Icons.Rounded.NetworkWifi
        3 -> Icons.Rounded.NetworkWifi3Bar
        else -> Icons.Rounded.SignalWifi4Bar
    }
}

fun networkLabel(n: NetworkStatus): String = when (n.kind) {
    NetworkKind.NONE -> "Not connected"
    NetworkKind.ETHERNET -> if (n.validated) "Ethernet: connected" else "Ethernet: no internet"
    NetworkKind.WIFI -> if (n.validated) "Wi-Fi: connected" else "Wi-Fi: no internet"
    NetworkKind.OTHER -> "Connected"
}

fun volumeIcon(v: VolumeStatus): ImageVector = when {
    v.muted || v.level == 0 -> Icons.AutoMirrored.Rounded.VolumeOff
    v.fraction < 0.5f -> Icons.AutoMirrored.Rounded.VolumeDown
    else -> Icons.AutoMirrored.Rounded.VolumeUp
}

fun batteryIcon(b: BatteryStatus): ImageVector = when {
    b.charging -> Icons.Rounded.BatteryChargingFull
    b.percent >= 90 -> Icons.Rounded.BatteryFull
    b.percent >= 60 -> Icons.Rounded.Battery5Bar
    b.percent >= 30 -> Icons.Rounded.Battery3Bar
    else -> Icons.Rounded.Battery1Bar
}

@Composable
private fun Tray(tray: TrayState, actions: DesktopActions, vertical: Boolean) {
    val items: @Composable () -> Unit = {
        val count = tray.notificationCount
        TrayButton(
            if (count != null && count > 0) Icons.Rounded.Notifications else Icons.Rounded.NotificationsNone,
            if (count == null) "Notifications" else "$count notifications",
            actions.notifications,
            badge = NotificationCount.badge(count ?: 0),
        )
        TrayButton(networkIcon(tray.network), networkLabel(tray.network), actions.network)
        TrayButton(volumeIcon(tray.volume), "Volume ${(tray.volume.fraction * 100).toInt()}%", actions.volume)
        if (tray.battery.present) {
            TrayButton(batteryIcon(tray.battery), "Battery ${tray.battery.percent}%" + if (tray.battery.charging) ", charging" else "", actions.battery)
        }
    }
    if (!vertical) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
            items()
            Column(
                Modifier
                    .height(48.dp)
                    .desktopItem(ButtonShape, onClick = actions.calendar)
                    .padding(horizontal = 10.dp),
                verticalArrangement = Arrangement.Center,
                horizontalAlignment = Alignment.End,
            ) {
                Text(tray.time, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurface, maxLines = 1)
                Text(tray.date, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
            }
            TrayButton(Icons.Rounded.Tune, "Quick settings", actions.quickSettings)
        }
    } else {
        Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(2.dp)) {
            items()
            Box(
                Modifier.fillMaxWidth().padding(horizontal = 4.dp).desktopItem(ButtonShape, onClick = actions.calendar).padding(vertical = 6.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(tray.time, style = MaterialTheme.typography.labelMedium, textAlign = TextAlign.Center, color = MaterialTheme.colorScheme.onSurface, maxLines = 2, overflow = TextOverflow.Clip)
            }
            TrayButton(Icons.Rounded.Tune, "Quick settings", actions.quickSettings)
        }
    }
}

/** Fills the space of the taskbar inside a full-screen box. */
@Composable
fun BoxScope.TaskbarSlot(state: DesktopUiState, icons: IconSource, actions: DesktopActions) {
    val vertical = state.settings.taskbarPosition == TaskbarPosition.LEFT
    Box(Modifier.align(if (vertical) Alignment.CenterStart else Alignment.BottomCenter).then(if (vertical) Modifier.fillMaxHeight() else Modifier.fillMaxWidth())) {
        Taskbar(state, icons, actions)
    }
}
