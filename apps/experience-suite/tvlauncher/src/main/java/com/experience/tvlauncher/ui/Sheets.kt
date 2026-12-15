@file:OptIn(ExperimentalComposeUiApi::class)

package com.experience.tvlauncher.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.OpenInNew
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.Input
import androidx.compose.material.icons.outlined.NotificationsOff
import androidx.compose.material.icons.outlined.OpenWith
import androidx.compose.material.icons.outlined.Restore
import androidx.compose.material.icons.outlined.Star
import androidx.compose.material.icons.outlined.StarOutline
import androidx.compose.material.icons.outlined.VisibilityOff
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.ExperimentalComposeUiApi
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.experience.design.tv.Tv
import com.experience.design.tv.initialFocus
import com.experience.design.tv.onMenuKey
import com.experience.tvlauncher.HomeState
import com.experience.tvlauncher.TvInputItem
import com.experience.tvlauncher.TvNotification
import com.experience.tvlauncher.model.HomeRow
import com.experience.tvlauncher.model.TvApp

private val PanelColor = Color(0xF2141731)
private val PanelShape = RoundedCornerShape(28.dp)

/** Long-press / MENU menu of an app card. */
@Composable
fun AppMenu(
    app: TvApp,
    favourite: Boolean,
    canMove: Boolean,
    onDismiss: () -> Unit,
    onOpen: () -> Unit,
    onMove: () -> Unit,
    onFavourite: () -> Unit,
    onHide: () -> Unit,
    onInfo: () -> Unit,
    onUninstall: () -> Unit,
) {
    Dialog(onDismissRequest = onDismiss) {
        AppMenuContent(app, favourite, canMove, onOpen, onMove, onFavourite, onHide, onInfo, onUninstall)
    }
}

@Composable
fun AppMenuContent(
    app: TvApp,
    favourite: Boolean,
    canMove: Boolean,
    onOpen: () -> Unit,
    onMove: () -> Unit,
    onFavourite: () -> Unit,
    onHide: () -> Unit,
    onInfo: () -> Unit,
    onUninstall: () -> Unit,
) {
    Column(
        Modifier
            .semantics { testTagsAsResourceId = true }
            .testTag("tv_menu")
            .width(380.dp)
            .background(PanelColor, PanelShape)
            .border(1.dp, Color.White.copy(alpha = 0.16f), PanelShape)
            .padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text(app.label, style = MaterialTheme.typography.headlineSmall, color = TvHomeColors.OnGlass, modifier = Modifier.padding(start = 4.dp, bottom = 6.dp))
        SheetRow("Open", icon = Icons.AutoMirrored.Outlined.OpenInNew, modifier = Modifier.initialFocus().testTag("tv_menu_open"), onClick = onOpen)
        if (canMove) SheetRow("Move", icon = Icons.Outlined.OpenWith, modifier = Modifier.testTag("tv_menu_move"), onClick = onMove)
        SheetRow(
            if (favourite) "Remove from favourites" else "Add to favourites",
            icon = if (favourite) Icons.Outlined.Star else Icons.Outlined.StarOutline,
            modifier = Modifier.testTag("tv_menu_favourite"), onClick = onFavourite,
        )
        SheetRow("Hide", summary = "Show it again from Customize", icon = Icons.Outlined.VisibilityOff, modifier = Modifier.testTag("tv_menu_hide"), onClick = onHide)
        SheetRow("App info", icon = Icons.Outlined.Info, modifier = Modifier.testTag("tv_menu_info"), onClick = onInfo)
        if (!app.system) SheetRow("Uninstall", icon = Icons.Outlined.Delete, modifier = Modifier.testTag("tv_menu_uninstall"), onClick = onUninstall)
    }
}

/** Glass panel sliding over the right side of the screen. */
@Composable
private fun SidePanel(tag: String, title: String, onDismiss: () -> Unit, content: LazyListScope.() -> Unit) {
    Dialog(onDismissRequest = onDismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.CenterEnd) {
            SidePanelContent(tag, title, content)
        }
    }
}

