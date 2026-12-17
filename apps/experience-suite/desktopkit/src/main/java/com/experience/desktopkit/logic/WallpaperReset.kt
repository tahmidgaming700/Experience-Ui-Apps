package com.experience.desktopkit.logic

/**
 * Which wallpapers Reset clears. The previous wallpaper cannot be read back reliably (an app may
 * not read another app's wallpaper file), so Reset does not restore it: WallpaperManager.clear()
 * returns the system default wallpaper. To avoid wiping a wallpaper the user chose later, Reset
 * only clears a destination that still shows the wallpaper Desktop Kit set.
 *
 * Lock screen sharing the home wallpaper (lock id -1, the usual result of setBitmap with
 * FLAG_SYSTEM | FLAG_LOCK): both destinations are cleared in ONE clear(FLAG_SYSTEM | FLAG_LOCK)
 * call. Clearing FLAG_SYSTEM alone while the lock screen shares a static home wallpaper makes
 * WallpaperManagerService first migrate that wallpaper to a separate lock-only entry (AOSP
 * android15-release, WallpaperManagerService.clearWallpaperLocked ->
 * migrateStaticSystemToLockWallpaperLocked), which would leave Desktop Kit's wallpaper on the
 * lock screen after Reset. That migration keeps the wallpaper id, so a lock id equal to our home
 * id is still ours.
 */
object WallpaperReset {
    /** WallpaperManager.getWallpaperId for FLAG_SYSTEM and FLAG_LOCK (-1: none / same as home). */
    data class Ids(val system: Int, val lock: Int)

    data class Plan(val clearSystem: Boolean, val clearLock: Boolean) {
        val any: Boolean get() = clearSystem || clearLock
    }

    /**
     * [recorded]: ids right after Desktop Kit set its wallpaper (null: never set). [current]: ids
     * now (null: could not be read; then nothing is cleared, so a wallpaper the user chose later
     * is never wiped. The caller handles ids that were not readable when the wallpaper was set).
     */
    fun plan(recorded: Ids?, current: Ids?): Plan {
        if (recorded == null || current == null) return Plan(clearSystem = false, clearLock = false)
        val system = recorded.system >= 0 && current.system == recorded.system
        // Our lock wallpaper: its own id, or our home id when the lock screen shared it.
        val ourLock = if (recorded.lock >= 0) recorded.lock else recorded.system
        val lock = if (current.lock < 0) {
            // The lock screen shows the home wallpaper: ours exactly when home is ours.
            system
        } else {
            ourLock >= 0 && current.lock == ourLock
        }
        return Plan(system, lock)
    }
}
