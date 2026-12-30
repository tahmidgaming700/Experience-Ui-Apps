package com.experience.glide

import android.content.ComponentName
import android.content.pm.LauncherActivityInfo
import android.content.pm.LauncherApps
import android.graphics.Rect
import android.graphics.drawable.Drawable
import android.os.Bundle
import android.os.Process
import android.os.UserHandle
import org.robolectric.annotation.Implementation
import org.robolectric.annotation.Implements
import org.robolectric.shadow.api.Shadow
import org.robolectric.shadows.ShadowLauncherApps

/** An app of the fake phone; LauncherActivityInfo is final and has no public constructor. */
@Implements(LauncherActivityInfo::class)
class FakeLauncherInfo {
    private lateinit var component: ComponentName
    private lateinit var name: String
    private lateinit var icon: Drawable

    @Implementation fun getComponentName() = component
    @Implementation fun getUser(): UserHandle = Process.myUserHandle()
    @Implementation fun getLabel(): CharSequence = name
    @Implementation fun getBadgedIcon(density: Int): Drawable = icon

    companion object {
        fun create(component: ComponentName, name: String, icon: Drawable): LauncherActivityInfo {
            val info = Shadow.newInstanceOf(LauncherActivityInfo::class.java)
            val fake = Shadow.extract<FakeLauncherInfo>(info)
            fake.component = component
            fake.name = name
            fake.icon = icon
            return info
        }
    }
}

/** Records the app that was started. */
@Implements(LauncherApps::class)
class FakeLauncherApps : ShadowLauncherApps() {
    @Implementation fun startMainActivity(component: ComponentName, user: UserHandle, bounds: Rect?, options: Bundle?) {
        started = component
    }

    companion object {
        var started: ComponentName? = null
    }
}
