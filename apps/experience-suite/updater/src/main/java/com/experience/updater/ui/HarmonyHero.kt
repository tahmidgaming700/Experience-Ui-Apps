package com.experience.updater.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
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
import androidx.compose.ui.unit.sp

/**
 * A HarmonyOS-faithful "Software update" hero: a single matte grey sphere on a near-black
 * field, the current OS wordmark in a thin neutral grotesque with a short hairline accent,
 * a quiet version line, a colour-only status line, and (while downloading) one big thin
 * progress ring. All drawing is original — no third-party logo or wordmark. The accent is
 * the fixed [HarmonyBlue]; it never follows the wallpaper.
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
    modifier: Modifier = Modifier.fillMaxWidth(),
) {
    SphereBackdrop(modifier) {
        Column(
            Modifier.fillMaxSize().padding(horizontal = 28.dp, vertical = 48.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            if (ringFraction != null || ringCenter != null) {
                ProgressRing(ringFraction, Modifier.size(248.dp)) {
                    Text(
                        ringCenter ?: "",
                        style = MaterialTheme.typography.displayMedium.copy(
                            fontFamily = HeroSansFamily,
                            fontWeight = FontWeight.Light,
                        ),
                        color = Color.White,
                    )
                }
                Spacer(Modifier.height(36.dp))
            }
            OsWordmark(name, accent)
            Spacer(Modifier.height(16.dp))
            Text(
                versionLine,
                style = MaterialTheme.typography.bodySmall.copy(fontFamily = HeroSansFamily, letterSpacing = 0.1.sp),
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
            )
            if (status.isNotBlank()) {
                Spacer(Modifier.height(14.dp))
                Text(
                    status,
                    // Emphasis is carried by colour only (the fixed blue), never by weight.
                    style = MaterialTheme.typography.bodyLarge.copy(fontFamily = HeroSansFamily),
                    fontWeight = FontWeight.Normal,
                    color = if (statusEmphasis) HarmonyBlue else Color.White.copy(alpha = 0.82f),
                    textAlign = TextAlign.Center,
                )
            }
        }
    }
}

/** The OS name in a thin neutral sans; the [accent] token carries a short hairline underline. */
@Composable
fun OsWordmark(name: String, accent: String) {
    val base = if (name.endsWith(accent)) name.dropLast(accent.length) else name
    val acc = if (name.endsWith(accent)) accent else ""
    val style = MaterialTheme.typography.displayMedium.copy(
        fontFamily = HeroSansFamily,
        fontWeight = FontWeight.Light,
        letterSpacing = 0.sp,
    )
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(base, modifier = Modifier.alignByBaseline(), style = style, color = Color.White)
        if (acc.isNotEmpty()) {
            Text(
                acc,
                modifier = Modifier.alignByBaseline().drawBehind {
                    // A short thin hairline just below the baseline under the final glyphs,
                    // not a full-pill highlighter.
                    val h = 2.dp.toPx()
                    val gap = 3.dp.toPx()
                    val y = size.height - h
                    val w = size.width * 0.85f
                    drawRoundRect(
                        color = HarmonyBlue,
                        topLeft = Offset((size.width - w) / 2f, y + gap),
                        size = Size(w, h),
                        cornerRadius = CornerRadius(1.dp.toPx(), 1.dp.toPx()),
                    )
                },
                style = style,
                color = Color.White,
            )
        }
    }
}

/** A thin ring: a faint full track, plus a [HarmonyBlue] arc for [fraction] (null = track only). */
@Composable
fun ProgressRing(fraction: Float?, modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    val track = Color.White.copy(alpha = 0.10f)
    Box(modifier, contentAlignment = Alignment.Center) {
        Canvas(modifier.fillMaxSize()) {
            val stroke = 4.dp.toPx()
            val d = size.minDimension - stroke
            val topLeft = Offset((size.width - d) / 2f, (size.height - d) / 2f)
            val arcSize = Size(d, d)
            drawArc(track, -90f, 360f, false, topLeft, arcSize, style = Stroke(stroke, cap = StrokeCap.Round))
            if (fraction != null) {
                drawArc(HarmonyBlue, -90f, 360f * fraction.coerceIn(0f, 1f), false, topLeft, arcSize, style = Stroke(stroke, cap = StrokeCap.Round))
            }
        }
        content()
    }
}

/** A near-black field with one soft matte-grey sphere — the only luminous element on screen. */
@Composable
fun SphereBackdrop(modifier: Modifier = Modifier, content: @Composable BoxScope.() -> Unit) {
    Box(
        modifier.drawBehind {
            // Two near-identical near-blacks: no indigo tint, no bottom brightening.
            drawRect(Brush.verticalGradient(listOf(HarmonyNearBlack, Color(0xFF0E0E11))))
            // One grey sphere, high in the upper-centre, reading as a soft low-contrast planet.
            val c = Offset(size.width * 0.5f, size.height * 0.30f)
            val r = size.minDimension * 0.62f
            drawCircle(
                Brush.radialGradient(listOf(HarmonySphereGrey.copy(alpha = 0.55f), Color.Transparent), center = c, radius = r),
                radius = r, center = c,
            )
        },
        content = content,
    )
}

/**
 * The beta surface, flattened to a quiet HarmonyOS card. The beta enrolment flow
 * (enrol / leave) is unchanged — only the promo styling is toned down. Preferred usage is
 * to reach this from the overflow rather than place it on the front hero.
 */
@Composable
fun BetaBanner(enrolled: Boolean, onClick: () -> Unit) {
    val cs = MaterialTheme.colorScheme
    Box(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(24.dp))
            .drawBehind { drawRect(Color(0xFF151518)) },
    ) {
        Row(
            Modifier.fillMaxWidth().padding(20.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Column(Modifier.padding(end = 12.dp)) {
                Text(
                    "EarthOS Beta",
                    style = MaterialTheme.typography.titleMedium,
                    color = Color.White,
                )
                Text(
                    if (enrolled) "You're enrolled." else "Get beta builds first.",
                    style = MaterialTheme.typography.bodySmall,
                    color = cs.onSurfaceVariant,
                )
            }
            HarmonyPill(if (enrolled) "Manage" else "Enrol", onClick = onClick)
        }
    }
}
