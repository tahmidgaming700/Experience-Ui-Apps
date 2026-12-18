package com.experience.settings.ui.pages

import android.content.Intent
import android.hardware.display.DisplayManager
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Cast
import androidx.compose.material.icons.outlined.DesktopWindows
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.experience.design.components.GroupedRow
import com.experience.settings.ui.Group
import com.experience.settings.ui.InfoRow
import com.experience.settings.ui.PageScaffold
import com.experience.settings.ui.link
import com.experience.settings.ui.rememberSystemValue
import com.experience.settings.ui.startSafely

private const val DESKTOP_PKG = "com.experience.desktop"

@Composable
fun DesktopModePage(onBack: (() -> Unit)?) {
    val context = LocalContext.current
    val dm = context.getSystemService(DisplayManager::class.java)
    val installed = context.packageManager.getLaunchIntentForPackage(DESKTOP_PKG) != null
    val external = rememberSystemValue {
        dm.getDisplays(DisplayManager.DISPLAY_CATEGORY_PRESENTATION).firstOrNull()
    }
    DisposableEffect(Unit) {
        val listener = object : DisplayManager.DisplayListener {
            override fun onDisplayAdded(displayId: Int) = external.refresh()
            override fun onDisplayRemoved(displayId: Int) = external.refresh()
            override fun onDisplayChanged(displayId: Int) = external.refresh()
        }
        dm.registerDisplayListener(listener, Handler(Looper.getMainLooper()))
        onDispose { dm.unregisterDisplayListener(listener) }
    }

    PageScaffold("Desktop Mode", onBack) {
        Text(
            "Turn Experience UI into a desktop on a bigger screen. Connect a TV (HDMI or " +
                "Chromecast) or a Windows PC in wireless-display mode, and your phone becomes a " +
                "trackpad for windows, a dock and a launchpad, like a desktop computer.",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(horizontal = 20.dp, vertical = 8.dp),
        )
        Group(null) {
            row { i, n ->
                GroupedRow(
                    title = "Open Desktop Mode",
                    index = i, count = n,
                    summary = if (installed) "Start the desktop or preview it here" else "Experience Desktop app not installed",
                    icon = Icons.Outlined.DesktopWindows,
                    onClick = {
                        val launch = context.packageManager.getLaunchIntentForPackage(DESKTOP_PKG)
                            ?: Intent("com.experience.desktop.action.START").setPackage(DESKTOP_PKG)
                        context.startSafely(launch)
                    },
                )
            }
        }
        Group("Display") {
            row { i, n ->
                InfoRow(
                    "External display",
                    external.value?.name ?: "Not connected",
                    i, n,
                )
            }
            link(
                context, "Cast or connect a display", "Wireless display, HDMI, Chromecast",
                Icons.Outlined.Cast,
                Intent("android.settings.CAST_SETTINGS"),
                Intent(Settings.ACTION_DISPLAY_SETTINGS),
            )
        }
        Group("Tips") {
            row { i, n ->
                InfoRow(
                    "Windows PC",
                    "Open Connect (Win+K) in Windows, then cast from here",
                    i, n,
                )
            }
            row { i, n ->
                InfoRow(
                    "Trackpad",
                    "Drag to move the pointer, tap to click, hold Drag to move windows",
                    i, n,
                )
            }
        }
    }
}
