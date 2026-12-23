package com.experience.updater

import android.app.Application
import com.experience.updater.desktop.DesktopCheckJob
import com.experience.updater.desktop.DesktopModel
import com.experience.updater.download.DownloadService
import com.experience.updater.system.DeviceInfo

class UpdaterApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        DownloadService.createChannel(this)
        // Experience Desktop OS mode only: its notification channel and the daily check.
        if (DeviceInfo.desktop != null) {
            DesktopModel.createChannel(this)
            DesktopCheckJob.sync(this)
        }
    }
}
