package com.experience.glide

import com.experience.glide.model.AppEntry
import com.experience.glide.model.AppList
import com.experience.glide.model.Dial
import com.experience.glide.model.Favourites
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Locale
import kotlin.math.hypot

class ModelTest {
    private fun apps(vararg names: String) = names.map { AppEntry("$it/0", it, it) }

    @Test fun `apps sort by name in the language's order`() {
        val sorted = AppList.sorted(apps("zebra", "Éclair", "apple", "Files"), Locale.FRENCH)
        assertEquals(listOf("apple", "Éclair", "Files", "zebra"), sorted.map { it.label })
    }

    @Test fun `search puts word starts first and ignores accents`() {
        val found = AppList.search(apps("Webcam", "My Camera", "Caméra", "Files"), "cam")
        assertEquals(listOf("My Camera", "Caméra", "Webcam"), found.map { it.label })
        assertEquals(4, AppList.search(apps("a", "b", "c", "d"), "  ").size)
    }

    @Test fun `favourites keep order, refuse doubles and stop at the dial's size`() {
        var f = Favourites()
        (1..9).forEach { f = f.add("app$it") }
        assertEquals(Dial.CAPACITY, f.ids.size)
        assertEquals(f, f.add("app1"))
        assertEquals(f, Favourites.decode(f.encode()))
        assertEquals("app2", f.remove("app1").ids.first())
        assertEquals(Favourites(), Favourites.decode(""))
    }

    @Test fun `a full dial fits a 360 dp screen without overlaps, on both hands`() {
        // Same numbers as HomeView, in dp: corner 38 from the side, radius width - 76, touch size 58.
        for (left in listOf(false, true)) {
            val points = Dial.place(Dial.CAPACITY, 284f, if (left) 38f else 322f, 700f, left)
            assertTrue(points.all { it.x - 29 >= 0 && it.x + 29 <= 360 && it.y + 29 <= 744 })
            points.zipWithNext { a, b -> assertTrue(hypot(a.x - b.x, a.y - b.y) >= 58f) }
        }
    }
}
