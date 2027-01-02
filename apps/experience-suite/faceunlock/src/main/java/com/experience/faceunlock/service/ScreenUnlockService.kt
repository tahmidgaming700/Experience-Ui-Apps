package com.experience.faceunlock.service

import android.app.KeyguardManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.Build
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.lifecycle.LifecycleService
import com.experience.faceunlock.FacePrefs
import com.experience.faceunlock.MainActivity
import com.experience.faceunlock.R
import com.experience.faceunlock.camera.FaceScanner
import com.experience.faceunlock.logic.FaceMatcher
import com.experience.faceunlock.store.SecureTemplateStore
import com.experience.faceunlock.unlock.DismissKeyguardActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import java.util.concurrent.atomic.AtomicBoolean

/**
 * The always-running, low-profile foreground watcher. It listens for ACTION_SCREEN_ON (which cannot
 * be declared in the manifest) and, when the keyguard is showing and auto-scan is on, runs ONE
 * brief front-camera scan. On a confident match it opens [DismissKeyguardActivity] to ask the system
 * to dismiss the keyguard; on no-match/timeout it does nothing and the normal PIN/pattern lock
 * stays exactly as it was. It can never bypass the credential — only the user's PIN/pattern does.
 */
class ScreenUnlockService : LifecycleService() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val scanning = AtomicBoolean(false)
    private var scanner: FaceScanner? = null

    private val screenReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            when (intent.action) {
                Intent.ACTION_SCREEN_ON -> maybeScan(auto = true)
                Intent.ACTION_USER_PRESENT -> scanning.set(false) // already unlocked; nothing to do
            }
        }
    }

    override fun onCreate() {
        super.onCreate()
        scanner = FaceScanner(this)
        val filter = IntentFilter().apply {
            addAction(Intent.ACTION_SCREEN_ON)
            addAction(Intent.ACTION_USER_PRESENT)
        }
        registerReceiver(screenReceiver, filter)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        super.onStartCommand(intent, flags, startId)
        startForeground(NOTIF_ID, notification())
        if (intent?.action == ACTION_SCAN_NOW) maybeScan(auto = false)
        return START_STICKY
    }

    /** Runs a scan if face unlock is usable right now. [auto] false = an explicit tap-to-scan. */
    private fun maybeScan(auto: Boolean) {
        val prefs = FacePrefs(this)
        if (!prefs.enabled) return
        if (auto && !prefs.autoScan) return // auto disabled: wait for tap-to-scan
        val keyguard = getSystemService(KeyguardManager::class.java)
        if (keyguard == null || !keyguard.isKeyguardLocked) return // only when actually locked
        val store = SecureTemplateStore(this)
        if (!store.isEnrolled()) return
        if (!scanning.compareAndSet(false, true)) return // a scan is already in flight

        val matcher = FaceMatcher(store)
        scope.launch {
            try {
                val probes = scanner?.collect(
                    owner = this@ScreenUnlockService,
                    requireEyesOpen = prefs.requireEyesOpen,
                    count = SCAN_FRAMES,
                    timeoutMs = SCAN_TIMEOUT_MS,
                ).orEmpty()
                when (val decision = matcher.evaluate(probes)) {
                    is FaceMatcher.Decision.Match -> {
                        Log.i(TAG, "face match (score=${"%.3f".format(decision.score)}) -> request keyguard dismiss")
                        DismissKeyguardActivity.launch(this@ScreenUnlockService)
                    }
                    is FaceMatcher.Decision.NoMatch ->
                        Log.i(TAG, "no face match (best=${"%.3f".format(decision.bestScore)}); keeping PIN/pattern lock")
                    FaceMatcher.Decision.NotEnrolled -> { /* nothing enrolled */ }
                }
            } catch (e: Throwable) {
                Log.w(TAG, "scan failed: ${e.message}; leaving lock screen untouched")
            } finally {
                scanning.set(false)
            }
        }
    }

    private fun notification(): Notification =
        NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_face)
            .setContentTitle(getString(R.string.app_name))
            .setContentText("Look-to-unlock is ready")
            .setOngoing(true)
            .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_IMMEDIATE)
            .setContentIntent(MainActivity.pendingIntent(this))
            .setPriority(NotificationCompat.PRIORITY_MIN)
            .build()

    override fun onDestroy() {
        runCatching { unregisterReceiver(screenReceiver) }
        scanner?.close()
        scope.cancel()
        super.onDestroy()
    }

    companion object {
        private const val TAG = "FaceUnlockService"
        const val CHANNEL_ID = "faceunlock_scan"
        private const val NOTIF_ID = 42
        private const val SCAN_FRAMES = 5
        private const val SCAN_TIMEOUT_MS = 2500L
        const val ACTION_SCAN_NOW = "com.experience.faceunlock.SCAN_NOW"

        fun createChannel(context: Context) {
            val mgr = context.getSystemService(NotificationManager::class.java) ?: return
            val channel = NotificationChannel(
                CHANNEL_ID,
                context.getString(R.string.channel_unlock),
                NotificationManager.IMPORTANCE_MIN,
            ).apply { setShowBadge(false) }
            mgr.createNotificationChannel(channel)
        }

        fun start(context: Context) {
            val intent = Intent(context, ScreenUnlockService::class.java)
            if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(intent) else context.startService(intent)
        }

        fun scanNow(context: Context) {
            val intent = Intent(context, ScreenUnlockService::class.java).setAction(ACTION_SCAN_NOW)
            if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(intent) else context.startService(intent)
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, ScreenUnlockService::class.java))
        }
    }
}
