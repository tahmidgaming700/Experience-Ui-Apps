package com.experience.updater.desktop

import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import com.experience.updater.system.DeviceInfo

/**
 * Starts the daily automatic check of Experience Desktop OS mode after the PC starts, so it runs
 * without Experience Updater having been opened once (a new installation, or an upgrade from 1.0).
 * Not exported: only the system's BOOT_COMPLETED reaches it. Scheduling is [DesktopCheckJob.sync]
 * (idempotent; also called from UpdaterApplication). On a phone it turns itself off for good, so
 * the phone updater is never started at boot again.
 */
class DesktopBootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        if (intent?.action != Intent.ACTION_BOOT_COMPLETED) return
        if (DeviceInfo.desktop != null) {
            DesktopCheckJob.sync(context)
        } else {
            runCatching {
                context.packageManager.setComponentEnabledSetting(
                    ComponentName(context, DesktopBootReceiver::class.java),
                    PackageManager.COMPONENT_ENABLED_STATE_DISABLED,
                    PackageManager.DONT_KILL_APP,
                )
            }
        }
    }
}
