package com.experience.design.theme

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearOutSlowInEasing
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.border
import androidx.compose.foundation.background
import androidx.compose.foundation.interaction.InteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.draw.BlurredEdgeTreatment
import androidx.compose.ui.draw.blur
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.layout.layout
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/**
 * The Altura glass surface (EarthOS's flat layered translucency; second generation,
 * EarthOS 1.0.3 — see docs/design/altura-design.md).
 *
 * Android 11 has no window-level blur for apps (RenderEffect arrives in 12), so the
 * glass is built from what every supported API level can draw, in the order light
 * passes through a real pane: a translucent body that is denser where light enters, a
 * specular band along the top edge, a glint in the top-left corner, refracted light
 * pooling along the bottom edge, and a rim that is bright top-left and catches the light
 * again bottom-right. Over [AmbientBackdrop] or a wallpaper this reads as clear,
 * refractive glass; on a flat surface it degrades to a clean tonal card.
 *
 * EarthOS 2.0 (Android 12+) adds real blur where the platform allows it (see
 * [ExperienceBlur]): the ambient blooms are diffused with RenderEffect, and dialogs,
 * sheets and the launcher drawer blur what is behind their window
 * ([rememberDialogBlurBehind], [rememberWindowBackgroundBlur]). The drawn glass above is
 * unchanged and stays the fallback: Android 11, battery saver, reduce transparency, or
 * cross-window blur unsupported/disabled.
 */
object Glass {
    /** Fill opacity of a glass panel over its backdrop. */
    const val FILL_ALPHA = 0.52f
    /** Fill opacity for bars that float over wallpaper (dock, drawer chrome). */
    const val BAR_ALPHA = 0.26f
    const val BORDER_ALPHA_LIGHT = 0.90f
    const val BORDER_ALPHA_DARK = 0.30f
}

private fun isLight(c: Color) = c.luminance() > 0.5f

private fun white(alpha: Float) = Color.White.copy(alpha = alpha.coerceIn(0f, 1f))

/** The light passing through a glass body; draws inside the current clip. */
private fun DrawScope.glassBody(tint: Color, alpha: Float, sheen: Float, top: Boolean = true, bottom: Boolean = true) {
    drawRect(
        Brush.verticalGradient(
            listOf(
                tint.copy(alpha = (alpha + if (top) 0.10f else 0f).coerceIn(0f, 1f)),
                tint.copy(alpha = (alpha - if (bottom) 0.06f else 0f).coerceIn(0f, 1f)),
            ),
        ),
    )
    if (sheen <= 0f) return
    if (top) {
        // specular band: light entering along the top edge
        val band = minOf(size.height * 0.5f, 56.dp.toPx())
        drawRect(Brush.verticalGradient(listOf(white(sheen), Color.Transparent), startY = 0f, endY = band), size = Size(size.width, band))
        // glint in the top-left corner
        drawRect(
            Brush.radialGradient(
                listOf(white(sheen * 0.85f), Color.Transparent),
                center = Offset(size.width * 0.10f, 0f), radius = size.width * 0.55f,
            ),
        )
    }
    if (bottom) {
        // refracted light pooling along the bottom edge
        val pool = minOf(size.height * 0.35f, 26.dp.toPx())
        drawRect(
            Brush.verticalGradient(listOf(Color.Transparent, white(sheen * 0.32f)), startY = size.height - pool, endY = size.height),
            topLeft = Offset(0f, size.height - pool), size = Size(size.width, pool),
        )
    }
}

/** Rim light: bright where light enters (top-left), faint along the sides, caught again bottom-right. */
private fun rimBrush(rim: Float) = Brush.linearGradient(
    0f to white(rim),
    0.32f to white(rim * 0.30f),
    0.68f to white(rim * 0.14f),
    1f to white(rim * 0.62f),
    start = Offset.Zero,
    end = Offset.Infinite,
)

