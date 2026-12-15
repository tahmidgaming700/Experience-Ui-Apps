package com.experience.notes.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusDirection
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusProperties
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.semantics.Role
import com.experience.design.tv.LocalIsTv
import com.experience.design.tv.tvFocusRing
import kotlinx.coroutines.delay

/*
 * D-pad support for Notes on Android TV. Everything here is a no-op off TV
 * (LocalIsTv is false), so phones and tablets behave exactly as before.
 *
 * Text fields are the hard part on a remote. Compose gives focus to the first focusable
 * element when the window gains focus without touch, which in Notes was the search field.
 * A focused (String-based) TextField starts an input session and opens the keyboard (in
 * Compose 1.7 KeyboardOptions.showKeyboardOnFocus only applies to the TextFieldState
 * fields), and the open keyboard then takes every D-pad key, so focus never left the
 * field. Compose's own D-pad handling for text fields also ignores keys from virtual
 * devices and from remotes that do not report SOURCE_DPAD.
 *
 * So on TV a text field sits in a [TvTextFieldHost]: D-pad focus stops on the host like on
 * a button (with the TV focus indication) and passes on with the arrows; CENTER enters the
 * field and opens the keyboard; while editing, BACK (once the keyboard is closed), UP/DOWN
 * or the keyboard's action key leave the field again. Screens give initial focus to an
 * actionable element, never to a text field.
 */

/**
 * Hosts a text field. Off TV it only calls [content] with [modifier]. On TV see the file
 * comment; [content] gets the modifier for the field and a `done` action (close the
 * keyboard, return focus to the host) for the keyboard's action key.
 *
 * @param focusRequester TV only: requests focus on the host (not on the field).
 * @param startEditing TV only: enter the field (keyboard open) when this becomes true.
 * @param onStartedEditing TV only: called once [startEditing] has been acted on.
 */
@Composable
fun TvTextFieldHost(
    modifier: Modifier,
    shape: Shape,
    focusRequester: FocusRequester? = null,
    startEditing: Boolean = false,
    onStartedEditing: () -> Unit = {},
    content: @Composable (fieldModifier: Modifier, done: () -> Unit) -> Unit,
) {
    if (!LocalIsTv.current) {
        content(modifier) {}
        return
    }
    var editing by remember { mutableStateOf(false) }
    var fieldFocused by remember { mutableStateOf(false) }
    val host = focusRequester ?: remember { FocusRequester() }
    val field = remember { FocusRequester() }
    val keyboard = LocalSoftwareKeyboardController.current
    val focusManager = LocalFocusManager.current
    var returnToHost by remember { mutableIntStateOf(0) }

    fun done() {
        keyboard?.hide()
        editing = false
        returnToHost++
    }
    LaunchedEffect(editing) {
        if (editing) {
            field.requestFocusSoon()
            keyboard?.show()
        }
    }
    LaunchedEffect(returnToHost) { if (returnToHost > 0) host.requestFocusSoon() }
    LaunchedEffect(startEditing) {
        if (startEditing) { editing = true; onStartedEditing() }
    }

    Box(
        modifier
            .focusRequester(host)
            .tvFocusRing(shape, 1.02f)
            .focusProperties { canFocus = !editing }
            .clickable(role = Role.Button) { editing = true },
    ) {
        content(
            Modifier
                .fillMaxWidth()
                .focusRequester(field)
                .focusProperties { canFocus = editing }
                .onFocusChanged {
                    // Focus left the field (an arrow, the action key, a click elsewhere).
                    if (fieldFocused && !it.isFocused) { editing = false; keyboard?.hide() }
                    fieldFocused = it.isFocused
                }
                .onPreviewKeyEvent { e ->
                    // Only reached while the keyboard is closed: an open keyboard takes the keys.
                    when (e.key) {
                        Key.Back -> { if (e.type == KeyEventType.KeyUp) done(); true }
                        Key.DirectionCenter -> { if (e.type == KeyEventType.KeyUp) keyboard?.show(); true }
                        Key.DirectionUp -> e.type == KeyEventType.KeyDown && focusManager.moveFocus(FocusDirection.Up)
                        Key.DirectionDown -> e.type == KeyEventType.KeyDown && focusManager.moveFocus(FocusDirection.Down)
                        else -> false   // LEFT/RIGHT move the cursor
                    }
                },
            ::done,
        )
    }
}

/**
 * Requests focus on this requester, retrying for a few frames while the target is not yet
 * attached (lazy items are composed a frame late). Returns whether focus was requested.
 */
suspend fun FocusRequester.requestFocusSoon(): Boolean {
    repeat(10) {
        if (runCatching { requestFocus() }.isSuccess) return true
        delay(32)
    }
    return false
}
