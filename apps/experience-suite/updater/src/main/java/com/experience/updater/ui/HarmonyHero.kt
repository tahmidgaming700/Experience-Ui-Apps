package com.experience.updater.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp

/**
 * A HarmonyOS-style "Software update" hero: a soft sphere backdrop, the current OS
 * wordmark with a short accent underline, a status line, and (while downloading) a
 * big progress ring. All drawing is original — no third-party logo or wordmark.
 */
@Composable
fun UpdateHero(
    name: String,
    accent: String,
    versionLine: String,
    status: String,
    statusEmphasis: Boolean = false,
    ringFraction: Float? = null,
    ringCenter: String? = null,
) {
    SphereBackdrop(
        Modifier
            .fillMaxWidth()
            .heightIn(min = 380.dp)
            .clip(RoundedCornerShape(28.dp)),
    ) {
        Column(
            Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 36.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            if (ringFraction != null || ringCenter != null) {
                ProgressRing(ringFraction, Modifier.size(188.dp)) {
                    Text(
                        ringCenter ?: "",
                        style = MaterialTheme.typography.displaySmall,
                        fontWeight = FontWeight.Medium,
                    )
                }
                Spacer(Modifier.height(28.dp))
            }
            OsWordmark(name, accent)
            Spacer(Modifier.height(16.dp))
            Text(
                versionLine,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
            )
            Spacer(Modifier.height(10.dp))
            Text(
                status,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = if (statusEmphasis) FontWeight.SemiBold else FontWeight.Normal,
                color = if (statusEmphasis) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface,
                textAlign = TextAlign.Center,
            )
        }
    }
}

/** The OS name with the [accent] token (e.g. "OS") carrying a short rounded underline. */
@Composable
fun OsWordmark(name: String, accent: String) {
    val base = if (name.endsWith(accent)) name.dropLast(accent.length) else name
    val acc = if (name.endsWith(accent)) accent else ""
    val accentColor = MaterialTheme.colorScheme.primary
    val style = MaterialTheme.typography.displayMedium.copy(fontWeight = FontWeight.SemiBold)
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(base, modifier = Modifier.alignByBaseline(), style = style)
        if (acc.isNotEmpty()) {
            Text(
                acc,
                modifier = Modifier.alignByBaseline().drawBehind {
                    val h = 5.dp.toPx()
                    val y = size.height - h
                    drawRoundRect(
                        color = accentColor,
                        topLeft = Offset(0f, y),
                        size = Size(size.width, h),
                        cornerRadius = CornerRadius(h / 2, h / 2),
                    )
                },
                style = style,
            )
        }
    }
}

/** A ring: full faint track, plus a primary arc for [fraction] (null = no arc, just the track). */
@Composable
fun ProgressRing(fraction: Float?, modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    val color = MaterialTheme.colorScheme.primary
    val track = color.copy(alpha = 0.18f)
    Box(modifier, contentAlignment = Alignment.Center) {
        Canvas(Modifier.size(188.dp)) {
            val stroke = 12.dp.toPx()
            val d = size.minDimension - stroke
            val topLeft = Offset((size.width - d) / 2f, (size.height - d) / 2f)
            val arcSize = Size(d, d)
            drawArc(track, -90f, 360f, false, topLeft, arcSize, style = Stroke(stroke, cap = StrokeCap.Round))
            if (fraction != null) {
                drawArc(color, -90f, 360f * fraction.coerceIn(0f, 1f), false, topLeft, arcSize, style = Stroke(stroke, cap = StrokeCap.Round))
            }
        }
        content()
    }
}

/** A dark panel with a soft off-centre sphere glow, drawn from the theme colours. */
@Composable
fun SphereBackdrop(modifier: Modifier = Modifier, content: @Composable BoxScope.() -> Unit) {
    val cs = MaterialTheme.colorScheme
    val base = cs.surface
    val tint = cs.primary
    Box(
        modifier.drawBehind {
            drawRect(Brush.verticalGradient(listOf(base, cs.surfaceVariant.copy(alpha = 0.35f))))
            val c1 = Offset(size.width * 0.78f, size.height * 0.26f)
            val r1 = size.minDimension * 0.62f
            drawCircle(
                Brush.radialGradient(listOf(tint.copy(alpha = 0.22f), Color.Transparent), center = c1, radius = r1),
                radius = r1, center = c1,
            )
            val c2 = Offset(size.width * 0.2f, size.height * 0.85f)
            val r2 = size.minDimension * 0.5f
            drawCircle(
                Brush.radialGradient(listOf(tint.copy(alpha = 0.12f), Color.Transparent), center = c2, radius = r2),
                radius = r2, center = c2,
            )
        },
        content = content,
    )
}

/** The "JOIN US" beta card. [enrolled] shows the member state; tapping opens the flow / leaves it. */
@Composable
fun BetaBanner(enrolled: Boolean, onClick: () -> Unit) {
    val cs = MaterialTheme.colorScheme
    Box(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(24.dp))
            .drawBehind {
                drawRect(
                    Brush.linearGradient(
                        listOf(cs.primary.copy(alpha = 0.85f), cs.tertiary.copy(alpha = 0.85f)),
                    ),
                )
            },
    ) {
        Row(
            Modifier.fillMaxWidth().padding(20.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Column(Modifier.padding(end = 12.dp)) {
                Text(
                    if (enrolled) "ENROLLED" else "JOIN US",
                    style = MaterialTheme.typography.labelSmall,
                    fontWeight = FontWeight.Bold,
                    color = cs.onPrimary.copy(alpha = 0.9f),
                )
                Spacer(Modifier.height(4.dp))
                Text(
                    "EarthOS Beta",
                    style = MaterialTheme.typography.titleLarge,
                    fontWeight = FontWeight.SemiBold,
                    color = cs.onPrimary,
                )
                Text(
                    if (enrolled) "You get beta builds first. Tap to view or leave." else "Test beta builds early. Tap to enrol.",
                    style = MaterialTheme.typography.bodySmall,
                    color = cs.onPrimary.copy(alpha = 0.9f),
                )
            }
            androidx.compose.material3.FilledTonalButton(onClick = onClick) {
                Text(if (enrolled) "Manage" else "Enrol")
            }
        }
    }
}
