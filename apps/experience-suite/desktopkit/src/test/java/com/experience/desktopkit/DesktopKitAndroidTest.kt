package com.experience.desktopkit

import android.app.Application
import android.provider.Settings
import androidx.test.core.app.ApplicationProvider
import com.experience.desktopkit.logic.DeviceName
import com.experience.desktopkit.logic.Palette
import com.experience.desktopkit.logic.ResetOutcome
import com.experience.desktopkit.logic.RootGrant
import com.experience.desktopkit.logic.ThemeOverlay
import com.experience.desktopkit.logic.WallpaperRenderer
import com.experience.desktopkit.system.DesktopKit
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf

/** Robolectric: the Android side (Settings.Secure / Settings.Global, permission check, bitmap). */
@RunWith(RobolectricTestRunner::class)
class DesktopKitAndroidTest {
    private val app: Application = ApplicationProvider.getApplicationContext()
    private val kit = DesktopKit(app) { 42L }

    @Test fun permissionIsCheckedAtRuntime() {
        assertFalse(kit.canWriteSecureSettings())
        shadowOf(app).grantPermissions(RootGrant.PERMISSION)
        assertTrue(kit.canWriteSecureSettings())
    }

    @Test fun accentMergesAndResets() {
        val before = """{"android.theme.customization.font":"com.example.font"}"""
        Settings.Secure.putString(app.contentResolver, ThemeOverlay.SETTING, before)
        kit.applyAccent(Palette.ACCENTS[2].seed)
        val o = JSONObject(Settings.Secure.getString(app.contentResolver, ThemeOverlay.SETTING))
        assertEquals("006A60", o.getString(ThemeOverlay.KEY_SYSTEM_PALETTE))
        assertEquals("com.example.font", o.getString("android.theme.customization.font"))
        assertEquals(42L, o.getLong(ThemeOverlay.KEY_TIMESTAMP))
        assertEquals(Palette.ACCENTS[2].seed, kit.currentAccentSeed())
        assertEquals(ResetOutcome.RESTORED, kit.theme.reset())
        assertEquals(before, Settings.Secure.getString(app.contentResolver, ThemeOverlay.SETTING))
        assertNull(kit.currentAccentSeed())
    }

    @Test fun deviceNameIsGlobalDeviceNameAndResets() {
        Settings.Global.putString(app.contentResolver, Settings.Global.DEVICE_NAME, "Laptop")
        kit.applyDeviceName(DeviceName.validate("  Experience UI Desktop ") as DeviceName.Result.Valid)
        assertEquals("Experience UI Desktop", Settings.Global.getString(app.contentResolver, "device_name"))
        // A new instance (app restarted) still knows the saved value.
        assertEquals(ResetOutcome.RESTORED, DesktopKit(app).deviceName.reset())
        assertEquals("Laptop", kit.currentDeviceName())
    }

    @Test fun resetAllNeedsThePermissionForSettings() {
        kit.applyDeviceName(DeviceName.Result.Valid("Experience UI Desktop"))
        val denied = kit.resetAll()
        assertNull(denied.deviceName)
        assertTrue(denied.error!!.contains("WRITE_SECURE_SETTINGS"))
        shadowOf(app).grantPermissions(RootGrant.PERMISSION)
        val r = kit.resetAll()
        assertEquals(ResetOutcome.RESTORED, r.deviceName)
        assertNull(r.error)
    }

    @Test fun wallpaperBitmapHasTheRenderedSize() {
        val size = kit.wallpaperSize()
        assertTrue(size.width in 1..3840 && size.height in 1..3840)
        val bmp = kit.renderWallpaper(WallpaperRenderer.Size(64, 36))
        assertEquals(64, bmp.width)
        assertEquals(36, bmp.height)
    }
}
