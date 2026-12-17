package com.experience.desktopkit

import com.experience.desktopkit.logic.DeviceName
import com.experience.desktopkit.logic.Palette
import com.experience.desktopkit.logic.ResetOutcome
import com.experience.desktopkit.logic.SettingSlot
import com.experience.desktopkit.logic.Snapshot
import com.experience.desktopkit.logic.SnapshotStore
import com.experience.desktopkit.logic.ThemeOverlay
import com.experience.desktopkit.logic.TrackedSetting
import com.experience.desktopkit.logic.WallpaperReset
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/** Plain JUnit: device-name validation, Apply / Reset semantics, wallpaper reset plan. */
class SettingsLogicTest {
    private class FakeSlot(var value: String?) : SettingSlot {
        var writes = 0
        var refuse = false
        override fun read() = value
        override fun write(value: String?) {
            if (refuse) throw SecurityException("no WRITE_SECURE_SETTINGS")
            writes++
            this.value = value
        }
    }

    private class FakeStore : SnapshotStore {
        var s: Snapshot? = null
        override fun load() = s
        override fun save(snapshot: Snapshot?) { s = snapshot }
    }

    // ---- device name ----

    @Test fun deviceNameIsTrimmed() {
        assertEquals(DeviceName.Result.Valid("Experience UI Desktop"), DeviceName.validate("  Experience UI Desktop \u00A0 "))
        assertEquals(DeviceName.Result.Valid(DeviceName.DEFAULT), DeviceName.validate(DeviceName.DEFAULT))
    }

    @Test fun deviceNameLength() {
        assertTrue(DeviceName.validate("") is DeviceName.Result.Invalid)
        assertTrue(DeviceName.validate("    ") is DeviceName.Result.Invalid)
        assertTrue(DeviceName.validate("a") is DeviceName.Result.Valid)
        assertTrue(DeviceName.validate("x".repeat(64)) is DeviceName.Result.Valid)
        assertTrue(DeviceName.validate("x".repeat(65)) is DeviceName.Result.Invalid)
        // Counted in characters (code points), not UTF-16 units: 64 emoji are fine.
        assertTrue(DeviceName.validate("\uD83D\uDCBB".repeat(64)) is DeviceName.Result.Valid)
        assertTrue(DeviceName.validate("\uD83D\uDCBB".repeat(65)) is DeviceName.Result.Invalid)
        assertTrue(DeviceName.validate("  " + "y".repeat(64) + "  ") is DeviceName.Result.Valid)
    }

    @Test fun deviceNameRejectsControlCharacters() {
        listOf("a\nb", "a\tb", "a\u0000b", "a\u007Fb", "a\u0085b", "a\u2028b", "a\rb").forEach {
            assertTrue(it, DeviceName.validate(it) is DeviceName.Result.Invalid)
        }
        assertTrue(DeviceName.validate("Café Laptop – 2") is DeviceName.Result.Valid)
    }

    // ---- Apply / Reset ----

    @Test fun resetRestoresThePreviousValue() {
        val slot = FakeSlot("Old name")
        val t = TrackedSetting(slot, FakeStore())
        t.apply { "Experience UI Desktop" }
        assertEquals("Experience UI Desktop", slot.value)
        assertEquals(ResetOutcome.RESTORED, t.reset())
        assertEquals("Old name", slot.value)
        assertEquals(ResetOutcome.NOTHING, t.reset())
    }

    @Test fun resetRemovesAValueThatWasAbsent() {
        val slot = FakeSlot(null)
        val t = TrackedSetting(slot, FakeStore())
        t.apply { "Experience UI Desktop" }
        assertEquals(ResetOutcome.RESTORED, t.reset())
        assertNull(slot.value)
    }

    @Test fun applyingTwiceKeepsTheOriginalPreviousValue() {
        val slot = FakeSlot("Original")
        val t = TrackedSetting(slot, FakeStore())
        t.apply { "One" }
        t.apply { "Two" }
        assertEquals(ResetOutcome.RESTORED, t.reset())
        assertEquals("Original", slot.value)
    }

