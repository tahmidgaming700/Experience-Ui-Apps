package com.experience.updater

import android.app.Application
import com.experience.updater.download.DownloadService

class UpdaterApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        DownloadService.createChannel(this)
    }
}
