package com.experience.settings.ui

import android.content.Intent
import android.provider.Settings
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.outlined.Accessibility
import androidx.compose.material.icons.outlined.Apps
import androidx.compose.material.icons.outlined.BatteryFull
import androidx.compose.material.icons.outlined.Bluetooth
import androidx.compose.material.icons.outlined.BrightnessMedium
import androidx.compose.material.icons.outlined.DesktopWindows
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.LocationOn
import androidx.compose.material.icons.outlined.Notifications
import androidx.compose.material.icons.outlined.Palette
import androidx.compose.material.icons.outlined.SearchOff
import androidx.compose.material.icons.outlined.Security
import androidx.compose.material.icons.outlined.SettingsSuggest
import androidx.compose.material.icons.outlined.Storage
import androidx.compose.material.icons.outlined.SystemUpdate
import androidx.compose.material.icons.outlined.Tune
import androidx.compose.material.icons.outlined.VerifiedUser
import androidx.compose.material.icons.outlined.Wifi
import androidx.compose.material.icons.automirrored.outlined.VolumeUp
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.material3.OutlinedTextFieldDefaults
import com.experience.design.components.BadgeColors
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.experience.design.components.EmptyState
import com.experience.design.components.ExperienceScaffold
import com.experience.design.components.GroupedRow
import com.experience.design.components.HeroCard
import com.experience.design.components.SectionHeader
import com.experience.design.system.SystemInfo
import com.experience.design.theme.ExperienceShape
import com.experience.design.tv.LocalIsTv
import com.experience.design.tv.initialFocus
import com.experience.settings.Page
import com.experience.settings.SettingsSearch
import com.experience.settings.system.PlayProtect

val Page.icon: ImageVector
    get() = when (this) {
        Page.NETWORK -> Icons.Outlined.Wifi
        Page.CONNECTED -> Icons.Outlined.Bluetooth
        Page.DESKTOP -> Icons.Outlined.DesktopWindows
        Page.DISPLAY -> Icons.Outlined.BrightnessMedium
        Page.STYLE -> Icons.Outlined.Palette
        Page.SOUND -> Icons.AutoMirrored.Outlined.VolumeUp
        Page.NOTIFICATIONS -> Icons.Outlined.Notifications
        Page.APPS -> Icons.Outlined.Apps
        Page.BATTERY -> Icons.Outlined.BatteryFull
        Page.STORAGE -> Icons.Outlined.Storage
        Page.SECURITY -> Icons.Outlined.Security
        Page.PLAY_PROTECT -> Icons.Outlined.VerifiedUser
        Page.ACCESSIBILITY -> Icons.Outlined.Accessibility
        Page.LOCATION -> Icons.Outlined.LocationOn
        Page.SYSTEM -> Icons.Outlined.SettingsSuggest
        Page.UPDATES -> Icons.Outlined.SystemUpdate
        Page.EARTHOS_UPDATE -> Icons.Outlined.SystemUpdate
        Page.ABOUT -> Icons.Outlined.Info
    }

/** One UI-style category colours for the hub icons. */
val Page.color: Color
    get() = when (this) {
        Page.NETWORK -> BadgeColors.blue
        Page.CONNECTED -> BadgeColors.indigo
        Page.DESKTOP -> BadgeColors.teal
        Page.DISPLAY -> BadgeColors.green
        Page.STYLE -> BadgeColors.pink
        Page.SOUND -> BadgeColors.purple
        Page.NOTIFICATIONS -> BadgeColors.orange
        Page.APPS -> BadgeColors.blue
        Page.BATTERY -> BadgeColors.green
        Page.STORAGE -> BadgeColors.amber
        Page.SECURITY -> BadgeColors.indigo
        Page.PLAY_PROTECT -> BadgeColors.green
        Page.ACCESSIBILITY -> BadgeColors.teal
        Page.LOCATION -> BadgeColors.red
        Page.SYSTEM -> BadgeColors.slate
        Page.UPDATES -> BadgeColors.purple
        Page.EARTHOS_UPDATE -> BadgeColors.blue
        Page.ABOUT -> BadgeColors.slate
    }

/** Pages that don't apply to a TV (no desktop mode, no battery). */
val TV_HIDDEN_PAGES = setOf(Page.DESKTOP, Page.BATTERY)

/**
 * Pages left out of the hub on this device: Play Protect certification only on builds
 * with Google apps (Vanilla builds still reach its explanation through search).
 */
fun hubHiddenPages(tv: Boolean, hasGms: Boolean): Set<Page> =
    (if (tv) TV_HIDDEN_PAGES else emptySet()) + (if (hasGms) emptySet() else setOf(Page.PLAY_PROTECT))

