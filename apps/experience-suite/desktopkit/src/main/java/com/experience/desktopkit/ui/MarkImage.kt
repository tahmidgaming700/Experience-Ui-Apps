package com.experience.desktopkit.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.experience.desktopkit.logic.ExperienceMark

/** The Experience mark, drawn from [ExperienceMark] geometry (no image resource). */
@Composable
fun MarkImage(modifier: Modifier = Modifier, size: Dp = 72.dp) {
    Canvas(modifier.size(size).semantics { contentDescription = "Experience mark" }) {
        // The shapes reach beyond the nominal box (cell + radius = 0.48, squircle corners more):
        // fit the whole cluster inside the canvas.
        val box = this.size.minDimension / (2 * (ExperienceMark.CELL + ExperienceMark.RADIUS * ExperienceMark.MAX_FACTOR))
        val cx = this.size.width / 2.0
        val cy = this.size.height / 2.0
        for (blob in ExperienceMark.BLOBS) {
            val pts = ExperienceMark.outline(blob, cx, cy, box.toDouble())
            val path = Path().apply {
                moveTo(pts[0], pts[1])
                var i = 2
                while (i < pts.size) { lineTo(pts[i], pts[i + 1]); i += 2 }
                close()
            }
            drawPath(path, Color(blob.argb))
        }
    }
}