    @Test fun changedElsewhereIsLeftAlone() {
        val slot = FakeSlot("Original")
        val store = FakeStore()
        val t = TrackedSetting(slot, store)
        t.apply { "Ours" }
        slot.value = "User's own"
        assertEquals(ResetOutcome.LEFT_ALONE, t.reset())
        assertEquals("User's own", slot.value)
        assertNull(store.s)
        // Applying after an outside change: Reset returns to that newer value.
        t.apply { "Ours again" }
        assertEquals(ResetOutcome.RESTORED, t.reset())
        assertEquals("User's own", slot.value)
    }

    @Test fun refusedWriteSavesNoSnapshot() {
        val slot = FakeSlot("Original").apply { refuse = true }
        val store = FakeStore()
        val t = TrackedSetting(slot, store)
        try {
            t.apply { "Ours" }; fail("write should throw")
        } catch (_: SecurityException) {
        }
        assertNull(store.s)
        assertEquals("Original", slot.value)
    }

    @Test fun snapshotIsSavedBeforeTheWrite() {
        val store = FakeStore()
        val slot = object : SettingSlot {
            var value: String? = "Original"
            override fun read() = value
            override fun write(value: String?) {
                // A crash here must not lose the value Reset restores.
                assertEquals(Snapshot("Original", "Ours"), store.s)
                this.value = value
            }
        }
        TrackedSetting(slot, store).apply { "Ours" }
        assertEquals(Snapshot("Original", "Ours"), store.s)
    }

    @Test fun refusedWriteKeepsTheOldSnapshot() {
        val slot = FakeSlot("Original")
        val store = FakeStore()
        val t = TrackedSetting(slot, store)
        t.apply { "One" }
        slot.refuse = true
        try {
            t.apply { "Two" }; fail("write should throw")
        } catch (_: SecurityException) {
        }
        assertEquals(Snapshot("Original", "One"), store.s)
        assertEquals("One", slot.value)
        slot.refuse = false
        assertEquals(ResetOutcome.RESTORED, t.reset())
        assertEquals("Original", slot.value)
    }

    @Test fun crashBetweenSaveAndWriteIsHarmless() {
        // Snapshot on disk, write never happened (process died): the setting is unchanged.
        val slot = FakeSlot("Original")
        val store = FakeStore().apply { s = Snapshot("Original", "Ours") }
        val t = TrackedSetting(slot, store)
        assertEquals(ResetOutcome.LEFT_ALONE, t.reset())
        assertEquals("Original", slot.value)
        assertEquals(0, slot.writes)
        // And a later apply records the real current value as the previous one.
        store.s = Snapshot("Stale", "Ours")
        t.apply { "Ours" }
        assertEquals(Snapshot("Original", "Ours"), store.s)
    }

    private fun themeSetting(slot: FakeSlot, store: FakeStore) = TrackedSetting(slot, store) { cur ->
        if (ThemeOverlay.carriesExperienceAccent(cur)) ThemeOverlay.strip(cur, 99L) else null
    }

    @Test fun themeResetRestoresExactJson() {
        val before = """{"android.theme.customization.color_source":"home_wallpaper","android.theme.customization.font":"f"}"""
        val slot = FakeSlot(before)
        val t = themeSetting(slot, FakeStore())
        t.apply { ThemeOverlay.applyPreset(it, Palette.ACCENTS[0].seed, 1L) }
        t.apply { ThemeOverlay.applyPreset(it, Palette.ACCENTS[2].seed, 2L) }
        assertEquals("006A60", JSONObject(slot.value!!).getString(ThemeOverlay.KEY_SYSTEM_PALETTE))
        assertEquals(ResetOutcome.RESTORED, t.reset())
        assertEquals(before, slot.value)
    }