/**
 * Draws a glass panel: [tint] at [alpha] with specular light, a rim and a soft shadow.
 * Apply before padding/content modifiers; it clips to [shape].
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
    val rim = borderAlpha ?: if (light) Glass.BORDER_ALPHA_LIGHT else Glass.BORDER_ALPHA_DARK
    // A shadow shows through a translucent body as a grey veil, so keep it shallow and soft.
    val depth = if (elevation > 6.dp) 6.dp else elevation
    return this
        .shadow(depth, shape, ambientColor = Color.Black.copy(alpha = 0.10f), spotColor = Color.Black.copy(alpha = 0.16f))
        .clip(shape)
        .drawWithContent {
            glassBody(tint, alpha, if (light) sheen else sheen * 0.55f)
            drawContent()
        }
        .border(1.dp, rimBrush(rim), shape)
}

/**
 * One segment of a grouped glass card (One UI lists: a single rounded pane with fine
 * inset separators). Rows [index] of [count] stacked without gaps share one continuous
 * body and rim; a hairline separator starts at [dividerInset].
 */
fun Modifier.glassSegment(
    index: Int,
    count: Int,
    tint: Color,
    divider: Color,
    alpha: Float = Glass.FILL_ALPHA,
    dividerInset: Dp = 20.dp,
    sheen: Float = 0.18f,
): Modifier {
    val first = index <= 0
    val last = index >= count - 1
    val light = isLight(tint)
    val rim = if (light) Glass.BORDER_ALPHA_LIGHT else Glass.BORDER_ALPHA_DARK
    return this
        .clip(ExperienceShape.grouped(index, count))
        .drawWithContent {
            glassBody(tint, alpha, if (light) sheen else sheen * 0.55f, top = first, bottom = last)
            drawContent()
            val sw = 1.dp.toPx()
            val r = ExperienceShape.GROUP_RADIUS.toPx()
            // The rim of the whole card: a rounded outline that runs past this segment's
            // open sides (outside the clip), so only the card's outer edge is lit.
            val top = if (first) sw / 2 else -2 * r
            val bottom = if (last) size.height - sw / 2 else size.height + 2 * r
            drawRoundRect(
                brush = if (first) Brush.verticalGradient(listOf(white(rim), white(rim * 0.30f))) else Brush.verticalGradient(listOf(white(rim * 0.30f), white(rim * if (last) 0.55f else 0.30f))),
                topLeft = Offset(sw / 2, top),
                size = Size(size.width - sw, bottom - top),
                cornerRadius = CornerRadius(r, r),
                style = Stroke(sw),
            )
            if (!last) {
                drawLine(divider, Offset(dividerInset.toPx(), size.height - sw / 2), Offset(size.width - 20.dp.toPx(), size.height - sw / 2), sw)
            }
        }
}

