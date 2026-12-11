package com.experience.desktop

import android.content.Context
import android.content.Intent
import android.hardware.display.DisplayManager
import android.os.Handler
import android.os.Looper
import android.view.Display
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.Icon
import androidx.compose.material3.SmallFloatingActionButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.experience.design.ExperienceActivity
import com.experience.desktop.ui.DesktopScreen
import com.experience.desktop.ui.LandingScreen
import com.experience.desktop.ui.TrackpadScreen

class MainActivity : ExperienceActivity() {
    @Composable
    override fun Content() {
        val activity = LocalContext.current as ComponentActivity
        val external by rememberExternalDisplay()
        var preview by remember { mutableStateOf(false) }

        // Mirror the desktop onto the external display whenever one is connected.
        DisposableEffect(external) {
            var pres: DesktopPresentation? = null
            val display = external
            if (display != null) {
                preview = false
                pres = DesktopPresentation(activity, display)
                runCatching { pres.show() }
            }
            onDispose {
                runCatching { pres?.dismiss() }
                DesktopController.rootView = null
            }
        }

        when {
            external != null -> TrackpadScreen(external?.name ?: "display") { }
            preview -> Box(Modifier.fillMaxSize()) {
                DisposableEffect(Unit) {
                    DesktopController.rootView = null
                    val m = activity.resources.displayMetrics
                    DesktopController.setSurface(m.widthPixels.toFloat(), m.heightPixels.toFloat())
                    onDispose { }
                }
                DesktopScreen(displayId = Display.DEFAULT_DISPLAY, external = false)
                SmallFloatingActionButton(
                    onClick = { DesktopController.reset(); preview = false },
                    modifier = Modifier.align(Alignment.TopEnd).padding(12.dp),
                ) { Icon(Icons.Filled.Close, "Exit preview") }
            }
            else -> LandingScreen(onPreview = { preview = true }, onConnect = { openCast(activity) })
        }
    }
}

private fun openCast(context: Context) {
    val intents = listOf(
        Intent("android.settings.CAST_SETTINGS"),
        Intent("android.settings.WIFI_DISPLAY_SETTINGS"),
        Intent(android.provider.Settings.ACTION_DISPLAY_SETTINGS),
    )
    for (i in intents) {
        if (runCatching { context.startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); true }.getOrDefault(false)) return
    }
    Toast.makeText(context, "Open Settings → Connected devices to cast", Toast.LENGTH_LONG).show()
}

/** Tracks the first presentation-capable external display, updating live as it connects. */
@Composable
private fun rememberExternalDisplay(): androidx.compose.runtime.State<Display?> {
    val context = LocalContext.current
    val state = remember { mutableStateOf<Display?>(null) }
    DisposableEffect(Unit) {
        val dm = context.getSystemService(Context.DISPLAY_SERVICE) as DisplayManager
        fun pick() {
            state.value = dm.getDisplays(DisplayManager.DISPLAY_CATEGORY_PRESENTATION).firstOrNull()
        }
        pick()
        val listener = object : DisplayManager.DisplayListener {
            override fun onDisplayAdded(displayId: Int) = pick()
            override fun onDisplayRemoved(displayId: Int) = pick()
            override fun onDisplayChanged(displayId: Int) = pick()
        }
        dm.registerDisplayListener(listener, Handler(Looper.getMainLooper()))
        onDispose { dm.unregisterDisplayListener(listener) }
    }
    return state
}
