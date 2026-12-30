package com.experience.glide

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.LauncherApps
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.drawable.AdaptiveIconDrawable
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.InsetDrawable
import android.os.Looper
import android.os.Process
import android.os.SystemClock
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import androidx.test.core.app.ApplicationProvider
import com.experience.glide.ui.AppCell
import com.experience.glide.ui.AppsView
import com.experience.glide.ui.HomeView
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowChoreographer
import java.io.File
import java.time.Duration

/**
 * Drives the real activity with touches, on Android 11 and 13, at the Huawei Y9 2019's screen size.
 * With EXPERIENCE_PREVIEW_DIR set it also writes a picture of each panel.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [30, 33], qualifiers = "w360dp-h780dp-port-xxhdpi", shadows = [FakeLauncherInfo::class, FakeLauncherApps::class])
class GlideActivityTest {
    private val context: Context = ApplicationProvider.getApplicationContext()
    private lateinit var controller: ActivityController<GlideActivity>
    private val activity get() = controller.get()
    private val shell get() = activity.shell
    private val names = listOf(
        "Phone", "Messages", "Browser", "Camera", "Gallery", "Settings", "Music", "Files", "Clock", "Calendar", "Notes",
        "Calculator", "Maps", "Mail", "Weather", "Wallet", "Health", "Translate", "Podcasts", "Drive", "News", "Books",
        "Recorder", "Radio", "Contacts", "Converter", "Desktop", "Updater", "Store", "Sheets", "Games", "Fitness",
    )

    @Before fun open() {
        val launcherApps = shadowOf(context.getSystemService(LauncherApps::class.java))
        names.forEachIndexed { i, name ->
            val component = ComponentName("test.${name.lowercase()}", "test.Main")
            launcherApps.addActivity(Process.myUserHandle(), FakeLauncherInfo.create(component, name, icon(i)))
        }
        context.getSharedPreferences("glide", 0).edit()
            .putString("favourites", names.take(7).joinToString("\n") { "test.${it.lowercase()}/test.Main/0" }).commit()
        controller = Robolectric.buildActivity(GlideActivity::class.java).setup()
        settle()
    }

    @After fun close() {
        controller.pause().stop().destroy()
    }

    private fun icon(i: Int): AdaptiveIconDrawable {
        val glyph = GradientDrawable().apply { shape = if (i % 3 == 0) GradientDrawable.OVAL else GradientDrawable.RECTANGLE; setColor(Color.WHITE); cornerRadius = i % 4 * 12f }
        return AdaptiveIconDrawable(ColorDrawable(Color.HSVToColor(floatArrayOf(i * 47f % 360, 0.55f, 0.8f))), InsetDrawable(glyph, 0.36f))
    }

    private fun settle(ms: Long = 1500) {
        repeat(3) {
            Thread.sleep(30) // the background thread that lists apps and draws icons
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(ms / 3))
        }
    }

    private fun swipe(fromY: Float, toY: Float, x: Float = shell.width / 2f, steps: Int = 8) {
        val down = SystemClock.uptimeMillis()
        fun send(action: Int, y: Float) = MotionEvent.obtain(down, SystemClock.uptimeMillis(), action, x, y, 0).also { shell.dispatchTouchEvent(it); it.recycle() }
        send(MotionEvent.ACTION_DOWN, fromY)
        for (i in 1..steps) {
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(16))
            send(MotionEvent.ACTION_MOVE, fromY + (toY - fromY) * i / steps)
        }
        send(MotionEvent.ACTION_UP, toY)
    }

    private fun <T : View> find(type: Class<T>, root: View = shell): List<T> =
        (if (type.isInstance(root)) listOf(type.cast(root)!!) else emptyList()) +
            if (root is ViewGroup) (0 until root.childCount).flatMap { find(type, root.getChildAt(it)) } else emptyList()

    private fun picture(name: String) {
        val dir = System.getenv("EXPERIENCE_PREVIEW_DIR") ?: return
        val bitmap = Bitmap.createBitmap(shell.width, shell.height, Bitmap.Config.ARGB_8888)
        shell.rootView.draw(Canvas(bitmap))
        File(dir).mkdirs()
        File(dir, "glide_${name}_sdk${android.os.Build.VERSION.SDK_INT}.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    @Test fun `home shows the dial with loaded icons`() {
        val cells = find(AppCell::class.java, find(HomeView::class.java).single())
        assertEquals(names.take(7), cells.map { it.contentDescription })
        cells.forEach { assertNotNull("${it.contentDescription} has no icon", it.icon) }
        picture("home")
    }

    @Test fun `swipe up opens all apps, swipe down at the top goes home`() {
        swipe(1800f, 1200f)
        settle()
        assertEquals(1f, shell.position, 0f)
        assertEquals(names.size, find(AppCell::class.java, find(AppsView::class.java).single()).size)
        picture("apps")
        swipe(900f, 1600f)
        settle()
        assertEquals(0f, shell.position, 0f)
    }

    /** A phone that stutters delivers a whole swipe as one late move, with no usable speed. */
    @Test fun `a swipe that arrives in one piece still counts`() {
        val down = SystemClock.uptimeMillis()
        fun send(action: Int, y: Float, after: Long) =
            MotionEvent.obtain(down, down + after, action, 540f, y, 0).also { shell.dispatchTouchEvent(it); it.recycle() }
        send(MotionEvent.ACTION_DOWN, 1800f, 0)
        send(MotionEvent.ACTION_MOVE, 1000f, 400)
        send(MotionEvent.ACTION_UP, 1000f, 600)
        settle()
        assertEquals(1f, shell.position, 0f)
    }

    @Test fun `a scrolled list scrolls back before the panel closes`() {
        shell.goTo(1)
        settle()
        swipe(1900f, 700f)
        settle(6000)
        assertEquals(1f, shell.position, 0f)
        picture("apps_scrolled")
        swipe(900f, 1100f)
        settle(6000)
        assertEquals("the first swipe down only scrolls", 1f, shell.position, 0f)
    }

    @Test fun `swipe down opens controls, swipe up closes them`() {
        swipe(700f, 1400f)
        settle()
        assertEquals(-1f, shell.position, 0f)
        picture("controls")
        swipe(1400f, 700f)
        settle()
        assertEquals(0f, shell.position, 0f)
    }

    @Test fun `a short slow drag falls back home`() {
        swipe(1800f, 1500f, steps = 60)
        assertTrue(shell.position > 0f)
        settle()
        assertEquals(0f, shell.position, 0f)
    }

    @Test fun `tapping an icon starts the app and home button returns`() {
        val cell = find(AppCell::class.java, find(HomeView::class.java).single()).first()
        val x = cell.left + cell.width / 2f
        swipe(cell.top + cell.height / 2f, cell.top + cell.height / 2f, x, steps = 1)
        settle()
        val started = FakeLauncherApps.started
        assertEquals("test.phone", started?.packageName)
        shell.goTo(1)
        settle()
        controller.newIntent(Intent(Intent.ACTION_MAIN))
        settle()
        assertEquals(0f, shell.position, 0f)
    }

    @Test fun `a panel caught in flight follows the finger`() {
        ShadowChoreographer.setPaused(true)
        ShadowChoreographer.setFrameDelay(Duration.ofMillis(16))
        shell.goTo(1)
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(60))
        val caught = shell.position
        assertTrue("$caught", caught > 0f && caught < 1f)
        val down = SystemClock.uptimeMillis()
        val event = MotionEvent.obtain(down, down, MotionEvent.ACTION_DOWN, 500f, 1500f, 0)
        shell.dispatchTouchEvent(event)
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(300))
        assertEquals(caught, shell.position, 0f)
        event.action = MotionEvent.ACTION_CANCEL
        shell.dispatchTouchEvent(event)
        val trace = List(12) { shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100)); shell.position }
        assertTrue("caught at $caught, then $trace", trace.last() == 0f)
    }

    @Test fun `typing in search filters the list`() {
        shell.goTo(1)
        settle()
        find(EditText::class.java).single().setText("ca")
        settle()
        val shown = find(AppCell::class.java, find(AppsView::class.java).single()).filter { it.visibility == View.VISIBLE }
        assertEquals(setOf("Camera", "Calendar", "Calculator", "Podcasts"), shown.map { it.contentDescription }.toSet())
        picture("search")
    }

    @Test fun `left-handed dial mirrors`() {
        find(HomeView::class.java).single().leftHand = true
        settle()
        val cells = find(AppCell::class.java, find(HomeView::class.java).single())
        assertTrue(cells.first().left > cells.last().left)
        assertTrue(cells.all { it.left >= 0 && it.right <= shell.width })
        picture("left")
    }
}