/** Liquid response to touch: the element gives slightly under the finger and springs back. */
fun Modifier.liquidPress(interactionSource: InteractionSource, pressedScale: Float = 0.965f): Modifier = composed {
    val pressed by interactionSource.collectIsPressedAsState()
    val scale by animateFloatAsState(if (pressed) pressedScale else 1f, ExperienceMotion.fastSpatial(), label = "liquidPress")
    graphicsLayer { scaleX = scale; scaleY = scale }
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
 * Ambient screen backdrop: three large colour blooms (primary, tertiary, secondary) on
 * the theme surface, so glass panels have light and colour to refract. The blooms drift
 * into place when the screen opens and then rest (no continuous animation, so an idle
 * screen draws no frames). Dark theme: deep, saturated blooms on near-black, in the
 * manner of One UI's dark mode. Place it as the first child of a full-size Box.
 */
@Composable
fun AmbientBackdrop(modifier: Modifier = Modifier, flat: Boolean = false) {
    // Updater variant: one near-black fill, no bloom gradients, so the only luminous
    // element on the screen is the hero sphere. Every other screen keeps the default
    // (flat = false) path below, byte-for-byte unchanged.
    if (flat) {
        Box(modifier.fillMaxSize().background(Color(0xFF070708)))
        return
    }
    val cs = MaterialTheme.colorScheme
    val dark = cs.surface.luminance() < 0.5f
    val drift = remember { Animatable(0f) }
    LaunchedEffect(Unit) { drift.animateTo(1f, tween(2400, easing = LinearOutSlowInEasing)) }
    // Android 12+: diffuse the blooms through a real blur (RenderEffect). The blurred layer
    // is cached by the renderer while the backdrop rests, so an idle screen costs nothing
    // extra. Diffusion spreads the colour, so the blooms start a little denser. Android 11 /
    // battery saver / reduce transparency: the drawn gradients exactly as in 1.x.
    val diffuse = LocalExperienceBlur.current.content
    val gain = if (diffuse) (if (dark) 1.12f else 1.35f) else 1f
    val base = if (dark) lerp(cs.surface, Color.Black, 0.60f) else lerp(cs.surface, cs.primaryContainer, 0.22f)
    val a = if (dark) cs.primaryContainer.copy(alpha = 0.85f * gain) else cs.primary.copy(alpha = 0.30f * gain)
    val b = if (dark) cs.tertiaryContainer.copy(alpha = 0.72f * gain) else cs.tertiary.copy(alpha = 0.26f * gain)
    val c = if (dark) cs.secondaryContainer.copy(alpha = 0.60f * gain) else cs.secondary.copy(alpha = 0.20f * gain)
    // The blooms over a w x h area whose top-left is at (ox, oy) of the draw scope, at drift
    // position t (0 = start, 1 = resting).
    fun DrawScope.blooms(ox: Float, oy: Float, w: Float, h: Float, t: Float = drift.value) {
        val m = maxOf(w, h)
        fun bloom(col: Color, x: Float, y: Float, r: Float) = drawRect(
            Brush.radialGradient(
                0f to col, 0.45f to col.copy(alpha = col.alpha * 0.48f), 1f to Color.Transparent,
                center = Offset(ox + x, oy + y), radius = r,
            ),
        )
        bloom(a, w * (-0.06f + 0.12f * t), h * (-0.04f + 0.08f * t), m * 0.62f)
        bloom(b, w * (1.12f - 0.12f * t), h * (0.28f + 0.08f * t), m * 0.52f)
        bloom(c, w * (0.10f + 0.14f * t), h * (1.08f - 0.10f * t), m * 0.58f)
    }
    if (!diffuse) {
        Box(
            modifier
                .fillMaxSize()
                .background(base)
                .drawBehind { blooms(0f, 0f, size.width, size.height) },
        )
        return
    }
    // The blurred layer overhangs the screen by [margin] on every side, so the blur never
    // samples past its edge (no light rim at the screen edges); the overhang is clipped.
    // Its content is static (the blooms at rest), so the renderer blurs it once and reuses
    // the result: the drift-in is only a translation of the already-blurred layer (a layer
    // property, read in graphicsLayer's block), never a re-blur on every frame of the screen
    // transition.
    val margin = ExperienceBlur.BACKDROP_RADIUS * 1.5f
    Box(modifier.fillMaxSize().background(base).clipToBounds()) {
        Box(
            Modifier
                .layout { measurable, constraints ->
                    val px = margin.roundToPx()
                    val w = constraints.maxWidth
                    val h = constraints.maxHeight
                    val p = measurable.measure(Constraints.fixed(w + 2 * px, h + 2 * px))
                    layout(w, h) { p.place(-px, -px) }
                }
                .graphicsLayer {
                    val settle = 1f - drift.value
                    translationX = -DRIFT_SHIFT.toPx() * settle
                    translationY = -DRIFT_SHIFT.toPx() * settle
                }
                .blur(ExperienceBlur.BACKDROP_RADIUS, BlurredEdgeTreatment.Rectangle)
                .drawBehind {
                    val px = margin.toPx()
                    blooms(px, px, size.width - 2 * px, size.height - 2 * px, t = 1f)
                },
        )
    }
}

/** How far the diffused (blurred) backdrop settles into place when a screen opens; well inside
 *  the blurred layer's overhang, so the screen edges stay covered. */
private val DRIFT_SHIFT = 24.dp
