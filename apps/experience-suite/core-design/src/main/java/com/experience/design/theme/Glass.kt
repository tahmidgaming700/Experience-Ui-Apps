package com.experience.design.theme

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/**
 * Experience "Liquid Glass" material.
 *
 * Android 11 has no window-level blur for apps (RenderEffect arrives in 12), so the
 * glass is built from what every supported API level can draw: a translucent tinted
 * fill, a diagonal specular sheen, a hairline highlight border and a soft shadow.
 * Over the ambient backdrop (see [AmbientBackdrop]) or a wallpaper the result reads
 * as frosted, refractive glass; on a flat surface it degrades to a clean tonal card.
 */
object Glass {
    /** Fill opacity of a glass panel over its backdrop. */
    const val FILL_ALPHA = 0.62f
    /** Fill opacity for bars that float over wallpaper (dock, drawer chrome). */
    const val BAR_ALPHA = 0.30f
    const val BORDER_ALPHA_LIGHT = 0.70f
    const val BORDER_ALPHA_DARK = 0.16f
}

private fun isLight(c: Color) = c.luminance() > 0.5f

/**
 * Draws a glass panel: [tint] at [alpha], a specular sheen, a hairline border and a
 * shadow. Apply before padding/content modifiers; it clips to [shape].
 */
fun Modifier.glass(
    shape: Shape,
    tint: Color,
    alpha: Float = Glass.FILL_ALPHA,
    elevation: Dp = 8.dp,
    borderAlpha: Float? = null,
    sheen: Float = 0.22f,
): Modifier {
    val light = isLight(tint)
    val border = borderAlpha ?: if (light) Glass.BORDER_ALPHA_LIGHT else Glass.BORDER_ALPHA_DARK
    val highlight = Color.White
    return this
        .shadow(elevation, shape, ambientColor = Color.Black.copy(alpha = 0.18f), spotColor = Color.Black.copy(alpha = 0.22f))
        .clip(shape)
        .background(tint.copy(alpha = alpha), shape)
        .drawWithContent {
            // specular sheen: a soft diagonal highlight fading out toward the bottom-right
            drawRect(
                Brush.linearGradient(
                    0f to highlight.copy(alpha = sheen),
                    0.45f to highlight.copy(alpha = sheen * 0.25f),
                    1f to Color.Transparent,
                    start = Offset.Zero,
                    end = Offset(size.width, size.height),
                ),
            )
            drawContent()
        }
        .border(
            1.dp,
            Brush.verticalGradient(listOf(highlight.copy(alpha = border), highlight.copy(alpha = border * 0.35f))),
            shape,
        )
}

/** A glass panel using the theme surface as tint. */
@Composable
fun GlassSurface(
    modifier: Modifier = Modifier,
    shape: Shape = MaterialTheme.shapes.large,
    tint: Color = MaterialTheme.colorScheme.surface,
    alpha: Float = Glass.FILL_ALPHA,
    elevation: Dp = 8.dp,
    content: @Composable BoxScope.() -> Unit,
) {
    Box(modifier.glass(shape, tint, alpha, elevation), content = content)
}

/**
 * One UI-style ambient screen backdrop: the theme surface with two very soft colour
 * blooms (primary and tertiary) so glass panels have depth to refract. Place it as the
 * first child of a full-size Box, behind the content.
 */
@Composable
fun AmbientBackdrop(modifier: Modifier = Modifier) {
    val cs = MaterialTheme.colorScheme
    Box(
        modifier
            .fillMaxSize()
            .background(cs.surface)
            .background(
                Brush.radialGradient(
                    listOf(cs.primary.copy(alpha = 0.16f), Color.Transparent),
                    center = Offset(0.12f, 0.08f), radius = 1400f,
                ),
            )
            .background(
                Brush.radialGradient(
                    listOf(cs.tertiary.copy(alpha = 0.12f), Color.Transparent),
                    center = Offset(2200f, 2600f), radius = 1600f,
                ),
            ),
    )
}
