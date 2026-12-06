package com.experience.notes

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.view.KeyEvent
import android.view.View
import android.view.inputmethod.InputMethodManager
import androidx.compose.ui.input.key.KeyEvent as ComposeKeyEvent
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsFocused
import androidx.compose.ui.test.assertIsNotFocused
import androidx.compose.ui.test.hasAnyDescendant
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isFocused
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performKeyPress
import androidx.compose.ui.test.performTextInput
import androidx.test.platform.app.InstrumentationRegistry
import com.experience.notes.data.NotesRepository
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.RuleChain
import org.junit.rules.TestRule
import org.junit.runner.Description
import org.junit.runner.RunWith
import org.junit.runners.model.Statement
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.io.FileOutputStream

/**
 * Notes driven with the D-pad on a 1080p TV (960x540dp, television UI mode), the way the
 * emulator test drives it: key events from a virtual device (like `adb shell input
 * keyevent`), dispatched through the activity, in non-touch mode.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [30], qualifiers = "w960dp-h540dp-land-television-xhdpi")
class TvDpadTest {
    private val compose = createAndroidComposeRule<MainActivity>()

    /** Fresh repository (the app keeps a process-wide one) and non-touch mode, before launch. */
    private val setUp = TestRule { base: Statement, _: Description ->
        object : Statement() {
            override fun evaluate() {
                resetRepository()
                InstrumentationRegistry.getInstrumentation().setInTouchMode(false)
                base.evaluate()
            }
        }
    }

    @get:Rule val rules: RuleChain = RuleChain.outerRule(setUp).around(compose)

    /**
     * One key press (down + up) from a virtual device, like `adb shell input keyevent`,
     * delivered to the Compose root the way the focused window delivers it. Robolectric
     * gives no view focus to the host (ViewRootImpl does on a device), so the events go to
     * the root's key dispatch through the public `performKeyPress` test API. A BACK that
     * Compose does not consume goes to the activity's OnBackPressedDispatcher, as
     * Activity.onKeyUp does on a device.
     */
    private fun press(code: Int) {
        val root = compose.onAllNodes(isRoot()).onFirst()
        val down = root.performKeyPress(ComposeKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, code)))
        val up = root.performKeyPress(ComposeKeyEvent(KeyEvent(KeyEvent.ACTION_UP, code)))
        if (code == KeyEvent.KEYCODE_BACK && !down && !up) {
            compose.runOnUiThread { compose.activity.onBackPressedDispatcher.onBackPressed() }
        }
        compose.waitForIdle()
    }

    private fun keyboardVisible(): Boolean {
        val imm = compose.activity.getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager
        return shadowOf(imm).isSoftInputVisible
    }

    /** A text field being edited (it holds focus itself). */
    private val focusedField = isFocused() and hasSetTextAction()
    /** The TV host of the text field showing [text], focused (the field is not being edited). */
    private fun hostFocused(text: String) = isFocused() and hasAnyDescendant(hasSetTextAction() and hasText(text))
    private fun exists(m: SemanticsMatcher) = compose.onAllNodes(m).fetchSemanticsNodes().isNotEmpty()
    private fun newNoteFocused() = compose.onAllNodes(newNote and isFocused(), useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()
    private fun noFocusedField() = compose.onNode(focusedField).assertDoesNotExist()
    private val editorOpen = hasContentDescription("Close note")
    private fun waitFocused(text: String) = compose.waitUntil(5_000) {
        exists(hasText(text) and SemanticsMatcher.expectValue(SemanticsProperties.Focused, true))
    }

    @Test fun dpadCreateEditLeaveAndReopen() {
        // Opens with focus on "New note" (the list is empty), not on the search field, and
        // without the keyboard.
        compose.waitUntil(5_000) { newNoteFocused() }
        noFocusedField()
        assertFalse("keyboard shown at launch", keyboardVisible())
        snapshot("notes_tv_launch")

        // RIGHT stops on the search field next to it without entering it: no keyboard, and
        // the D-pad moves on (the emulator run was stuck in this field with the keyboard up).
        press(KeyEvent.KEYCODE_DPAD_RIGHT)
        assertTrue("RIGHT did not reach the search field", exists(hostFocused("Search notes")))
        noFocusedField()
        assertFalse("keyboard opened on focus", keyboardVisible())
        press(KeyEvent.KEYCODE_DPAD_DOWN)
        assertFalse("DOWN did not leave the search field", exists(hostFocused("Search notes")))

        // UP, LEFT back to "New note"; CENTER creates a note and the editor opens on its title.
        press(KeyEvent.KEYCODE_DPAD_UP)
        assertTrue("UP did not return to the search field", exists(hostFocused("Search notes")))
        press(KeyEvent.KEYCODE_DPAD_LEFT)
        assertTrue("LEFT did not reach New note", newNoteFocused())
        press(KeyEvent.KEYCODE_DPAD_CENTER)
        compose.waitUntil(5_000) { exists(hostFocused("Title")) }
        noFocusedField()
        assertFalse("keyboard opened with the editor", keyboardVisible())

        // CENTER enters the title with the keyboard; type; DOWN leaves it for the body.
        press(KeyEvent.KEYCODE_DPAD_CENTER)
        compose.waitUntil(5_000) { exists(focusedField and hasText("Title")) }
        assertTrue("CENTER did not open the keyboard", keyboardVisible())
        compose.onNode(focusedField).performTextInput("Groceries")
        press(KeyEvent.KEYCODE_DPAD_DOWN)
        snapshot("notes_tv_editor_body_focus")
        assertTrue("DOWN did not move to the body", exists(hostFocused("Note")))
        noFocusedField()

        // UP to the title, CENTER to edit, BACK (keyboard closed) leaves editing only.
        press(KeyEvent.KEYCODE_DPAD_UP)
        assertTrue(exists(hostFocused("Groceries")))
        press(KeyEvent.KEYCODE_DPAD_CENTER)
        compose.waitUntil(5_000) { exists(focusedField and hasText("Groceries")) }
        press(KeyEvent.KEYCODE_BACK)
        compose.waitUntil(5_000) { exists(hostFocused("Groceries")) }
        noFocusedField()
        assertFalse("keyboard still open after leaving the field", keyboardVisible())
        assertTrue("BACK while editing closed the editor", exists(editorOpen))

        // UP reaches the toolbar; LEFT walks along it to the close button.
        press(KeyEvent.KEYCODE_DPAD_UP)
        assertFalse(exists(hostFocused("Groceries")))
        val toolbar = listOf("Close note", "Pin note", "Unpin note", "Note colour", "Archive note", "More options")
        assertTrue("UP did not reach the toolbar", toolbar.any { exists(isFocused() and hasAnyDescendant(hasContentDescription(it))) || exists(isFocused() and hasContentDescription(it)) })
        repeat(5) { if (!exists(isFocused() and hasContentDescription("Close note"))) press(KeyEvent.KEYCODE_DPAD_LEFT) }
        assertTrue("LEFT did not reach Close note", exists(isFocused() and hasContentDescription("Close note")))

        // BACK leaves the editor; focus returns to the note's card.
        press(KeyEvent.KEYCODE_BACK)
        compose.waitUntil(5_000) { !exists(editorOpen) }
        waitFocused("Groceries")
        compose.onNodeWithText("Groceries").assertIsFocused()

        // CENTER on the card opens it again on its title; BACK closes it again.
        press(KeyEvent.KEYCODE_DPAD_CENTER)
        compose.waitUntil(5_000) { exists(hostFocused("Groceries")) }
        press(KeyEvent.KEYCODE_BACK)
        compose.waitUntil(5_000) { !exists(editorOpen) }
        waitFocused("Groceries")
        assertEquals(1, NotesRepository.get(compose.activity).list(com.experience.notes.data.NoteFilter.NOTES).size)
        snapshot("notes_tv_list_focus")
    }

    @Test fun closingADiscardedNewNoteReturnsToNewNoteAndASavedOneToItsCard() {
        // Open an existing note and close it: focus is on its card.
        compose.waitUntil(5_000) { newNoteFocused() }
        press(KeyEvent.KEYCODE_DPAD_CENTER)
        compose.waitUntil(5_000) { exists(hostFocused("Title")) }
        press(KeyEvent.KEYCODE_DPAD_CENTER)
        compose.waitUntil(5_000) { exists(focusedField and hasText("Title")) }
        compose.onNode(focusedField).performTextInput("First")
        press(KeyEvent.KEYCODE_BACK) // leave the field
        press(KeyEvent.KEYCODE_BACK) // leave the editor
        compose.waitUntil(5_000) { !exists(editorOpen) }
        waitFocused("First")
        press(KeyEvent.KEYCODE_DPAD_CENTER)
        compose.waitUntil(5_000) { exists(hostFocused("First")) }
        press(KeyEvent.KEYCODE_BACK)
        compose.waitUntil(5_000) { !exists(editorOpen) }
        waitFocused("First")

        // A new note closed empty is discarded: focus goes back to "New note", not to the
        // note opened before it.
        repeat(3) { if (!newNoteFocused()) press(KeyEvent.KEYCODE_DPAD_UP) }
        assertTrue("UP did not reach New note", newNoteFocused())
        press(KeyEvent.KEYCODE_DPAD_CENTER)
        compose.waitUntil(5_000) { exists(hostFocused("Title")) }
        press(KeyEvent.KEYCODE_BACK)
        compose.waitUntil(5_000) { !exists(editorOpen) }
        compose.waitUntil(5_000) { newNoteFocused() }
        assertEquals(1, NotesRepository.get(compose.activity).list(com.experience.notes.data.NoteFilter.NOTES).size)

        // A new note typed in and closed right away returns to its own card (saved on close).
        press(KeyEvent.KEYCODE_DPAD_CENTER)
        compose.waitUntil(5_000) { exists(hostFocused("Title")) }
        press(KeyEvent.KEYCODE_DPAD_CENTER)
        compose.waitUntil(5_000) { exists(focusedField and hasText("Title")) }
        compose.onNode(focusedField).performTextInput("Second")
        press(KeyEvent.KEYCODE_BACK)
        press(KeyEvent.KEYCODE_BACK)
        compose.waitUntil(5_000) { !exists(editorOpen) }
        waitFocused("Second")
        assertEquals(2, NotesRepository.get(compose.activity).list(com.experience.notes.data.NoteFilter.NOTES).size)
    }

    @Test fun firstKeyMovesFocusLikeTheEmulatorCheck() {
        // tv-runtime-smoke.sh: DOWN, else RIGHT, UP, LEFT must move focus within the app.
        compose.waitUntil(5_000) { newNoteFocused() }
        val moved = listOf(KeyEvent.KEYCODE_DPAD_DOWN, KeyEvent.KEYCODE_DPAD_RIGHT, KeyEvent.KEYCODE_DPAD_UP, KeyEvent.KEYCODE_DPAD_LEFT)
            .any { k ->
                press(k)
                !newNoteFocused() &&
                    compose.onAllNodes(isFocused()).fetchSemanticsNodes().isNotEmpty()
            }
        assertTrue("no D-pad key moved focus off New note", moved)
    }

    /** Writes the screen to $EXPERIENCE_PREVIEW_DIR when set (for people to look at). */
    private fun snapshot(name: String) {
        val dir = System.getenv("EXPERIENCE_PREVIEW_DIR") ?: return
        val decor: View = compose.activity.window.decorView
        val bmp = Bitmap.createBitmap(decor.width, decor.height, Bitmap.Config.ARGB_8888)
        compose.runOnUiThread { decor.draw(Canvas(bmp)) }
        File(dir).mkdirs()
        FileOutputStream(File(dir, "$name.png")).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }
}

