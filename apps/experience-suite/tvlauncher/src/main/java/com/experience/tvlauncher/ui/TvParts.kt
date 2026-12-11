@file:OptIn(ExperimentalTvMaterial3Api::class)

package com.experience.tvlauncher.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.tv.material3.Border
import androidx.tv.material3.ClickableSurfaceDefaults
import androidx.tv.material3.ExperimentalTvMaterial3Api
import androidx.tv.material3.Glow
import androidx.tv.material3.Surface

/** Colours of the TV home (always dark: a bright home screen glares in a dim room). */
object TvHomeColors {
    val Base = Color(0xFF0B0D1A)
    val GlassFill = Color.White.copy(alpha = 0.08f)
    val GlassFocused = Color.White.copy(alpha = 0.92f)
    val OnGlass = Color.White.copy(alpha = 0.92f)
    val OnGlassMuted = Color.White.copy(alpha = 0.62f)
    val OnFocused = Color(0xFF101223)
    val Ring = Color.White.copy(alpha = 0.6f)
}

/** Static ambient Liquid Glass backdrop: two soft colour blooms over a deep base. */
@Composable
fun TvBackdrop(modifier: Modifier = Modifier) {
    val cs = MaterialTheme.colorScheme
    Box(
        modifier
            .fillMaxSize()
            .background(TvHomeColors.Base)
            .drawWithContent {
                drawRect(
                    Brush.radialGradient(
                        listOf(cs.primary.copy(alpha = 0.42f), Color.Transparent),
                        center = Offset(size.width * 0.12f, size.height * 0.05f), radius = size.width * 0.55f,
                    ),
                )
                drawRect(
                    Brush.radialGradient(
                        listOf(cs.tertiary.copy(alpha = 0.30f), Color.Transparent),
                        center = Offset(size.width * 0.92f, size.height * 0.95f), radius = size.width * 0.5f,
                    ),
                )
                drawRect(
                    Brush.linearGradient(
                        0f to Color.White.copy(alpha = 0.05f), 0.5f to Color.Transparent,
                        start = Offset.Zero, end = Offset(size.width * 0.6f, size.height),
                    ),
                )
                drawContent()
            },
    )
}

/**
 * A focusable glass surface with the Experience TV focus treatment: [focusedScale],
 * an accent glow and a light ring. Long-press of the centre key calls [onLongClick].
 */
@Composable
fun GlassSurface(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    onLongClick: (() -> Unit)? = null,
    shape: Shape = RoundedCornerShape(16.dp),
    focusedScale: Float = 1.1f,
    container: Color = TvHomeColors.GlassFill,
    focusedContainer: Color = TvHomeColors.GlassFocused,
    focusedContent: Color = TvHomeColors.OnFocused,
    content: @Composable BoxScope.() -> Unit,
) {
    val accent = MaterialTheme.colorScheme.primary
    Surface(
        onClick = onClick,
        onLongClick = onLongClick,
        modifier = modifier,
        shape = ClickableSurfaceDefaults.shape(shape),
        colors = ClickableSurfaceDefaults.colors(
            containerColor = container,
            contentColor = TvHomeColors.OnGlass,
            focusedContainerColor = focusedContainer,
            focusedContentColor = focusedContent,
            pressedContainerColor = focusedContainer,
            pressedContentColor = focusedContent,
        ),
        scale = ClickableSurfaceDefaults.scale(focusedScale = focusedScale),
        border = ClickableSurfaceDefaults.border(
            border = Border(BorderStroke(1.dp, Color.White.copy(alpha = 0.14f)), shape = shape),
            focusedBorder = Border(BorderStroke(2.dp, TvHomeColors.Ring), shape = shape),
        ),
        glow = ClickableSurfaceDefaults.glow(focusedGlow = Glow(accent.copy(alpha = 0.8f), 20.dp)),
        content = content,
    )
}

/** Round glass icon button for the top bar. */
@Composable
fun TopBarButton(icon: ImageVector, description: String, onClick: () -> Unit, modifier: Modifier = Modifier, badge: Int = 0) {
    Box(modifier) {
        GlassSurface(onClick = onClick, shape = CircleShape, modifier = Modifier.size(44.dp)) {
            Icon(icon, contentDescription = description, modifier = Modifier.align(Alignment.Center).size(22.dp), tint = androidx.tv.material3.LocalContentColor.current)
        }
        if (badge > 0) {
            Box(
                Modifier.align(Alignment.TopEnd).size(22.dp).background(MaterialTheme.colorScheme.primary, CircleShape),
                contentAlignment = Alignment.Center,
            ) {
                Text(if (badge > 9) "9+" else "$badge", color = MaterialTheme.colorScheme.onPrimary, style = MaterialTheme.typography.labelSmall)
            }
        }
    }
}

/** A full-width glass row inside a side panel. */
@Composable
fun SheetRow(
    title: String,
    modifier: Modifier = Modifier,
    summary: String? = null,
    icon: ImageVector? = null,
    trailing: String? = null,
    onLongClick: (() -> Unit)? = null,
    onClick: () -> Unit,
) {
    GlassSurface(onClick = onClick, onLongClick = onLongClick, focusedScale = 1.03f, modifier = modifier.fillMaxWidth(), shape = RoundedCornerShape(18.dp)) {
        val color = androidx.tv.material3.LocalContentColor.current
        Row(Modifier.padding(horizontal = 18.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            if (icon != null) {
                Icon(icon, null, tint = color, modifier = Modifier.size(24.dp))
                Box(Modifier.width(14.dp))
            }
            Column(Modifier.weight(1f)) {
                Text(title, color = color, style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                if (summary != null) {
                    Text(summary, color = color.copy(alpha = 0.72f), style = MaterialTheme.typography.bodyMedium, maxLines = 3, overflow = TextOverflow.Ellipsis)
                }
            }
            if (trailing != null) Text(trailing, color = color.copy(alpha = 0.8f), style = MaterialTheme.typography.labelLarge, modifier = Modifier.padding(start = 12.dp))
        }
    }
}

/** Card face for an app without a banner: icon and label on a tinted glass tile. */
@Composable
fun FallbackTile(icon: ImageBitmap?, label: String, iconSize: Dp, showLabel: Boolean) {
    val cs = MaterialTheme.colorScheme
    Box(
        Modifier
            .fillMaxSize()
            .background(Brush.linearGradient(listOf(cs.primary.copy(alpha = 0.38f), cs.tertiary.copy(alpha = 0.22f)))),
        contentAlignment = Alignment.Center,
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center, modifier = Modifier.padding(8.dp)) {
            if (icon != null) Image(icon, contentDescription = null, modifier = Modifier.size(iconSize), contentScale = ContentScale.Fit)
            if (showLabel) {
                Text(
                    label, color = Color.White, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.Medium,
                    maxLines = 1, overflow = TextOverflow.Ellipsis, textAlign = TextAlign.Center,
                    modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
                )
            }
        }
    }
}

/** Height of a row header plus spacing; used to keep rows aligned. */
val RowHeaderHeight = 30.dp

@Composable
fun RowHeader(text: String, modifier: Modifier = Modifier) {
    Text(
        text,
        style = MaterialTheme.typography.titleLarge,
        color = TvHomeColors.OnGlass,
        modifier = modifier.height(RowHeaderHeight),
    )
}
