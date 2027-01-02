package com.experience.faceunlock

import android.app.Application
import com.experience.faceunlock.service.ScreenUnlockService
import com.experience.faceunlock.store.SecureTemplateStore

class FaceUnlockApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        ScreenUnlockService.createChannel(this)
        // Start the screen-on watcher only if the owner enabled face unlock AND a face is enrolled.
        if (FacePrefs(this).enabled && SecureTemplateStore(this).isEnrolled()) {
            ScreenUnlockService.start(this)
        }
    }
}