/** Phone: none of the TV focus handling applies. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [30])
class PhoneFocusTest {
    private val compose = createAndroidComposeRule<MainActivity>()
    private val setUp = TestRule { base: Statement, _: Description ->
        object : Statement() { override fun evaluate() { resetRepository(); base.evaluate() } }
    }
    @get:Rule val rules: RuleChain = RuleChain.outerRule(setUp).around(compose)

    @Test fun nothingIsFocusedAndTheEditorDoesNotGrabFocus() {
        compose.waitUntil(5_000) { compose.onAllNodes(newNote, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty() }
        compose.onNode(newNote, useUnmergedTree = true).assertIsNotFocused()
        compose.onNode(newNote, useUnmergedTree = true).performClick()
        compose.waitUntil(5_000) { compose.onAllNodes(hasSetTextAction() and hasText("Title")).fetchSemanticsNodes().isNotEmpty() }
        compose.onNode(hasSetTextAction() and hasText("Title")).assertIsNotFocused()
    }
}

/** The "New note" FAB (its label sits under clearAndSetSemantics, so match a descendant). */
internal val newNote = hasClickAction() and hasAnyDescendant(hasText("New note"))

/** The app keeps one repository per process; give each test a fresh in-memory one. */
internal fun resetRepository() {
    val ctx = androidx.test.core.app.ApplicationProvider.getApplicationContext<Context>()
    val field = NotesRepository::class.java.getDeclaredField("instance")
    field.isAccessible = true
    field.set(null, NotesRepository(com.experience.notes.data.NotesDatabase(ctx, null)))
}