    @Test fun themeResetWithoutSnapshotDeletesOurKeys() {
        // e.g. app data cleared after applying: no saved value, so only our keys go.
        val slot = FakeSlot(ThemeOverlay.applyPreset("""{"android.theme.customization.font":"f"}""", Palette.ACCENTS[1].seed, 1L))
        val t = themeSetting(slot, FakeStore())
        assertTrue(t.hasChange())
        assertEquals(ResetOutcome.STRIPPED, t.reset())
        val o = JSONObject(slot.value!!)
        ThemeOverlay.OUR_KEYS.forEach { assertFalse(o.has(it)) }
        assertEquals("f", o.getString("android.theme.customization.font"))
    }

    @Test fun themeResetDoesNotTouchSomeoneElsesColour() {
        val other = """{"android.theme.customization.system_palette":"B1611C","android.theme.customization.color_source":"preset"}"""
        val slot = FakeSlot(other)
        val t = themeSetting(slot, FakeStore())
        assertFalse(t.hasChange())
        assertEquals(ResetOutcome.NOTHING, t.reset())
        assertEquals(other, slot.value)
        assertEquals(0, slot.writes)
    }

    @Test fun themeChangedElsewhereButStillOursIsStripped() {
        val slot = FakeSlot(null)
        val t = themeSetting(slot, FakeStore())
        t.apply { ThemeOverlay.applyPreset(it, Palette.ACCENTS[0].seed, 1L) }
        // Another app added a key after us; our preset is still there.
        slot.value = JSONObject(slot.value!!).put("android.theme.customization.font", "f").toString()
        assertEquals(ResetOutcome.STRIPPED, t.reset())
        val o = JSONObject(slot.value!!)
        assertFalse(o.has(ThemeOverlay.KEY_SYSTEM_PALETTE))
        assertEquals("f", o.getString("android.theme.customization.font"))
    }

    // ---- wallpaper reset plan ----

    @Test fun wallpaperResetClearsOnlyOurWallpaper() {
        val ours = WallpaperReset.Ids(system = 7, lock = 8)
        assertFalse(WallpaperReset.plan(null, ours).any)
        assertEquals(WallpaperReset.Plan(true, true), WallpaperReset.plan(ours, ours))
        assertEquals(WallpaperReset.Plan(false, true), WallpaperReset.plan(ours, WallpaperReset.Ids(9, 8)))
        assertEquals(WallpaperReset.Plan(true, false), WallpaperReset.plan(ours, WallpaperReset.Ids(7, 10)))
        // Ids not readable now: nothing is cleared (a later wallpaper of the user's is safe).
        assertEquals(WallpaperReset.Plan(false, false), WallpaperReset.plan(ours, null))
    }

    @Test fun wallpaperResetWithSharedLockClearsBothInOneCall() {
        // setBitmap(FLAG_SYSTEM | FLAG_LOCK) usually leaves the lock id at -1 (lock shares home).
        // Clearing FLAG_SYSTEM alone would make the service migrate our wallpaper to lock-only.
        val shared = WallpaperReset.Ids(system = 7, lock = -1)
        assertEquals(WallpaperReset.Plan(true, true), WallpaperReset.plan(shared, WallpaperReset.Ids(7, -1)))
        // The user set a new wallpaper for both: nothing of ours is left.
        assertEquals(WallpaperReset.Plan(false, false), WallpaperReset.plan(shared, WallpaperReset.Ids(9, -1)))
        // The user set a new home only: ours was migrated to lock-only (same id), clear just the lock.
        assertEquals(WallpaperReset.Plan(false, true), WallpaperReset.plan(shared, WallpaperReset.Ids(9, 7)))
        // The user set a separate lock wallpaper: clear just home (no migration, lock is separate).
        assertEquals(WallpaperReset.Plan(true, false), WallpaperReset.plan(shared, WallpaperReset.Ids(7, 10)))
        // Separate lock recorded, lock cleared elsewhere since (now shares our home): clear both.
        assertEquals(WallpaperReset.Plan(true, true), WallpaperReset.plan(WallpaperReset.Ids(7, 8), WallpaperReset.Ids(7, -1)))
        assertEquals(WallpaperReset.Plan(false, false), WallpaperReset.plan(shared, null))
    }
}
