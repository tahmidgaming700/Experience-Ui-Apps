package com.experience.desktopos.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.YearMonth
import java.time.format.TextStyle
import java.time.temporal.WeekFields
import java.util.Locale

/** Days shown for [month]: leading blanks (null) to start on the locale's first weekday, then 1..n. */
fun monthCells(month: YearMonth, firstDay: DayOfWeek): List<Int?> {
    val first = month.atDay(1).dayOfWeek
    val lead = (first.value - firstDay.value + 7) % 7
    return List(lead) { null } + (1..month.lengthOfMonth()).toList()
}

/** Clock and month calendar (tray clock click). */
@Composable
fun CalendarFlyout(time: String, longDate: String, today: LocalDate, onDateSettings: () -> Unit, modifier: Modifier = Modifier, locale: Locale = Locale.getDefault()) {
    var month by remember { mutableStateOf(YearMonth.from(today)) }
    val cs = MaterialTheme.colorScheme
    val firstDay = WeekFields.of(locale).firstDayOfWeek
    Column(modifier.width(340.dp).desktopGlass(RoundedCornerShape(24.dp), panelTint(), alpha = 0.92f).padding(20.dp)) {
        Text(time, style = MaterialTheme.typography.displaySmall, color = cs.onSurface)
        Text(longDate, style = MaterialTheme.typography.bodyMedium, color = cs.primary, modifier = Modifier.desktopItem(RoundedCornerShape(8.dp), onClick = onDateSettings).padding(4.dp))
        Spacer(Modifier.height(16.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                month.month.getDisplayName(TextStyle.FULL_STANDALONE, locale) + " " + month.year,
                style = MaterialTheme.typography.titleSmall, color = cs.onSurface, modifier = Modifier.weight(1f),
            )
            Box(Modifier.size(32.dp).semantics { contentDescription = "Previous month" }.desktopItem(CircleShape) { month = month.minusMonths(1) }, contentAlignment = Alignment.Center) {
                Icon(Icons.AutoMirrored.Rounded.KeyboardArrowLeft, null, tint = cs.onSurface)
            }
            Box(Modifier.size(32.dp).semantics { contentDescription = "Next month" }.desktopItem(CircleShape) { month = month.plusMonths(1) }, contentAlignment = Alignment.Center) {
                Icon(Icons.AutoMirrored.Rounded.KeyboardArrowRight, null, tint = cs.onSurface)
            }
        }
        Spacer(Modifier.height(8.dp))
        val days = (0 until 7).map { firstDay.plus(it.toLong()) }
        Row(Modifier.fillMaxWidth()) {
            for (d in days) Text(
                d.getDisplayName(TextStyle.SHORT_STANDALONE, locale).take(2), style = MaterialTheme.typography.labelSmall,
                color = cs.onSurfaceVariant, textAlign = TextAlign.Center, modifier = Modifier.weight(1f),
            )
        }
        val cells = monthCells(month, firstDay)
        for (week in cells.chunked(7)) {
            Row(Modifier.fillMaxWidth()) {
                for (i in 0 until 7) {
                    val day = week.getOrNull(i)
                    val isToday = day != null && month == YearMonth.from(today) && day == today.dayOfMonth
                    Box(Modifier.weight(1f).aspectRatio(1f).padding(2.dp), contentAlignment = Alignment.Center) {
                        if (day != null) {
                            Box(
                                Modifier.fillMaxWidth().aspectRatio(1f).clip(CircleShape)
                                    .then(if (isToday) Modifier.background(cs.primary) else Modifier),
                                contentAlignment = Alignment.Center,
                            ) {
                                Text(day.toString(), style = MaterialTheme.typography.bodySmall, color = if (isToday) cs.onPrimary else cs.onSurface)
                            }
                        }
                    }
                }
            }
        }
    }
}

/** Volume slider (tray volume click). */
@Composable
fun VolumeFlyout(level: Int, max: Int, muted: Boolean, onLevel: (Int) -> Unit, onMute: () -> Unit, onSoundSettings: () -> Unit, modifier: Modifier = Modifier) {
    val cs = MaterialTheme.colorScheme
    Column(modifier.width(340.dp).desktopGlass(RoundedCornerShape(24.dp), panelTint(), alpha = 0.92f).padding(20.dp)) {
        Text("Volume", style = MaterialTheme.typography.titleSmall, color = cs.onSurface)
        Spacer(Modifier.height(8.dp))
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(Modifier.size(40.dp).semantics { contentDescription = if (muted) "Unmute" else "Mute" }.desktopItem(CircleShape, onClick = onMute), contentAlignment = Alignment.Center) {
                Icon(volumeIcon(com.experience.desktopos.model.VolumeStatus(level, max, muted)), null, tint = cs.onSurface)
            }
            Slider(
                value = if (muted) 0f else level.toFloat(),
                onValueChange = { onLevel(it.toInt()) },
                valueRange = 0f..max.coerceAtLeast(1).toFloat(),
                steps = (max - 1).coerceAtLeast(0),
                modifier = Modifier.weight(1f).semantics { contentDescription = "Volume" },
            )
            Text("${if (muted || max <= 0) 0 else level * 100 / max}%", style = MaterialTheme.typography.labelLarge, color = cs.onSurface)
        }
        Text("Sound settings", style = MaterialTheme.typography.bodyMedium, color = cs.primary, modifier = Modifier.desktopItem(RoundedCornerShape(8.dp), onClick = onSoundSettings).padding(4.dp))
    }
}
