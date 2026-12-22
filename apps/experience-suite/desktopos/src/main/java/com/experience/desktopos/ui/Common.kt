package com.experience.desktopos.ui

import android.view.View
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.LocalIndication
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.focusable
import androidx.compose.foundation.hoverable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.interaction.collectIsHoveredAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.PointerEventType
import androidx.compose.ui.input.pointer.isSecondaryPressed
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.layout.LayoutCoordinates
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntRect
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Popup
import androidx.compose.ui.window.PopupPositionProvider
import androidx.compose.ui.window.PopupProperties
import com.experience.design.theme.glass
import com.experience.desktopos.model.AppId
import com.experience.desktopos.model.ExperienceMark

/** App icons for the UI; the real one loads from PackageManager, tests supply generated images. */
interface IconSource {
    fun peek(id: AppId?, packageName: String): ImageBitmap?
    suspend fun load(id: AppId?, packageName: String): ImageBitmap?
}

/** No icons: every app shows its letter tile. */
object NoIcons : IconSource {
    override fun peek(id: AppId?, packageName: String): ImageBitmap? = null
    override suspend fun load(id: AppId?, packageName: String): ImageBitmap? = null
}

/** An app icon, or a letter tile while it loads (or when there is none). */
@Composable
fun AppIcon(icons: IconSource, id: AppId?, packageName: String, label: String, size: Dp, modifier: Modifier = Modifier) {
    var image by remember(id, packageName) { mutableStateOf(icons.peek(id, packageName)) }
    LaunchedEffect(id, packageName) { if (image == null) image = icons.load(id, packageName) }
    val img = image
    if (img != null) {
        Image(img, contentDescription = null, modifier = modifier.size(size))
    } else {
        val cs = MaterialTheme.colorScheme
        Box(
            modifier.size(size).clip(RoundedCornerShape(size * 0.28f)).background(Brush.linearGradient(listOf(cs.primary, cs.tertiary))),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                label.trim().firstOrNull()?.uppercase() ?: "?",
                color = cs.onPrimary,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
            )
        }
    }
}

/** The Experience mark (four tonal shapes), drawn from the same geometry as the wallpaper. */
@Composable
fun MarkIcon(size: Dp, modifier: Modifier = Modifier) {
    Canvas(modifier.size(size)) {
        val box = this.size.minDimension.toDouble()
        val c = box / 2
        for (blob in ExperienceMark.BLOBS) {
            val pts = ExperienceMark.outline(blob, c, c, box, 72)
            val path = Path().apply {
                moveTo(pts[0], pts[1])
                var i = 2
                while (i < pts.size) { lineTo(pts[i], pts[i + 1]); i += 2 }
                close()
            }
            drawPath(path, Color(blob.argb))
        }
    }
}

/**
 * Reports right-clicks (mouse secondary button) with their position and consumes them. Items use
 * the Initial pass (they see the press before their own click handling); a container under items
 * uses [underItems] = true: the Main pass, ignoring presses an item already took.
 */
fun Modifier.onSecondaryClick(underItems: Boolean = false, onClick: (Offset) -> Unit): Modifier = pointerInput(onClick, underItems) {
    awaitPointerEventScope {
        while (true) {
            val e = awaitPointerEvent(if (underItems) PointerEventPass.Main else PointerEventPass.Initial)
            if (e.type == PointerEventType.Press && e.buttons.isSecondaryPressed && (!underItems || e.changes.none { it.isConsumed })) {
                val p = e.changes.firstOrNull()?.position ?: Offset.Zero
                e.changes.forEach { it.consume() }
                onClick(p)
            }
        }
    }
}

/** Calls [onEscape] when Escape is pressed inside (Android does not turn Esc into Back). */
fun Modifier.onEscape(onEscape: () -> Unit): Modifier = onPreviewKeyEvent {
    if (it.type == KeyEventType.KeyDown && it.key == Key.Escape) { onEscape(); true } else false
}

