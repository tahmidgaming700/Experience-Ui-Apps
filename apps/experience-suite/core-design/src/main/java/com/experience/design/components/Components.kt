package com.experience.design.components

import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.isSpecified
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.luminance
import androidx.compose.foundation.border
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.LocalIndication
import androidx.compose.runtime.remember
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.experience.design.theme.ExperienceShape
import com.experience.design.theme.Glass
import com.experience.design.theme.glass
import com.experience.design.theme.glassSegment
import com.experience.design.theme.liquidPress
import com.experience.design.tv.tvFocusRing

/** Section heading above a grouped list (One UI: small, coloured, left-aligned). */
@Composable
fun SectionHeader(text: String, modifier: Modifier = Modifier) {
    Text(
        text,
        style = MaterialTheme.typography.titleSmall,
        color = MaterialTheme.colorScheme.primary,
        modifier = modifier.padding(start = 20.dp, top = 26.dp, bottom = 8.dp),
    )
}

/**
 * One UI-style icon colours: every settings category gets its own vivid colour, so a
 * list can be scanned by colour as well as by shape.
 */
object BadgeColors {
    val blue = Color(0xFF3D8BFF)
    val green = Color(0xFF2FBF71)
    val orange = Color(0xFFFF9330)
    val purple = Color(0xFF9B6BFF)
    val teal = Color(0xFF14B8C4)
    val pink = Color(0xFFFF5C8A)
    val amber = Color(0xFFEDA300)
    val indigo = Color(0xFF5E6BFF)
    val red = Color(0xFFF2554A)
    val slate = Color(0xFF6E7C93)
    internal val cycle = listOf(blue, green, orange, purple, teal, pink, amber, indigo)

    /** A stable colour for [key] (the same icon always gets the same colour). */
    fun of(key: String): Color = cycle[(key.hashCode() and 0x7fffffff) % cycle.size]
}

/**
 * Glass bead icon badge used at the start of list rows: a vivid disc lit from above,
 * with a white glyph. By default the colour is derived from the icon ([BadgeColors.of]);
 * pass [container] to choose it.
 */
@Composable
fun IconBadge(icon: ImageVector, container: Color = Color.Unspecified, content: Color = Color.Unspecified) {
    val base = if (container.isSpecified) container else BadgeColors.of(icon.name)
    val glyph = if (content.isSpecified) content else Color.White
    Box(
        Modifier
            .size(42.dp)
            .shadow(5.dp, CircleShape, ambientColor = base.copy(alpha = 0.55f), spotColor = base.copy(alpha = 0.70f))
            .clip(CircleShape)
            .background(Brush.verticalGradient(listOf(lerp(base, Color.White, 0.30f), base, lerp(base, Color.Black, 0.14f))))
            .drawBehind {
                // light entering the top of the bead
                drawOval(
                    Brush.verticalGradient(listOf(Color.White.copy(alpha = 0.50f), Color.Transparent), startY = size.height * 0.04f, endY = size.height * 0.52f),
                    topLeft = Offset(size.width * 0.14f, size.height * 0.04f),
                    size = Size(size.width * 0.72f, size.height * 0.48f),
                )
            }
            .border(1.dp, Brush.verticalGradient(listOf(Color.White.copy(alpha = 0.75f), Color.White.copy(alpha = 0.10f))), CircleShape),
        contentAlignment = Alignment.Center,
    ) { Icon(icon, contentDescription = null, tint = glyph, modifier = Modifier.size(22.dp)) }
}

/**
 * One row in a grouped list. [index]/[count] choose the corner treatment so a group
 * reads as one rounded glass card with fine separators.
 */
