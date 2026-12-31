package com.experience.updater.ui

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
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
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlin.math.cos
import kotlin.math.sin

/**
 * A HarmonyOS-faithful "Software update" hero: a single matte grey sphere on a near-black
 * field, our own EarthOS orbit logo, the OS wordmark in a thin neutral grotesque, a quiet
 * version line, a colour-only status line, and (while downloading) one big thin progress
 * ring. All drawing is original — no third-party logo or wordmark. The accent is the fixed
 * [HarmonyBlue]; it never follows the wallpaper. Fits one screen, no scroll.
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
    checking: Boolean = false,
    modifier: Modifier = Modifier.fillMaxWidth(),
) {
    val downloading = ringFraction != null || ringCenter != null
    SphereBackdrop(modifier) {
        Column(
            Modifier.fillMaxSize().padding(horizontal = 28.dp, vertical = 40.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            if (downloading) {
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
                Spacer(Modifier.height(32.dp))
            } else {
                // Our own EarthOS orbit mark; the orbit sweeps while checking.
                EarthOsLogo(Modifier.size(104.dp), checking = checking)
                Spacer(Modifier.height(26.dp))
            }
            OsWordmark(name, accent)
            Spacer(Modifier.height(14.dp))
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

/** The OS name in a thin neutral white sans. No underline — just the wordmark. */
@Composable
fun OsWordmark(name: String, @Suppress("UNUSED_PARAMETER") accent: String = "") {
    Text(
        name,
        style = MaterialTheme.typography.displayMedium.copy(
            fontFamily = HeroSansFamily,
            fontWeight = FontWeight.Light,
            letterSpacing = 0.sp,
        ),
        color = Color.White,
        textAlign = TextAlign.Center,
    )
}

/**
 * The EarthOS mark: a blue earth sphere with a tilted orbit ring and a dot riding it. All
 * original. When [checking], a bright highlight sweeps around the orbit (a ring moving
 * through the earth) via an infinite transition; otherwise the dot rests at the orbit's edge.
 */
@Composable
fun EarthOsLogo(modifier: Modifier = Modifier, checking: Boolean = false) {
    // Only start the infinite orbit animation while checking; otherwise the logo is static, so
    // a non-checking screen (and its screenshot render) settles to idle instead of animating forever.
    val sweepStart = if (checking) {
        rememberInfiniteTransition(label = "orbit").animateFloat(
            initialValue = 0f,
            targetValue = 360f,
            animationSpec = infiniteRepeatable(animation = tween(durationMillis = 2600, easing = LinearEasing)),
            label = "sweep",
        ).value
    } else {
        0f
    }
    Canvas(modifier) {
        val s = size.minDimension / 150f
        val cx = size.width / 2f
        val cy = size.height / 2f
        val sphereR = 40f * s
        val ovTL = Offset(cx - 70f * s, cy - 27f * s)
        val ovSize = Size(140f * s, 54f * s)

        // Orbit ring behind the sphere (full faint ellipse), plus the moving bright sweep while checking.
        rotate(-24f, pivot = Offset(cx, cy)) {
            drawArc(HarmonyBlue.copy(alpha = 0.9f), 0f, 360f, false, ovTL, ovSize, style = Stroke(2.5f * s))
            if (checking) {
                drawArc(Color(0xFF8FB3FF), sweepStart, 70f, false, ovTL, ovSize, style = Stroke(3.4f * s, cap = StrokeCap.Round))
            }
        }
        // Earth sphere: radial gradient, light from the upper-left.
        drawCircle(
            Brush.radialGradient(
                0f to Color(0xFF5A8BFF),
                0.55f to HarmonyBlue,
                1f to Color(0xFF143A9E),
                center = Offset(cx - 9.6f * s, cy - 12.8f * s),
                radius = 60f * s,
            ),
            radius = sphereR,
            center = Offset(cx, cy),
        )
        // Two faint latitude arcs as a continents hint.
        val lat = Color(0xFFBCD0FF).copy(alpha = 0.5f)
        drawArc(lat, 200f, 140f, false, Offset(cx - 28f * s, cy - 15f * s), Size(56f * s, 18f * s), style = Stroke(2.4f * s, cap = StrokeCap.Round))
        drawArc(lat, 20f, 140f, false, Offset(cx - 28f * s, cy - 3f * s), Size(56f * s, 18f * s), style = Stroke(2.2f * s, cap = StrokeCap.Round))
        // The dot riding the orbit (leading the sweep while checking, else at the orbit edge).
        rotate(-24f, pivot = Offset(cx, cy)) {
            val deg = if (checking) sweepStart + 70f else 0f
            val a = Math.toRadians(deg.toDouble())
            val dx = cx + 70f * s * cos(a).toFloat()
            val dy = cy + 27f * s * sin(a).toFloat()
            drawCircle(Color(0xFF8FB3FF), radius = 5f * s, center = Offset(dx, dy))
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
