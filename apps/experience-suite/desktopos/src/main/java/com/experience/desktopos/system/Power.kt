package com.experience.desktopos.system

import android.Manifest
import android.app.Activity
import android.app.admin.DeviceAdminReceiver
import android.app.admin.DevicePolicyManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.PowerManager
import android.util.Log
import com.experience.desktopos.R

/** Device-admin receiver for Start > Lock / Sleep (force-lock policy only). */
class LockAdminReceiver : DeviceAdminReceiver()

/** Outcome of a power action, for the message the shell shows. */
enum class PowerResult { DONE, NEEDS_CONSENT, NOT_PERMITTED, FAILED }

/**
 * Start menu power actions, with the APIs a privileged system app really gets on Android 13
 * (protection levels from android13-release core/res/AndroidManifest.xml):
 *  - Restart: PowerManager.reboot() - REBOOT, signature|privileged.
 *  - Shut down: the framework's ShutdownActivity (com.android.internal.intent.action.REQUEST_SHUTDOWN),
 *    guarded by SHUTDOWN, signature|privileged|role.
 *  - Lock and Sleep: DevicePolicyManager.lockNow() - it turns the screen off and locks. Android 13
 *    gives no privileged app a way to sleep or lock directly (PowerManager.goToSleep needs
 *    DEVICE_POWER, signature|role; silent device-admin activation needs MANAGE_DEVICE_ADMINS,
 *    signature|role), so the user activates the shell's force-lock-only device admin once.
 */
class PowerController(private val context: Context) {
    private val dpm = context.getSystemService(DevicePolicyManager::class.java)
    private val admin = ComponentName(context, LockAdminReceiver::class.java)

    private fun has(perm: String) = context.checkSelfPermission(perm) == PackageManager.PERMISSION_GRANTED

    fun lockAdminActive(): Boolean = runCatching { dpm?.isAdminActive(admin) == true }.getOrDefault(false)

    /** Lock (and turn the screen off). Without the device admin, opens the system consent screen. */
    fun lock(activity: Activity?): PowerResult {
        if (lockAdminActive()) {
            return try { dpm!!.lockNow(); PowerResult.DONE } catch (e: Exception) { Log.w(TAG, "lockNow: $e"); PowerResult.FAILED }
        }
        val intent = Intent(DevicePolicyManager.ACTION_ADD_DEVICE_ADMIN)
            .putExtra(DevicePolicyManager.EXTRA_DEVICE_ADMIN, admin)
            .putExtra(DevicePolicyManager.EXTRA_ADD_EXPLANATION, context.getString(R.string.lock_admin_explanation))
        // Always a task of its own: started into the Start menu's task it would stay full screen
        // above the desktop after Start closes.
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        return try {
            (activity ?: context).startActivity(intent)
            PowerResult.NEEDS_CONSENT
        } catch (e: Exception) {
            Log.w(TAG, "device admin consent: $e"); PowerResult.FAILED
        }
    }

    /** Sleep: on Android the display turning off is sleep; the same lockNow(). */
    fun sleep(activity: Activity?): PowerResult = lock(activity)

    fun restart(): PowerResult {
        if (has(Manifest.permission.REBOOT)) {
            try {
                context.getSystemService(PowerManager::class.java)?.reboot(null)
                return PowerResult.DONE
            } catch (e: Exception) { Log.w(TAG, "reboot: $e") }
        }
        if (has(PERM_SHUTDOWN)) return startShutdownActivity(Intent.ACTION_REBOOT)
        return PowerResult.NOT_PERMITTED
    }

    fun shutDown(): PowerResult {
        if (!has(PERM_SHUTDOWN)) return PowerResult.NOT_PERMITTED
        return startShutdownActivity(ACTION_REQUEST_SHUTDOWN)
    }

    private fun startShutdownActivity(action: String): PowerResult = try {
        context.startActivity(
            Intent(action)
                .putExtra(EXTRA_KEY_CONFIRM, false)
                .putExtra(EXTRA_USER_REQUESTED_SHUTDOWN, true)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        )
        PowerResult.DONE
    } catch (e: Exception) {
        Log.w(TAG, "$action: $e"); PowerResult.FAILED
    }

    companion object {
        private const val TAG = "ExperienceDesktop"
        const val PERM_SHUTDOWN = "android.permission.SHUTDOWN"
        /** Intent.ACTION_REQUEST_SHUTDOWN and its extras (hidden constants, android13-release). */
        const val ACTION_REQUEST_SHUTDOWN = "com.android.internal.intent.action.REQUEST_SHUTDOWN"
        const val EXTRA_KEY_CONFIRM = "android.intent.extra.KEY_CONFIRM"
        const val EXTRA_USER_REQUESTED_SHUTDOWN = "android.intent.extra.USER_REQUESTED_SHUTDOWN"
    }
}
