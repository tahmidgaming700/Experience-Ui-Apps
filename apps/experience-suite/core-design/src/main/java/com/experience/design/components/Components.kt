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
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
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

/** Tonal squircle icon badge used at the start of list rows. */
@Composable
fun IconBadge(icon: ImageVector, container: Color = MaterialTheme.colorScheme.primaryContainer, content: Color = MaterialTheme.colorScheme.onPrimaryContainer) {
    Surface(shape = RoundedCornerShape(14.dp), color = container, modifier = Modifier.size(42.dp)) {
        Box(contentAlignment = Alignment.Center) { Icon(icon, contentDescription = null, tint = content, modifier = Modifier.size(22.dp)) }
    }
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
    onClick: (() -> Unit)? = null,
    trailing: @Composable (() -> Unit)? = null,
) {
    val shape = ExperienceShape.grouped(index, count)
    Box(
        modifier
            .fillMaxWidth()
            .padding(vertical = 1.dp)
            .then(if (onClick != null) Modifier.tvFocusRing(shape, scale = 1.02f) else Modifier)
            .glass(shape, MaterialTheme.colorScheme.surfaceContainerLowest, alpha = Glass.FILL_ALPHA, elevation = 2.dp, sheen = 0.14f)
            .heightIn(min = 68.dp),
    ) {
        Row(
            Modifier
                .then(if (onClick != null) Modifier.clickable(role = Role.Button, onClick = onClick) else Modifier)
                .padding(horizontal = 18.dp, vertical = 13.dp)
                .animateContentSize(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (icon != null) {
                IconBadge(icon)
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
        trailing = { Switch(checked = checked, onCheckedChange = if (enabled) onCheckedChange else null, enabled = enabled) },
    )
}

/** A free-form glass card. */
@Composable
fun GlassCard(modifier: Modifier = Modifier, onClick: (() -> Unit)? = null, content: @Composable () -> Unit) {
    Box(
        modifier
            .fillMaxWidth()
            .then(if (onClick != null) Modifier.tvFocusRing(ExperienceShape.card, scale = 1.03f) else Modifier)
            .glass(ExperienceShape.card, MaterialTheme.colorScheme.surfaceContainerLowest, elevation = 4.dp)
            .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier)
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
    Box(
        modifier
            .fillMaxWidth()
            .then(if (onClick != null) Modifier.tvFocusRing(ExperienceShape.hero, scale = 1.03f) else Modifier)
            .shadow(10.dp, ExperienceShape.hero, ambientColor = Color.Black.copy(alpha = 0.18f), spotColor = Color.Black.copy(alpha = 0.22f))
            .clip(ExperienceShape.hero)
            .background(Brush.linearGradient(listOf(cs.primary, cs.tertiary)))
            .glass(ExperienceShape.hero, cs.primaryContainer, alpha = 0.55f, elevation = 0.dp, sheen = 0.34f)
            .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier),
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
