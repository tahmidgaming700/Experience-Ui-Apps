package com.experience.settings.ui.pages

import android.content.Intent
import android.provider.Settings
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AccessTime
import androidx.compose.material.icons.outlined.Bluetooth
import androidx.compose.material.icons.outlined.Keyboard
import androidx.compose.material.icons.outlined.Language
import androidx.compose.material.icons.outlined.LocationOn
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.Policy
import androidx.compose.material.icons.outlined.Tune
import androidx.compose.material.icons.outlined.Wifi
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.layout.padding
import com.experience.design.tv.initialFocus
import com.experience.settings.Page
import com.experience.settings.ui.LinkRow
import com.experience.design.components.SectionHeader
import com.experience.settings.ui.canStart

/** A link into Android TV Settings, with fallbacks tried in order. */
private class TvLink(val title: String, val summary: String?, val icon: ImageVector, vararg val intents: Intent)

/** Pages that Android TV Settings (com.android.tv.settings) handles on a TV. */
val TV_HANDOFF_PAGES = setOf(Page.NETWORK, Page.CONNECTED, Page.LOCATION, Page.SECURITY, Page.SYSTEM)

private fun links(page: Page): List<TvLink> {
    val all = Intent(Settings.ACTION_SETTINGS)
    return when (page) {
        Page.NETWORK -> listOf(TvLink("Network & Internet", "Wi-Fi, Ethernet, proxy", Icons.Outlined.Wifi, Intent(Settings.ACTION_WIFI_SETTINGS), all))
        Page.CONNECTED -> listOf(
            TvLink("Remotes & accessories", "Pair a remote, gamepad, keyboard or headphones", Icons.Outlined.Bluetooth, Intent(Settings.ACTION_BLUETOOTH_SETTINGS), all),
        )
        Page.LOCATION -> listOf(TvLink("Location", "Location access and services", Icons.Outlined.LocationOn, Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS), all))
        Page.SECURITY -> listOf(
            TvLink("Security & restrictions", "Unknown sources, restricted profile", Icons.Outlined.Lock, Intent(Settings.ACTION_SECURITY_SETTINGS), all),
            TvLink("App permissions", null, Icons.Outlined.Policy, Intent("android.intent.action.MANAGE_PERMISSIONS")),
        )
        Page.SYSTEM -> listOf(
            TvLink("Date & time", null, Icons.Outlined.AccessTime, Intent(Settings.ACTION_DATE_SETTINGS), all),
            TvLink("Language", null, Icons.Outlined.Language, Intent(Settings.ACTION_LOCALE_SETTINGS), all),
            TvLink("Keyboard", null, Icons.Outlined.Keyboard, Intent(Settings.ACTION_INPUT_METHOD_SETTINGS), all),
        )
        else -> emptyList()
    } + TvLink("All Android TV settings", null, Icons.Outlined.Tune, all)
}

/**
 * TV version of [page]: Experience Settings can't change these platform settings
 * without the platform key, so it opens the matching Android TV Settings screen.
 */
@Composable
fun TvHandoffPage(page: Page, onBack: (() -> Unit)?) {
    val context = LocalContext.current
    val rows = links(page).mapNotNull { l -> l.intents.firstOrNull { context.canStart(it) }?.let { l to it } }.distinctBy { it.first.title }
    com.experience.settings.ui.PageScaffold(page.title, onBack) {
        Text(
            "On Android TV these settings are in Android TV Settings.",
            style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 8.dp),
        )
        if (rows.isEmpty()) {
            Text(
                "Android TV Settings isn't available on this device.",
                style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 8.dp, vertical = 8.dp),
            )
            return@PageScaffold
        }
        SectionHeader("Open")
        rows.forEachIndexed { i, (l, intent) ->
            androidx.compose.foundation.layout.Box(if (i == 0 && onBack != null) Modifier.initialFocus() else Modifier) {
                LinkRow(l.title, l.summary, l.icon, intent, i, rows.size)
            }
        }
    }
}
