package com.experience.tvlauncher

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.os.Bundle
import android.widget.Toast

/**
 * "System update" in Android TV Settings resolves here (priority 2, above the treble
 * updater and GMS) and is forwarded to Experience Settings > System updates. The manifest
 * is chosen there, in one place (Updater.manifestUrl -> UpdateLogic.selectManifestUrl):
 * ro.experience.updater.uri on the TV GSI, else the TV manifest on any television
 * (leanback or the television UI mode). This activity does not pick a manifest of its own.
 * Lives in the TV home so the phone Settings' own filter (priority 1) is unchanged.
 */
class SystemUpdatesActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val forward = Intent(ACTION_SYSTEM_UPDATE_SETTINGS).setPackage(SETTINGS_PACKAGE)
        try {
            startActivity(forward)
        } catch (e: ActivityNotFoundException) {
            Toast.makeText(this, "Experience Settings is not installed", Toast.LENGTH_LONG).show()
        }
        finish()
    }

    companion object {
        /** Settings.ACTION_SYSTEM_UPDATE_SETTINGS (a hidden constant). */
        const val ACTION_SYSTEM_UPDATE_SETTINGS = "android.settings.SYSTEM_UPDATE_SETTINGS"
        const val SETTINGS_PACKAGE = "com.experience.settings"
    }
}