private val sections = listOf(
    "Connectivity" to listOf(Page.NETWORK, Page.CONNECTED, Page.DESKTOP),
    "Personalise" to listOf(Page.STYLE, Page.DISPLAY, Page.SOUND, Page.NOTIFICATIONS),
    "Device" to listOf(Page.APPS, Page.BATTERY, Page.STORAGE),
    "Privacy & safety" to listOf(Page.SECURITY, Page.PLAY_PROTECT, Page.LOCATION, Page.ACCESSIBILITY),
    "System" to listOf(Page.SYSTEM, Page.UPDATES, Page.ABOUT),
)

/** Searchable hub listing every section; [selected] highlights the open page on tablets. */
@Composable
fun Hub(query: String, onQuery: (String) -> Unit, selected: Page?, onOpen: (Page) -> Unit) {
    val context = LocalContext.current
    val tv = LocalIsTv.current
    val hasGms = remember { PlayProtect.googleApps(context).hasGms }
    ExperienceScaffold(title = "Settings") { padding ->
        Column(Modifier.padding(padding).verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(bottom = 32.dp)) {
            // TV: no search field (a focused text field opens the on-screen keyboard and
            // traps left/right); the hub is short enough to browse with the D-pad.
            if (!tv) OutlinedTextField(
                value = query, onValueChange = onQuery,
                placeholder = { Text("Search settings") },
                leadingIcon = { Icon(Icons.Filled.Search, contentDescription = null) },
                trailingIcon = if (query.isNotEmpty()) ({ IconButton(onClick = { onQuery("") }) { Icon(Icons.Filled.Close, "Clear search") } }) else null,
                singleLine = true,
                shape = ExperienceShape.pill,
                // A glass pill: translucent body, bright rim, accent rim when focused.
                colors = OutlinedTextFieldDefaults.colors(
                    focusedContainerColor = MaterialTheme.colorScheme.surfaceContainerLowest.copy(alpha = 0.62f),
                    unfocusedContainerColor = MaterialTheme.colorScheme.surfaceContainerLowest.copy(alpha = 0.46f),
                    unfocusedBorderColor = Color.White.copy(alpha = 0.45f),
                ),
                modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp),
            )
            if (query.isNotBlank()) {
                val results = SettingsSearch.search(query).filter { !tv || it.page !in TV_HIDDEN_PAGES }
                if (results.isEmpty()) EmptyState(Icons.Outlined.SearchOff, "No results", "Try another word, such as “brightness” or “Bluetooth”.")
                results.forEachIndexed { i, r ->
                    GroupedRow(title = r.title, summary = r.page.title, icon = r.page.icon, iconColor = r.page.color, index = i, count = results.size, onClick = { onOpen(r.page) })
                }
                return@Column
            }
            HeroCard(
                title = SystemInfo.experienceDisplayVersion,
                body = if (SystemInfo.isExperienceUi) "Build ${SystemInfo.experienceBuildNumber} · Android ${SystemInfo.androidVersion}" else "Android ${SystemInfo.androidVersion} · ${if (tv) "select" else "tap"} for device details",
                icon = Icons.Outlined.Info,
                onClick = { onOpen(Page.ABOUT) },
                modifier = Modifier.padding(top = 8.dp).initialFocus(enabled = selected == null),
            )
            sections.forEach { (header, all) ->
                val pages = all - hubHiddenPages(tv, hasGms)
                SectionHeader(header)
                pages.forEachIndexed { i, p ->
                    GroupedRow(
                        title = p.title, summary = if (tv) p.tvSummary ?: p.summary else p.summary, icon = p.icon, iconColor = p.color, index = i, count = pages.size,
                        onClick = { onOpen(p) },
                        // TV two-pane: focus starts on the open section.
                        modifier = Modifier.semantics { this.selected = p == selected }.initialFocus(enabled = p == selected),
                    )
                }
            }
            if (tv) {
                // Android TV Settings (com.android.tv.settings) owns the platform pages.
                val atv = Intent(Settings.ACTION_SETTINGS)
                if (context.canStart(atv)) {
                    SectionHeader("More")
                    LinkRow("Android TV settings", "Network, remotes & accessories, apps, device preferences", Icons.Outlined.Tune, atv, 0, 1)
                }
            } else {
                val aosp = Intent(Settings.ACTION_SETTINGS).setPackage("com.android.settings")
                if (context.canStart(aosp)) {
                    SectionHeader("More")
                    LinkRow("All Android settings", "Advanced pages in the system Settings app", Icons.Outlined.Tune, aosp, 0, 1)
                }
            }
            if (!tv) Text(
                "Long-press a value on About to copy it.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(16.dp),
            )
        }
    }
}