/**
 * A pointer/keyboard friendly item: hover and focus highlight, click, right-click and long-press
 * (touch) for the context menu.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun Modifier.desktopItem(
    shape: Shape,
    selected: Boolean = false,
    onSecondary: ((Offset) -> Unit)? = null,
    onLongPress: (() -> Unit)? = null,
    role: Role = Role.Button,
    onClick: () -> Unit,
): Modifier {
    val source = remember { MutableInteractionSource() }
    val hovered by source.collectIsHoveredAsState()
    val focused by source.collectIsFocusedAsState()
    val cs = MaterialTheme.colorScheme
    val fill = when {
        selected -> cs.primary.copy(alpha = 0.24f)
        hovered || focused -> Color.White.copy(alpha = 0.14f)
        else -> Color.Transparent
    }
    return this
        .then(if (onSecondary != null) Modifier.onSecondaryClick(onClick = onSecondary) else Modifier)
        .clip(shape)
        .background(fill)
        .then(if (focused) Modifier.border(2.dp, cs.primary, shape) else Modifier)
        .hoverable(source)
        .then(
            if (onLongPress != null) {
                Modifier.combinedClickable(
                    interactionSource = source, indication = LocalIndication.current, role = role,
                    onClick = onClick, onLongClick = onLongPress,
                )
            } else {
                Modifier.clickable(interactionSource = source, indication = LocalIndication.current, role = role, onClick = onClick)
            },
        )
}

/** A context-menu entry. With [confirm], the menu asks first and runs [onClick] only on "yes". */
data class MenuItem(
    val label: String,
    val icon: ImageVector? = null,
    val enabled: Boolean = true,
    val danger: Boolean = false,
    val confirm: Confirmation? = null,
    val onClick: () -> Unit = {},
)

/** The question a [MenuItem] asks before it runs. */
data class Confirmation(val title: String, val message: String, val action: String)

/**
 * Shows the context menus of the desktop window somewhere else. The desktop activity routes them to
 * the flyout task: app windows are stacked above the home task, so a popup of the desktop window
 * (a child window of it) would open behind any window that overlaps it.
 */
fun interface MenuHost {
    /** Shows [items] at [screenPosition] (px, display coordinates). */
    fun show(screenPosition: Offset, items: List<MenuItem>, title: String?)
}

/** The current [MenuHost]; null = menus open as popups of their own window (Start menu, tests). */
val LocalMenuHost = staticCompositionLocalOf<MenuHost?> { null }

/** Converts positions inside a composable into window positions (put [windowAnchor] on it). */
class WindowAnchor {
    internal var coordinates: LayoutCoordinates? = null

    fun toWindow(local: Offset): Offset = coordinates?.takeIf { it.isAttached }?.localToWindow(local) ?: local
}

@Composable
fun rememberWindowAnchor(): WindowAnchor = remember { WindowAnchor() }

fun Modifier.windowAnchor(anchor: WindowAnchor): Modifier = onGloballyPositioned { anchor.coordinates = it }

/** Glass panel used by menus, the taskbar and the flyouts. */
fun Modifier.desktopGlass(shape: Shape, tint: Color, alpha: Float = 0.78f): Modifier =
    this.glass(shape, tint, alpha = alpha, elevation = 8.dp, sheen = 0.10f)

@Composable
fun panelTint(): Color = lerp(MaterialTheme.colorScheme.surfaceContainer, Color.Black, 0.10f)

