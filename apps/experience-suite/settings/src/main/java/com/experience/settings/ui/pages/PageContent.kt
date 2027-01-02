package com.experience.settings.ui.pages

import androidx.compose.runtime.Composable
import com.experience.design.tv.LocalIsTv
import com.experience.settings.Page

/** Renders [page]; [onBack] is null in the two-pane layout. */
@Composable
fun PageContent(page: Page, onBack: (() -> Unit)?, onOpen: (Page) -> Unit) {
    if (LocalIsTv.current && page in TV_HANDOFF_PAGES) {
        TvHandoffPage(page, onBack)
        return
    }
    when (page) {
        Page.NETWORK -> NetworkPage(onBack)
        Page.CONNECTED -> ConnectedPage(onBack)
        Page.DESKTOP -> DesktopModePage(onBack)
        Page.DISPLAY -> DisplayPage(onBack)
        Page.STYLE -> StylePage(onBack)
        Page.SOUND -> SoundPage(onBack)
        Page.NOTIFICATIONS -> NotificationsPage(onBack)
        Page.APPS -> AppsPage(onBack)
        Page.BATTERY -> BatteryPage(onBack)
        Page.STORAGE -> StoragePage(onBack)
        Page.SECURITY -> SecurityPage(onBack, onOpen)
        Page.PLAY_PROTECT -> PlayProtectPage(onBack)
        Page.ACCESSIBILITY -> AccessibilityPage(onBack)
        Page.LOCATION -> LocationPage(onBack)
        Page.SYSTEM -> SystemPage(onBack, onOpen)
        Page.UPDATES -> UpdatesPage(onBack)
        Page.EARTHOS_UPDATE -> EarthOsUpdatePage(onBack)
        Page.ABOUT -> AboutPage(onBack)
    }
}
