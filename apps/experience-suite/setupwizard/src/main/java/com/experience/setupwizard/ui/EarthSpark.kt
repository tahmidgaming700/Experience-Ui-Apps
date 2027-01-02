package com.experience.setupwizard.ui

import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.size
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/**
 * The EarthOS Intelligence spark: a four-point star with concave sides, lit with the
 * EarthOS brand gradient (primary -> tertiary) and a soft bloom, breathing gently. It is
 * an original mark — NOT any third-party assistant logo. Used as the hero of the welcome
 * and finish screens, and anywhere the "Intelligence" identity is shown.
 */
@Composable
fun EarthSpark(modifier: Modifier = Modifier, size: Dp = 120.dp) {
    val primary = MaterialTheme.colorScheme.primary
    val tertiary = MaterialTheme.colorScheme.tertiary
    val pulse by rememberInfiniteTransition(label = "spark").animateFloat(
        initialValue = 0.92f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(2600), RepeatMode.Reverse),
        label = "pulse",
    )
    Canvas(modifier.size(size)) {
        val cx = this.size.width / 2f
        val cy = this.size.height / 2f
        val outer = minOf(cx, cy) * 0.94f * pulse
        val inner = outer * 0.34f

        // Ambient bloom behind the star, so the spark reads as a light source.
        drawCircle(
            brush = Brush.radialGradient(
                colors = listOf(primary.copy(alpha = 0.40f), tertiary.copy(alpha = 0.16f), Color.Transparent),
                center = Offset(cx, cy),
                radius = minOf(cx, cy),
            ),
            radius = minOf(cx, cy),
            center = Offset(cx, cy),
        )

        val star = fourPointStar(cx, cy, outer, inner)
        drawPath(
            path = star,
            brush = Brush.linearGradient(
                colors = listOf(primary, tertiary),
                start = Offset(cx - outer, cy - outer),
                end = Offset(cx + outer, cy + outer),
            ),
        )
        // A bright core where the arms meet.
        drawCircle(
            brush = Brush.radialGradient(
                colors = listOf(Color.White.copy(alpha = 0.85f), Color.White.copy(alpha = 0f)),
                center = Offset(cx, cy),
                radius = inner * 1.6f,
            ),
            radius = inner * 1.6f,
            center = Offset(cx, cy),
        )
    }
}

/** An eight-vertex path: four sharp outer tips (up/right/down/left) with concave inner points. */
private fun fourPointStar(cx: Float, cy: Float, outer: Float, inner: Float): Path {
    val path = Path()
    val step = PI / 4.0 // 45 degrees; alternate outer/inner around eight vertices
    for (i in 0 until 8) {
        val radius = if (i % 2 == 0) outer else inner
        val angle = -PI / 2.0 + step * i // start at the top tip
        val x = cx + (radius * cos(angle)).toFloat()
        val y = cy + (radius * sin(angle)).toFloat()
        if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
    }
    path.close()
    return path
}
