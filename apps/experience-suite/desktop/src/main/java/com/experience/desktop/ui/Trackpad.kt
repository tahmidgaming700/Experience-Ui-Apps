package com.experience.desktop.ui

import androidx.compose.foundation.background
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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Apps
import androidx.compose.material.icons.filled.Cast
import androidx.compose.material.icons.filled.DesktopWindows
import androidx.compose.material.icons.filled.TouchApp
import androidx.compose.material3.Button
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.experience.desktop.DesktopController
import com.experience.desktop.PanelType

/** Shown when no external display is connected: explains Desktop Mode and offers actions. */
@Composable
fun LandingScreen(onPreview: () -> Unit, onConnect: () -> Unit) {
    Column(
        Modifier.fillMaxSize().padding(28.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Icon(Icons.Filled.DesktopWindows, null, Modifier.size(84.dp), tint = MaterialTheme.colorScheme.primary)
        Spacer(Modifier.height(18.dp))
        Text("Desktop Mode", style = MaterialTheme.typography.headlineMedium)
        Spacer(Modifier.height(10.dp))
        Text(
            "Cast Experience UI to a TV or PC for a desktop with windows and a dock. " +
                "Your phone becomes the trackpad.",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center,
            modifier = Modifier.widthIn(max = 420.dp),
        )
        Spacer(Modifier.height(28.dp))
        Button(onClick = onConnect, modifier = Modifier.widthIn(min = 240.dp)) {
            Icon(Icons.Filled.Cast, null, Modifier.size(20.dp)); Spacer(Modifier.width(10.dp))
            Text("Cast / connect a display")
        }
        Spacer(Modifier.height(12.dp))
        FilledTonalButton(onClick = onPreview, modifier = Modifier.widthIn(min = 240.dp)) {
            Icon(Icons.Filled.DesktopWindows, null, Modifier.size(20.dp)); Spacer(Modifier.width(10.dp))
            Text("Preview on this screen")
        }
        Spacer(Modifier.height(20.dp))
        Text(
            "Tip: connect a TV with an HDMI adapter, a Chromecast, or a Windows PC in wireless-display " +
                "(“Connect”) mode, then come back here.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center,
            modifier = Modifier.widthIn(max = 420.dp),
        )
    }
}

/** Shown while an external desktop is active: the phone is a trackpad + buttons. */
@Composable
fun TrackpadScreen(displayName: String, onQuit: () -> Unit) {
    var dragMode by remember { mutableStateOf(false) }
    val cs = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize().padding(16.dp)) {
        Row(Modifier.fillMaxWidth().padding(bottom = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Filled.DesktopWindows, null, Modifier.size(22.dp), tint = cs.primary)
            Spacer(Modifier.width(10.dp))
            Text("Desktop on $displayName", style = MaterialTheme.typography.titleMedium)
        }
        Box(
            Modifier.fillMaxWidth().weight(1f)
                .clip(RoundedCornerShape(20.dp))
                .background(cs.surfaceVariant)
                .pointerInput(dragMode) {
                    detectDragGestures(
                        onDragStart = { if (dragMode) DesktopController.dragStart() },
                        onDragEnd = { if (dragMode) DesktopController.dragEnd() },
                        onDragCancel = { if (dragMode) DesktopController.dragEnd() },
                    ) { change, drag ->
                        change.consume()
                        DesktopController.moveBy(drag.x, drag.y)
                        if (dragMode) DesktopController.dragMove()
                    }
                }
                .pointerInput(Unit) {
                    detectTapGestures(onTap = { DesktopController.click() })
                },
            contentAlignment = Alignment.Center,
        ) {
            Icon(Icons.Filled.TouchApp, null, Modifier.size(40.dp), tint = cs.onSurfaceVariant)
        }
        Spacer(Modifier.height(14.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Button(onClick = { DesktopController.click() }, modifier = Modifier.weight(1f)) { Text("Click") }
            FilterChip(selected = dragMode, onClick = { dragMode = !dragMode }, label = { Text("Drag") })
            OutlinedButton(onClick = { DesktopController.open(PanelType.LAUNCHPAD) }) {
                Icon(Icons.Filled.Apps, null, Modifier.size(18.dp))
            }
        }
        Spacer(Modifier.height(10.dp))
        OutlinedButton(onClick = { DesktopController.reset(); onQuit() }, modifier = Modifier.fillMaxWidth()) {
            Text("Quit Desktop")
        }
    }
}
