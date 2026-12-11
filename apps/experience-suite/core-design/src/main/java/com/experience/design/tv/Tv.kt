package com.experience.design.tv

import android.app.UiModeManager
import android.content.Context
import android.content.pm.PackageManager
import android.content.res.Configuration
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.IndicationNodeFactory
import androidx.compose.foundation.border
import androidx.compose.foundation.interaction.FocusInteraction
import androidx.compose.foundation.interaction.InteractionSource
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.drawscope.ContentDrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.node.DelegatableNode
import androidx.compose.ui.node.DrawModifierNode
import androidx.compose.ui.node.invalidateDraw
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

/**
 * Android TV (10-foot UI) support shared by every Experience app.
 *
 * Everything here is a no-op unless the app runs on a television, so phone and tablet
 * behaviour is unchanged. On TV: visible focus (ring, glow, slight scale), overscan-safe
 * margins, first-item focus and a MENU-key alternative to long-press.
 */
object Tv {
    /** Overscan safe area of the 960x540dp TV canvas (5% / 5%). */
    val SafeHorizontal: Dp = 48.dp
    val SafeVertical: Dp = 27.dp

    /** True on Android TV: leanback feature or a television UI mode. */
    fun isTv(context: Context): Boolean {
        val ui = (context.getSystemService(Context.UI_MODE_SERVICE) as? UiModeManager)?.currentModeType
        if (ui == Configuration.UI_MODE_TYPE_TELEVISION) return true
        if ((context.resources.configuration.uiMode and Configuration.UI_MODE_TYPE_MASK) == Configuration.UI_MODE_TYPE_TELEVISION) return true
        return runCatching { context.packageManager.hasSystemFeature(PackageManager.FEATURE_LEANBACK) }.getOrDefault(false)
    }
}

/** Whether the current composition runs on a TV. Provided by ExperienceTheme. */
val LocalIsTv = staticCompositionLocalOf { false }

@Composable
fun rememberIsTv(): Boolean {
    val context = LocalContext.current
    val uiMode = LocalConfiguration.current.uiMode
    return remember(context, uiMode) { Tv.isTv(context) }
}

/** Overscan-safe padding on TV (48dp sides, 27dp top/bottom); nothing elsewhere. */
fun Modifier.tvSafeArea(): Modifier = composed {
    if (LocalIsTv.current) padding(horizontal = Tv.SafeHorizontal, vertical = Tv.SafeVertical) else this
}

/** Safe-area padding values for lazy lists (contentPadding). Zero off TV. */
@Composable
fun tvSafePadding(): PaddingValues =
    if (LocalIsTv.current) PaddingValues(horizontal = Tv.SafeHorizontal, vertical = Tv.SafeVertical) else PaddingValues(0.dp)

/**
 * Focus decoration for a focusable element on TV: a 2dp 60%-white ring, an accent glow
 * and a gentle [scale]. Place it before (outside) the clickable/focusable modifier; it
 * reacts when that element or any child has focus. Draws nothing off TV.
 */
fun Modifier.tvFocusRing(shape: Shape = RoundedCornerShape(26.dp), scale: Float = 1.05f): Modifier = composed {
    if (!LocalIsTv.current) return@composed this
    var focused by remember { mutableStateOf(false) }
    val s by animateFloatAsState(if (focused) scale else 1f, label = "tvFocusScale")
    val accent = MaterialTheme.colorScheme.primary
    this
        .onFocusChanged { focused = it.hasFocus }
        .graphicsLayer { scaleX = s; scaleY = s }
        .then(
            if (focused) Modifier
                .shadow(18.dp, shape, clip = false, ambientColor = accent, spotColor = accent)
                .border(2.dp, Color.White.copy(alpha = 0.6f), shape)
            else Modifier,
        )
}

/**
 * Requests focus for this element once it is first composed, on TV only, so every
 * screen opens with something focused for the D-pad. Place before the focusable.
 */
fun Modifier.initialFocus(enabled: Boolean = true): Modifier = composed {
    val tv = LocalIsTv.current
    val requester = remember { FocusRequester() }
    if (tv && enabled) {
        LaunchedEffect(requester) {
            // The node may not be attached in the very first frame: retry briefly.
            repeat(5) {
                if (runCatching { requester.requestFocus() }.isSuccess) return@LaunchedEffect
                kotlinx.coroutines.delay(50)
            }
        }
    }
    focusRequester(requester)
}

/**
 * Runs [action] when the remote's MENU key is pressed while this element (or a child)
 * is focused: the D-pad alternative to a long-press. Place before the clickable. TV only.
 */
fun Modifier.onMenuKey(action: () -> Unit): Modifier = composed {
    if (!LocalIsTv.current) return@composed this
    onKeyEvent {
        if (it.key == Key.Menu && it.type == KeyEventType.KeyUp) { action(); true } else false
    }
}

/**
 * The indication used by every plain `Modifier.clickable` inside ExperienceTheme on a
 * TV: an accent veil and a light ring while focused (Material's default focus state is
 * a 10% overlay, too faint at ten feet), and a press veil.
 */
internal class TvFocusIndication(private val accent: Color) : IndicationNodeFactory {
    override fun create(interactionSource: InteractionSource): DelegatableNode = Node(interactionSource, accent)
    override fun equals(other: Any?) = other is TvFocusIndication && other.accent == accent
    override fun hashCode() = accent.hashCode()

    private class Node(private val source: InteractionSource, private val accent: Color) : Modifier.Node(), DrawModifierNode {
        private var focused = false
        override fun onAttach() {
            coroutineScope.launch {
                var count = 0
                source.interactions.collect { i ->
                    when (i) {
                        is FocusInteraction.Focus -> count++
                        is FocusInteraction.Unfocus -> count--
                    }
                    val f = count > 0
                    if (f != focused) { focused = f; invalidateDraw() }
                }
            }
        }

        override fun ContentDrawScope.draw() {
            drawContent()
            if (!focused) return
            val r = minOf(size.minDimension / 2f, 18.dp.toPx())
            drawRoundRect(accent.copy(alpha = 0.22f), cornerRadius = CornerRadius(r))
            val w = 2.dp.toPx()
            drawRoundRect(
                Color.White.copy(alpha = 0.75f),
                topLeft = Offset(w / 2, w / 2),
                size = Size(size.width - w, size.height - w),
                cornerRadius = CornerRadius(r),
                style = Stroke(w),
            )
        }
    }
}
