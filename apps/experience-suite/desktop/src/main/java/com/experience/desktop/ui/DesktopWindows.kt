package com.experience.desktop.ui

import android.os.Build
import android.os.Environment
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material.icons.filled.Folder
import androidx.compose.material.icons.filled.InsertDriveFile
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.zIndex
import com.experience.desktop.DeskWindow
import com.experience.desktop.DesktopController
import com.experience.desktop.PanelType
import com.experience.design.system.SystemInfo
import java.io.File

/** A draggable, resizable freeform window with a desktop-style title bar. */
@Composable
fun WindowFrame(win: DeskWindow, displayId: Int) {
    if (win.minimized) return
    val density = LocalDensity.current.density
    val cs = MaterialTheme.colorScheme
    Box(
        Modifier
            .zIndex(win.z.toFloat())
            .offset(win.x.dp, win.y.dp)
            .size(win.w.dp, win.h.dp)
            .clip(RoundedCornerShape(16.dp))
            .background(cs.surface)
            .border(1.dp, cs.outlineVariant, RoundedCornerShape(16.dp))
            .pointerInput(win) { detectTapGestures { DesktopController.focus(win) } }
    ) {
        Column(Modifier.fillMaxSize()) {
            // title bar
            Row(
                Modifier
                    .fillMaxWidth()
                    .height(40.dp)
                    .background(cs.surfaceVariant)
                    .pointerInput(win) {
                        detectDragGestures(onDragStart = { DesktopController.focus(win) }) { _, drag ->
                            win.x += drag.x / density
                            win.y += drag.y / density
                        }
                    }
                    .padding(horizontal = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                TrafficLight(Color(0xFFFF5F57)) { DesktopController.close(win) }
                Spacer(Modifier.width(8.dp))
                TrafficLight(Color(0xFFFEBC2E)) { win.minimized = true }
                Spacer(Modifier.width(8.dp))
                TrafficLight(Color(0xFF28C840)) { toggleMax(win, density) }
                Spacer(Modifier.width(14.dp))
                Text(win.type.title, color = cs.onSurfaceVariant, fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            Box(Modifier.fillMaxSize()) {
                when (win.type) {
                    PanelType.ABOUT -> AboutPanel()
                    PanelType.FILES -> FilesPanel()
                    PanelType.BROWSER -> BrowserPanel()
                    PanelType.NOTES -> NotesPanel()
                    PanelType.LAUNCHPAD -> {}
                }
                // resize handle
                Box(
                    Modifier
                        .align(Alignment.BottomEnd)
                        .size(20.dp)
                        .pointerInput(win) {
                            detectDragGestures { _, drag ->
                                win.w = (win.w + drag.x / density).coerceAtLeast(260f)
                                win.h = (win.h + drag.y / density).coerceAtLeast(180f)
                            }
                        }
                )
            }
        }
    }
}

private fun toggleMax(win: DeskWindow, density: Float) {
    if (win.maximized) {
        win.x = win.rx; win.y = win.ry; win.w = win.rw; win.h = win.rh; win.maximized = false
    } else {
        win.rx = win.x; win.ry = win.y; win.rw = win.w; win.rh = win.h
        win.x = 8f; win.y = 40f
        win.w = DesktopController.surfaceW / density - 16f
        win.h = DesktopController.surfaceH / density - 112f
        win.maximized = true
    }
    DesktopController.focus(win)
}

@Composable
private fun TrafficLight(color: Color, onClick: () -> Unit) {
    Box(Modifier.size(13.dp).clip(RoundedCornerShape(50)).background(color).clickable(onClick = onClick))
}

// ---- panels ----------------------------------------------------------------

@Composable
private fun AboutPanel() {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp)) {
        Text(
            if (SystemInfo.isExperienceUi) SystemInfo.experienceDisplayVersion else "Experience UI",
            style = MaterialTheme.typography.headlineSmall,
            color = MaterialTheme.colorScheme.primary,
        )
        Spacer(Modifier.height(12.dp))
        InfoRow("Device", Build.MODEL)
        InfoRow("Manufacturer", Build.MANUFACTURER)
        InfoRow("Android", "${SystemInfo.androidVersion} (API ${SystemInfo.sdkInt})")
        InfoRow("Experience build", SystemInfo.experienceBuildNumber)
        InfoRow("Security patch", SystemInfo.securityPatch)
        InfoRow("Kernel", SystemInfo.kernel)
    }
}

@Composable
private fun InfoRow(label: String, value: String) {
    Row(Modifier.fillMaxWidth().padding(vertical = 6.dp)) {
        Text(label, Modifier.width(140.dp), color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 14.sp)
        Text(value, color = MaterialTheme.colorScheme.onSurface, fontSize = 14.sp)
    }
}

@Composable
private fun FilesPanel() {
    val root = remember {
        runCatching { Environment.getExternalStorageDirectory() }.getOrNull() ?: File("/")
    }
    var dir by remember { mutableStateOf(root) }
    val entries = remember(dir) {
        runCatching { dir.listFiles()?.sortedWith(compareBy({ !it.isDirectory }, { it.name.lowercase() })) }
            .getOrNull().orEmpty()
    }
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().padding(10.dp), verticalAlignment = Alignment.CenterVertically) {
            if (dir.parentFile != null && dir.absolutePath != "/") {
                Icon(Icons.Filled.ArrowBack, "Up",
                    Modifier.size(22.dp).clickable { dir.parentFile?.let { dir = it } })
                Spacer(Modifier.width(10.dp))
            }
            Text(dir.absolutePath, maxLines = 1, overflow = TextOverflow.Ellipsis, fontSize = 13.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        if (entries.isEmpty()) {
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                Text("Empty or not accessible", color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        } else {
            LazyColumn(Modifier.fillMaxSize()) {
                items(entries) { f ->
                    Row(
                        Modifier.fillMaxWidth()
                            .clickable(enabled = f.isDirectory) { if (f.isDirectory) dir = f }
                            .padding(horizontal = 14.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(
                            if (f.isDirectory) Icons.Filled.Folder else Icons.Filled.InsertDriveFile,
                            null, Modifier.size(22.dp),
                            tint = if (f.isDirectory) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Spacer(Modifier.width(12.dp))
                        Text(f.name, maxLines = 1, overflow = TextOverflow.Ellipsis, fontSize = 14.sp)
                    }
                }
            }
        }
    }
}

@Composable
private fun BrowserPanel() {
    var url by remember { mutableStateOf("https://www.google.com") }
    var toLoad by remember { mutableStateOf(url) }
    Column(Modifier.fillMaxSize()) {
        OutlinedTextField(
            value = url, onValueChange = { url = it },
            singleLine = true,
            modifier = Modifier.fillMaxWidth().padding(8.dp),
            label = { Text("Address") },
        )
        Row(Modifier.padding(horizontal = 8.dp)) {
            Text("Go", color = MaterialTheme.colorScheme.primary,
                modifier = Modifier.clip(RoundedCornerShape(8.dp)).clickable {
                    toLoad = if (url.startsWith("http")) url else "https://$url"
                }.padding(horizontal = 12.dp, vertical = 4.dp))
        }
        AndroidView(
            factory = { ctx ->
                WebView(ctx).apply {
                    webViewClient = WebViewClient()
                    settings.javaScriptEnabled = true
                    settings.domStorageEnabled = true
                    loadUrl(toLoad)
                }
            },
            update = { it.loadUrl(toLoad) },
            modifier = Modifier.fillMaxSize(),
        )
    }
}

@Composable
private fun NotesPanel() {
    var text by remember { mutableStateOf("") }
    OutlinedTextField(
        value = text, onValueChange = { text = it },
        modifier = Modifier.fillMaxSize().padding(10.dp),
        textStyle = MaterialTheme.typography.bodyLarge.copy(fontFamily = FontFamily.Default),
        label = { Text("Scratch notes") },
    )
}