@Composable
fun SidePanelContent(tag: String, title: String, content: LazyListScope.() -> Unit) {
    Column(
        Modifier
            .semantics { testTagsAsResourceId = true }
            .testTag(tag)
            .fillMaxHeight()
            .width(420.dp)
            .background(PanelColor, RoundedCornerShape(topStart = 32.dp, bottomStart = 32.dp))
            .border(1.dp, Color.White.copy(alpha = 0.14f), RoundedCornerShape(topStart = 32.dp, bottomStart = 32.dp)),
    ) {
        Text(
            title, style = MaterialTheme.typography.headlineSmall, color = TvHomeColors.OnGlass,
            modifier = Modifier.padding(start = 28.dp, end = Tv.SafeHorizontal, top = Tv.SafeVertical + 8.dp, bottom = 12.dp),
        )
        LazyColumn(
            contentPadding = PaddingValues(start = 24.dp, end = Tv.SafeHorizontal, bottom = Tv.SafeVertical + 8.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
            content = content,
        )
    }
}

@Composable
private fun ColumnScope.Hint(text: String) {
    Text(text, color = TvHomeColors.OnGlassMuted, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(4.dp))
}

@Composable
fun NotificationsSheet(notifications: List<TvNotification>, access: Boolean, actions: HomeActions, onDismiss: () -> Unit) {
    SidePanel("tv_sheet_notifications", "Notifications", onDismiss) { notificationItems(notifications, access, actions, onDismiss) }
}

fun LazyListScope.notificationItems(notifications: List<TvNotification>, access: Boolean, actions: HomeActions, onClose: () -> Unit = {}) {
    if (!access) {
        item {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Hint("Notification access is off, so the home screen can't show notifications.")
                SheetRow("Turn on", summary = "Let Experience TV Home show your notifications", icon = Icons.Outlined.NotificationsOff, modifier = Modifier.initialFocus()) { actions.enableNotifications() }
            }
        }
        return
    }
    if (notifications.isEmpty()) {
        item {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Hint("No notifications")
                // Something to focus, so the D-pad is not left with nothing selected.
                SheetRow("Close", icon = Icons.Outlined.Close, modifier = Modifier.initialFocus().testTag("tv_sheet_close"), onClick = onClose)
            }
        }
        return
    }
    items(notifications, key = { it.key }) { n ->
        val first = n.key == notifications.first().key
        SheetRow(
            title = n.title.ifBlank { n.appLabel },
            summary = listOf(n.appLabel.takeIf { n.title.isNotBlank() }, n.text.takeIf { it.isNotBlank() }).filterNotNull().joinToString(" · "),
            modifier = (if (first) Modifier.initialFocus() else Modifier).onMenuKey { if (n.clearable) actions.dismissNotification(n) },
            // Many TV remotes have no MENU key: holding OK dismisses too.
            onLongClick = if (n.clearable) ({ actions.dismissNotification(n) }) else null,
            trailing = if (n.clearable) "Hold OK or MENU to dismiss" else null,
        ) { actions.openNotification(n) }
    }
}

@Composable
fun InputsSheet(inputs: List<TvInputItem>, actions: HomeActions, onDismiss: () -> Unit) {
    SidePanel("tv_sheet_inputs", "Inputs", onDismiss) {
        items(inputs, key = { it.id }) { input ->
            SheetRow(
                input.label,
                summary = if (input.passthrough) "External input" else "TV channels",
                icon = Icons.Outlined.Input,
                modifier = if (input.id == inputs.first().id) Modifier.initialFocus() else Modifier,
            ) { onDismiss(); actions.openInput(input) }
        }
    }
}

@Composable
fun CustomizeSheet(state: HomeState, actions: HomeActions, onDismiss: () -> Unit) {
    SidePanel("tv_sheet_customize", "Customize home", onDismiss) { customizeItems(state, actions) }
}

fun LazyListScope.customizeItems(state: HomeState, actions: HomeActions) {
    item { Column { Hint("Rows") } }
    HomeRow.entries.forEachIndexed { i, row ->
        item(key = "row_${row.id}") {
            val shown = row !in state.customization.hiddenRows
            SheetRow(
                row.title,
                trailing = if (shown) "Shown" else "Hidden",
                modifier = if (i == 0) Modifier.initialFocus() else Modifier,
            ) { actions.setRowHidden(row, shown) }
        }
    }
    val hidden = state.apps.filter { it.key in state.customization.hidden }.sortedBy { it.label.lowercase() }
    item { Column { Hint(if (hidden.isEmpty()) "No hidden apps" else "Hidden apps: select one to show it again") } }
    items(hidden, key = { "hidden_${it.key}" }) { app ->
        SheetRow(app.label, icon = Icons.Outlined.VisibilityOff, trailing = "Show") { actions.unhide(app.key) }
    }
    item(key = "reset") {
        SheetRow("Reset order", summary = "Sort every row alphabetically again", icon = Icons.Outlined.Restore) { actions.resetOrder() }
    }
}
