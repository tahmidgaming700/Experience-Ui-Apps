package com.experience.faceunlock.service

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.experience.faceunlock.FacePrefs
import com.experience.faceunlock.store.SecureTemplateStore

/** Re-arms the screen-on watcher after a reboot, only if face unlock is enabled and enrolled. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED) return
        if (FacePrefs(context).enabled && SecureTemplateStore(context).isEnrolled()) {
            ScreenUnlockService.start(context)
        }
    }
}