@Composable
fun GroupedRow(
    title: String,
    index: Int,
    count: Int,
    modifier: Modifier = Modifier,
    summary: String? = null,
    icon: ImageVector? = null,
    iconColor: Color = Color.Unspecified,
    onClick: (() -> Unit)? = null,
    trailing: @Composable (() -> Unit)? = null,
) {
    val shape = ExperienceShape.grouped(index, count)
    Box(
        modifier
            .fillMaxWidth()
            .then(if (onClick != null) Modifier.tvFocusRing(shape, scale = 1.02f) else Modifier)
            .glassSegment(
                index, count,
                tint = MaterialTheme.colorScheme.surfaceContainerLowest,
                divider = MaterialTheme.colorScheme.onSurface.copy(alpha = 0.10f),
                dividerInset = if (icon != null) 76.dp else 20.dp,
            )
            .heightIn(min = 70.dp),
    ) {
        Row(
            Modifier
                .then(if (onClick != null) Modifier.clickable(role = Role.Button, onClick = onClick) else Modifier)
                .fillMaxWidth()
                .padding(horizontal = 18.dp, vertical = 14.dp)
                .animateContentSize(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (icon != null) {
                IconBadge(icon, container = iconColor)
                Spacer(Modifier.width(16.dp))
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.Center) {
                Text(title, style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                if (summary != null) {
                    Text(summary, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 3, overflow = TextOverflow.Ellipsis)
                }
            }
            if (trailing != null) {
                Spacer(Modifier.width(12.dp))
                trailing()
            }
        }
    }
}

/** Grouped row with a switch; the whole row toggles (large touch target). */
@Composable
fun SwitchRow(title: String, checked: Boolean, onCheckedChange: (Boolean) -> Unit, index: Int, count: Int, summary: String? = null, icon: ImageVector? = null, enabled: Boolean = true) {
    GroupedRow(
        title = title, summary = summary, icon = icon, index = index, count = count,
        onClick = if (enabled) ({ onCheckedChange(!checked) }) else null,
        trailing = { ExperienceSwitch(checked = checked, onCheckedChange = if (enabled) onCheckedChange else null, enabled = enabled) },
    )
}

/** One UI-style switch: a white thumb on an accent (on) or frosted (off) track, no outline. */
@Composable
fun ExperienceSwitch(checked: Boolean, onCheckedChange: ((Boolean) -> Unit)?, modifier: Modifier = Modifier, enabled: Boolean = true) {
    val cs = MaterialTheme.colorScheme
    Switch(
        checked = checked, onCheckedChange = onCheckedChange, enabled = enabled, modifier = modifier,
        colors = SwitchDefaults.colors(
            checkedThumbColor = Color.White,
            checkedTrackColor = cs.primary,
            checkedBorderColor = Color.Transparent,
            uncheckedThumbColor = Color.White,
            uncheckedTrackColor = cs.onSurface.copy(alpha = 0.22f),
            uncheckedBorderColor = Color.Transparent,
        ),
    )
}

/** A free-form glass card. */
@Composable
fun GlassCard(modifier: Modifier = Modifier, onClick: (() -> Unit)? = null, content: @Composable () -> Unit) {
    val source = remember { MutableInteractionSource() }
    Box(
        modifier
            .fillMaxWidth()
            .then(if (onClick != null) Modifier.liquidPress(source).tvFocusRing(ExperienceShape.card, scale = 1.03f) else Modifier)
            .glass(ExperienceShape.card, MaterialTheme.colorScheme.surfaceContainerLowest, elevation = 4.dp)
            .then(if (onClick != null) Modifier.clickable(interactionSource = source, indication = LocalIndication.current, onClick = onClick) else Modifier)
            .padding(20.dp),
    ) { content() }
}

/**
 * Large hero card at the top of hub screens: glass over the brand gradient (the
 * Experience pink -> violet), so it stays recognisably "ours" in any accent colour.
 */
@Composable
fun HeroCard(title: String, body: String, modifier: Modifier = Modifier, icon: ImageVector? = null, onClick: (() -> Unit)? = null) {
    val cs = MaterialTheme.colorScheme
    val source = remember { MutableInteractionSource() }
    Box(
        modifier
            .fillMaxWidth()
            .then(if (onClick != null) Modifier.liquidPress(source).tvFocusRing(ExperienceShape.hero, scale = 1.03f) else Modifier)
            .shadow(12.dp, ExperienceShape.hero, ambientColor = cs.primary.copy(alpha = 0.40f), spotColor = cs.primary.copy(alpha = 0.55f))
            .clip(ExperienceShape.hero)
            .background(Brush.linearGradient(listOf(cs.primary, cs.tertiary)))
            .glass(ExperienceShape.hero, cs.primaryContainer, alpha = if (cs.primaryContainer.luminance() > 0.5f) 0.42f else 0.72f, elevation = 0.dp, sheen = 0.40f)
            .then(if (onClick != null) Modifier.clickable(interactionSource = source, indication = LocalIndication.current, onClick = onClick) else Modifier),
    ) {
        Row(Modifier.padding(24.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.headlineSmall, color = cs.onPrimaryContainer)
                Spacer(Modifier.size(4.dp))
                Text(body, style = MaterialTheme.typography.bodyMedium, color = cs.onPrimaryContainer.copy(alpha = 0.85f))
            }
            if (icon != null) Icon(icon, contentDescription = null, modifier = Modifier.size(48.dp), tint = cs.onPrimaryContainer)
        }
    }
}

/** Centered empty / error state. */
@Composable
fun EmptyState(icon: ImageVector, title: String, body: String? = null, modifier: Modifier = Modifier, action: @Composable (() -> Unit)? = null) {
    Column(modifier.fillMaxWidth().padding(32.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.size(96.dp).glass(ExperienceShape.hero, MaterialTheme.colorScheme.secondaryContainer, alpha = 0.7f), contentAlignment = Alignment.Center) {
            Icon(icon, null, Modifier.size(44.dp), tint = MaterialTheme.colorScheme.onSecondaryContainer)
        }
        Spacer(Modifier.size(16.dp))
        Text(title, style = MaterialTheme.typography.titleLarge)
        if (body != null) {
            Spacer(Modifier.size(4.dp))
            Text(body, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        }
        if (action != null) { Spacer(Modifier.size(16.dp)); action() }
    }
}

/** Circular letter avatar for contacts and conversations. */
@Composable
fun LetterAvatar(name: String, modifier: Modifier = Modifier, size: androidx.compose.ui.unit.Dp = 44.dp) {
    val palette = listOf(
        MaterialTheme.colorScheme.primaryContainer to MaterialTheme.colorScheme.onPrimaryContainer,
        MaterialTheme.colorScheme.secondaryContainer to MaterialTheme.colorScheme.onSecondaryContainer,
        MaterialTheme.colorScheme.tertiaryContainer to MaterialTheme.colorScheme.onTertiaryContainer,
    )
    val (bg, fg) = palette[(name.hashCode() and 0x7fffffff) % palette.size]
    Surface(shape = CircleShape, color = bg, modifier = modifier.size(size)) {
        Box(contentAlignment = Alignment.Center) {
            Text(name.trim().firstOrNull()?.uppercase() ?: "#", color = fg, style = MaterialTheme.typography.titleMedium)
        }
    }
}
