package com.experience.desktop.ui

import android.widget.Toast
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Apps
import androidx.compose.material.icons.filled.Folder
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.Language
import androidx.compose.material.icons.filled.Notes
import androidx.compose.material.icons.filled.PowerSettingsNew
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.zIndex
import com.experience.desktop.AppRepo
import com.experience.desktop.DesktopController
import com.experience.desktop.PanelType
import kotlinx.coroutines.delay
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

private val DOCK_ITEMS = listOf(
    PanelType.LAUNCHPAD to Icons.Filled.Apps,
    PanelType.ABOUT to Icons.Filled.Info,
    PanelType.FILES to Icons.Filled.Folder,
    PanelType.BROWSER to Icons.Filled.Language,
    PanelType.NOTES to Icons.Filled.Notes,
)

@Composable
fun DesktopScreen(displayId: Int, external: Boolean) {
    DesktopController.showCursor = external
    Box(Modifier.fillMaxSize()) {
        Wallpaper()
        MenuBar()
        DesktopController.windows.sortedBy { it.z }.forEach { WindowFrame(it, displayId) }
        Dock()
        if (DesktopController.launchpadOpen) Launchpad(displayId)
        if (external && DesktopController.showCursor) Pointer()
    }
}

@Composable
private fun Wallpaper() {
    val cs = MaterialTheme.colorScheme
    Box(
        Modifier.fillMaxSize().background(
            Brush.linearGradient(listOf(Color(0xFF141425), Color(0xFF26184A), Color(0xFF3A1E52)))
        )
    ) {
        Canvas(Modifier.fillMaxSize()) {
            drawCircle(Brush.radialGradient(
                listOf(cs.primary.copy(alpha = 0.22f), Color.Transparent),
                center = Offset(size.width * 0.78f, size.height * 0.22f), radius = size.minDimension * 0.6f),
                radius = size.minDimension * 0.6f, center = Offset(size.width * 0.78f, size.height * 0.22f))
            drawCircle(Brush.radialGradient(
                listOf(Color(0xFFF56ED6).copy(alpha = 0.18f), Color.Transparent),
                center = Offset(size.width * 0.2f, size.height * 0.82f), radius = size.minDimension * 0.5f),
                radius = size.minDimension * 0.5f, center = Offset(size.width * 0.2f, size.height * 0.82f))
        }
    }
}

@Composable
private fun MenuBar() {
    val ctx = LocalContext.current
    var clock by remember { mutableStateOf(now()) }
    LaunchedEffect(Unit) { while (true) { clock = now(); delay(1000) } }
    Row(
        Modifier.fillMaxWidth().height(28.dp)
            .background(Color(0x66000000))
            .padding(horizontal = 12.dp)
            .zIndex(50f),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text("◆", color = Color.White, fontSize = 14.sp, fontWeight = FontWeight.Bold)
        Spacer(Modifier.width(10.dp))
        Text("Experience", color = Color.White, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
        Spacer(Modifier.width(16.dp))
        Text("Desktop", color = Color(0xFFD8D2EA), fontSize = 13.sp)
        Spacer(Modifier.weight(1f))
        Text(clock, color = Color.White, fontSize = 13.sp)
        Spacer(Modifier.width(12.dp))
        Icon(Icons.Filled.PowerSettingsNew, "Quit", tint = Color.White,
            modifier = Modifier.size(18.dp).clickable { DesktopController.reset() })
    }
}

@Composable
private fun Dock() {
    val cs = MaterialTheme.colorScheme
    Box(Modifier.fillMaxSize().padding(bottom = 12.dp), contentAlignment = Alignment.BottomCenter) {
        Surface(
            color = Color(0x55101018),
            shape = RoundedCornerShape(22.dp),
            tonalElevation = 8.dp,
            modifier = Modifier.zIndex(40f),
        ) {
            Row(
                Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                DOCK_ITEMS.forEach { (type, icon) ->
                    val running = DesktopController.windows.any { it.type == type && !it.minimized }
                    DockIcon(icon, type.title, running) { DesktopController.open(type) }
                }
            }
        }
    }
}

@Composable
private fun DockIcon(icon: ImageVector, label: String, running: Boolean, onClick: () -> Unit) {
    val cs = MaterialTheme.colorScheme
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Box(
            Modifier.size(46.dp).clip(RoundedCornerShape(14.dp))
                .background(cs.primaryContainer).clickable(onClick = onClick),
            contentAlignment = Alignment.Center,
        ) { Icon(icon, label, tint = cs.onPrimaryContainer, modifier = Modifier.size(26.dp)) }
        Box(Modifier.padding(top = 3.dp).size(4.dp).clip(RoundedCornerShape(50))
            .background(if (running) cs.primary else Color.Transparent))
    }
}

@Composable
private fun Launchpad(displayId: Int) {
    val ctx = LocalContext.current
    val apps = remember { AppRepo.launchable(ctx) }
    Box(
        Modifier.fillMaxSize().background(Color(0xCC0B0B14)).zIndex(60f)
            .clickable { DesktopController.launchpadOpen = false },
        contentAlignment = Alignment.Center,
    ) {
        Column(Modifier.fillMaxSize().padding(40.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Text("Apps", color = Color.White, style = MaterialTheme.typography.headlineSmall)
            Spacer(Modifier.height(20.dp))
            LazyVerticalGrid(columns = GridCells.Adaptive(110.dp), modifier = Modifier.fillMaxSize()) {
                items(apps) { app ->
                    Column(
                        Modifier.padding(12.dp).clickable {
                            val ok = AppRepo.launchOnDisplay(ctx, app, displayId)
                            DesktopController.launchpadOpen = false
                            if (!ok) Toast.makeText(ctx,
                                "This device blocked launching ${app.label} on the external screen",
                                Toast.LENGTH_SHORT).show()
                        },
                        horizontalAlignment = Alignment.CenterHorizontally,
                    ) {
                        Box(Modifier.size(56.dp).clip(RoundedCornerShape(16.dp))
                            .background(MaterialTheme.colorScheme.primaryContainer),
                            contentAlignment = Alignment.Center) {
                            Text(app.label.take(1).uppercase(),
                                color = MaterialTheme.colorScheme.onPrimaryContainer,
                                fontSize = 24.sp, fontWeight = FontWeight.Bold)
                        }
                        Spacer(Modifier.height(6.dp))
                        Text(app.label, color = Color.White, fontSize = 12.sp, maxLines = 1)
                    }
                }
            }
        }
    }
}

@Composable
private fun Pointer() {
    val d = LocalDensity.current.density
    val c = DesktopController.cursor
    Box(Modifier.fillMaxSize().zIndex(100f)) {
        Canvas(Modifier.size(24.dp).offset((c.x / d).dp, (c.y / d).dp)) {
            val p = Path().apply {
                moveTo(0f, 0f)
                lineTo(0f, size.height * 0.8f)
                lineTo(size.width * 0.28f, size.height * 0.62f)
                lineTo(size.width * 0.52f, size.height)
                lineTo(size.width * 0.66f, size.height * 0.92f)
                lineTo(size.width * 0.42f, size.height * 0.54f)
                lineTo(size.width * 0.72f, size.height * 0.5f)
                close()
            }
            drawPath(p, Color.White)
        }
    }
}

private fun now(): String = SimpleDateFormat("EEE d MMM  HH:mm", Locale.getDefault()).format(Date())
