package com.experience.desktopos.system

import android.app.ActivityManager
import android.app.ActivityOptions
import android.app.NotificationManager
import android.content.Context
import android.service.notification.StatusBarNotification
import android.util.Log

/**
 * The few hidden platform APIs the shell needs, called by reflection because Android 13 has no
 * public equivalent. Every call is guarded: on failure (hidden-API policy, missing permission, a
 * different Android version) it returns false / null and the caller falls back.
 *
 * On Experience Desktop OS the shell is allow-listed for hidden APIs by
 * /system/etc/sysconfig/experience-desktopos.xml (<hidden-api-whitelisted-app>, read by
 * SystemConfig; ApplicationInfo.isAllowedToUseHiddenApis() then exempts this system app).
 */
object Hidden {
    private const val TAG = "ExperienceDesktop"

    /** WindowConfiguration.WINDOWING_MODE_FULLSCREEN / _FREEFORM (android13-release). */
    const val WINDOWING_MODE_FULLSCREEN = 1
    const val WINDOWING_MODE_FREEFORM = 5

    private inline fun <T> attempt(what: String, block: () -> T): T? = try {
        block()
    } catch (t: Throwable) {
        Log.w(TAG, "$what unavailable: ${t.javaClass.simpleName}: ${t.message}")
        null
    }

    /** ActivityOptions.setLaunchWindowingMode(int) (@TestApi, hidden). */
    fun setLaunchWindowingMode(options: ActivityOptions, mode: Int): Boolean = attempt("setLaunchWindowingMode") {
        ActivityOptions::class.java.getMethod("setLaunchWindowingMode", Int::class.javaPrimitiveType).invoke(options, mode)
        true
    } ?: false

    private fun statusBar(context: Context): Any? = context.getSystemService("statusbar")

    /** StatusBarManager.expandNotificationsPanel() (EXPAND_STATUS_BAR, a normal permission). */
    fun expandNotificationsPanel(context: Context): Boolean = attempt("expandNotificationsPanel") {
        val sb = statusBar(context) ?: return false
        sb.javaClass.getMethod("expandNotificationsPanel").invoke(sb)
        true
    } ?: false

    /** StatusBarManager.expandSettingsPanel() (EXPAND_STATUS_BAR). */
    fun expandSettingsPanel(context: Context): Boolean = attempt("expandSettingsPanel") {
        val sb = statusBar(context) ?: return false
        sb.javaClass.getMethod("expandSettingsPanel").invoke(sb)
        true
    } ?: false

    /**
     * Every active notification of the current user: INotificationManager
     * .getActiveNotificationsWithAttribution(callingPkg, attributionTag), which enforces
     * ACCESS_NOTIFICATIONS (signature|privileged|appop) in NotificationManagerService.
     */
    fun activeNotifications(context: Context): List<StatusBarNotification>? = attempt("getActiveNotifications") {
        val service = NotificationManager::class.java.getMethod("getService").invoke(null) ?: return null
        val m = service.javaClass.getMethod("getActiveNotificationsWithAttribution", String::class.java, String::class.java)
        @Suppress("UNCHECKED_CAST")
        (m.invoke(service, context.packageName, null) as? Array<StatusBarNotification>)?.toList()
    }

    /** ActivityManager.forceStopPackage(String) (FORCE_STOP_PACKAGES, signature|privileged). */
    fun forceStopPackage(context: Context, packageName: String): Boolean = attempt("forceStopPackage") {
        val am = context.getSystemService(ActivityManager::class.java) ?: return false
        am.javaClass.getMethod("forceStopPackage", String::class.java).invoke(am, packageName)
        true
    } ?: false

    /** android.os.SystemProperties.get(key) (hidden; empty when unavailable). */
    fun prop(key: String): String = attempt("SystemProperties") {
        Class.forName("android.os.SystemProperties").getMethod("get", String::class.java).invoke(null, key) as? String
    }.orEmpty()
}