/** The menu itself (also rendered inline by the screenshot tests). */
@Composable
fun MenuCard(
    items: List<MenuItem>,
    onDismiss: () -> Unit,
    modifier: Modifier = Modifier,
    title: String? = null,
    firstFocus: FocusRequester? = null,
    onItem: (MenuItem) -> Unit = { onDismiss(); it.onClick() },
) {
    val shape = RoundedCornerShape(16.dp)
    Column(
        modifier
            .widthIn(min = 220.dp, max = 320.dp)
            .desktopGlass(shape, panelTint(), alpha = 0.92f)
            .padding(6.dp)
            .onEscape(onDismiss),
    ) {
        if (title != null) {
            Text(
                title, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
            )
            HorizontalDivider(color = MaterialTheme.colorScheme.onSurface.copy(alpha = 0.10f), modifier = Modifier.padding(bottom = 4.dp))
        }
        items.forEachIndexed { i, item ->
            val color = when {
                !item.enabled -> MaterialTheme.colorScheme.onSurface.copy(alpha = 0.38f)
                item.danger -> MaterialTheme.colorScheme.error
                else -> MaterialTheme.colorScheme.onSurface
            }
            Row(
                Modifier
                    .fillMaxWidth()
                    .then(if (i == 0 && firstFocus != null) Modifier.focusRequester(firstFocus) else Modifier)
                    .desktopItem(RoundedCornerShape(10.dp), role = Role.Button) { if (item.enabled) onItem(item) }
                    .padding(horizontal = 12.dp, vertical = 9.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                if (item.icon != null) Icon(item.icon, null, tint = color, modifier = Modifier.size(20.dp)) else Spacer(Modifier.width(20.dp))
                Text(item.label, color = color, style = MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

/** Places a popup at [position] inside its anchor, kept inside the window (flips up/left at the edges). */
private class AtPosition(private val position: IntOffset) : PopupPositionProvider {
    override fun calculatePosition(anchorBounds: IntRect, windowSize: IntSize, layoutDirection: LayoutDirection, popupContentSize: IntSize): IntOffset {
        var x = anchorBounds.left + position.x
        var y = anchorBounds.top + position.y
        if (x + popupContentSize.width > windowSize.width) x -= popupContentSize.width
        if (y + popupContentSize.height > windowSize.height) y -= popupContentSize.height
        return IntOffset(x.coerceIn(0, (windowSize.width - popupContentSize.width).coerceAtLeast(0)), y.coerceIn(0, (windowSize.height - popupContentSize.height).coerceAtLeast(0)))
    }
}

/** Places a popup at a window position, kept inside the window (flips up/left at the edges). */
private class AtWindowPosition(private val position: IntOffset) : PopupPositionProvider {
    override fun calculatePosition(anchorBounds: IntRect, windowSize: IntSize, layoutDirection: LayoutDirection, popupContentSize: IntSize): IntOffset =
        AtPosition(position).calculatePosition(IntRect(0, 0, 0, 0), windowSize, layoutDirection, popupContentSize)
}

/**
 * A menu, or the confirmation of the item that asks first ([MenuItem.confirm]). [onDismiss] closes
 * it; an item runs after the menu is dismissed.
 */
@Composable
fun MenuWithConfirm(items: List<MenuItem>, onDismiss: () -> Unit, modifier: Modifier = Modifier, title: String? = null, firstFocus: FocusRequester? = null) {
    var confirming by remember(items) { mutableStateOf<MenuItem?>(null) }
    val c = confirming
    if (c?.confirm == null) {
        MenuCard(items, onDismiss, modifier, title, firstFocus, onItem = { if (it.confirm != null) confirming = it else { onDismiss(); it.onClick() } })
    } else {
        ConfirmCard(c.confirm, onCancel = onDismiss, onConfirm = { onDismiss(); c.onClick() }, modifier = modifier)
    }
}

/** A yes/no question in the menu style. */
@Composable
fun ConfirmCard(confirm: Confirmation, onCancel: () -> Unit, onConfirm: () -> Unit, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(16.dp)
    val cancel = remember { FocusRequester() }
    Column(
        modifier
            .widthIn(min = 280.dp, max = 420.dp)
            .desktopGlass(shape, panelTint(), alpha = 0.95f)
            .padding(20.dp)
            .onEscape(onCancel),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(confirm.title, style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.onSurface)
        Text(confirm.message, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.End)) {
            TextButton(onClick = onCancel, modifier = Modifier.focusRequester(cancel)) { Text("Cancel") }
            TextButton(onClick = onConfirm) { Text(confirm.action, color = MaterialTheme.colorScheme.error) }
        }
    }
    // Cancel has the focus, so Enter does not force-stop by accident.
    LaunchedEffect(confirm) { runCatching { cancel.requestFocus() } }
}

/** A context menu at [position] (relative to the composable it is placed in). */
@Composable
fun ContextMenuPopup(position: Offset, items: List<MenuItem>, onDismiss: () -> Unit, title: String? = null) {
    val focus = remember { FocusRequester() }
    Popup(
        popupPositionProvider = remember(position) { AtPosition(IntOffset(position.x.toInt(), position.y.toInt())) },
        onDismissRequest = onDismiss,
        properties = PopupProperties(focusable = true),
    ) {
        MenuWithConfirm(items, onDismiss, title = title, firstFocus = focus, modifier = Modifier.focusable(false))
    }
    LaunchedEffect(Unit) { runCatching { focus.requestFocus() } }
}

/**
 * A context menu of the desktop window at [windowPosition] (px in window coordinates, see
 * [WindowAnchor]): shown by the [LocalMenuHost] when there is one (above app windows), else as a
 * popup. [onDismiss] runs once the host has taken it.
 */
@Composable
fun DesktopContextMenu(windowPosition: Offset, items: List<MenuItem>, onDismiss: () -> Unit, title: String? = null) {
    val host = LocalMenuHost.current
    if (host != null) {
        val view = LocalView.current
        LaunchedEffect(windowPosition) {
            host.show(windowPosition + windowOrigin(view), items, title)
            onDismiss()
        }
        return
    }
    val focus = remember { FocusRequester() }
    Popup(
        popupPositionProvider = remember(windowPosition) { AtWindowPosition(IntOffset(windowPosition.x.toInt(), windowPosition.y.toInt())) },
        onDismissRequest = onDismiss,
        properties = PopupProperties(focusable = true),
    ) {
        MenuWithConfirm(items, onDismiss, title = title, firstFocus = focus, modifier = Modifier.focusable(false))
    }
    LaunchedEffect(Unit) { runCatching { focus.requestFocus() } }
}

/** Where [view]'s window starts on the display, in px. */
fun windowOrigin(view: View): Offset {
    val xy = IntArray(2)
    runCatching { view.rootView.getLocationOnScreen(xy) }
    return Offset(xy[0].toFloat(), xy[1].toFloat())
}

/** Places [content] at [windowPosition] in a full-window layout, flipped up/left to stay inside. */
@Composable
fun AtWindowPositionLayout(windowPosition: Offset, modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    Layout(content, modifier) { measurables, constraints ->
        val loose = constraints.copy(minWidth = 0, minHeight = 0)
        val p = measurables.firstOrNull()?.measure(loose)
        layout(constraints.maxWidth, constraints.maxHeight) {
            if (p != null) {
                val at = AtPosition(IntOffset(windowPosition.x.toInt(), windowPosition.y.toInt()))
                    .calculatePosition(IntRect(0, 0, 0, 0), IntSize(constraints.maxWidth, constraints.maxHeight), layoutDirection, IntSize(p.width, p.height))
                p.place(at)
            }
        }
    }
}

/** Small round badge with a number (notification count). */
@Composable
fun CountBadge(text: String, modifier: Modifier = Modifier) {
    if (text.isEmpty()) return
    Box(
        modifier.height(16.dp).widthIn(min = 16.dp).clip(CircleShape).background(MaterialTheme.colorScheme.primary).padding(horizontal = 4.dp),
        contentAlignment = Alignment.Center,
    ) { Text(text, color = MaterialTheme.colorScheme.onPrimary, style = MaterialTheme.typography.labelSmall) }
}
