package com.experience.desktop

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue

/** The built-in desktop panels (always true, resizable windows — no system privilege needed). */
enum class PanelType(val title: String) {
    ABOUT("About this device"),
    FILES("Files"),
    BROWSER("Browser"),
    NOTES("Notes"),
    LAUNCHPAD("Apps"),
}

/** A freeform desktop window. Position/size are in dp (Compose layout units). */
class DeskWindow(val type: PanelType, x: Float, y: Float, w: Float, h: Float) {
    var x by mutableFloatStateOf(x)
    var y by mutableFloatStateOf(y)
    var w by mutableFloatStateOf(w)
    var h by mutableFloatStateOf(h)
    var z by mutableIntStateOf(0)
    var minimized by mutableStateOf(false)
    var maximized by mutableStateOf(false)
    // saved bounds for restore-from-maximized
    var rx = x; var ry = y; var rw = w; var rh = h
    val id: Long = next++

    companion object {
        private var next = 1L
    }
}
