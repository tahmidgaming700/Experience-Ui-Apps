package com.experience.faceunlock.service

import android.app.admin.DeviceAdminReceiver
import android.content.ComponentName
import android.content.Context

/**
 * Device-Admin receiver with an EMPTY policy set (see res/xml/device_admin.xml). Being an active
 * admin only lets the OS treat EarthOS Face Unlock as a legitimate lock-screen component for its
 * brief scan; it requests no power to lock, wipe, or reset the credential, so it cannot weaken the
 * PIN/pattern. Enrolling as admin is optional — the app works without it.
 */
class UnlockAdminReceiver : DeviceAdminReceiver() {
    companion object {
        fun component(context: Context): ComponentName =
            ComponentName(context, UnlockAdminReceiver::class.java)
    }
}
