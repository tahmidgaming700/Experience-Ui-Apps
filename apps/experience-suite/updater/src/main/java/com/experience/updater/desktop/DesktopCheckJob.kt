package com.experience.updater.desktop

import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.util.Log
import com.experience.updater.Prefs
import com.experience.updater.system.DeviceInfo
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/**
 * The daily automatic check of Experience Desktop OS mode (JobScheduler: once a day, when a network
 * is connected; kept across restarts). It only reads GitHub's release list and, for a newer Desktop
 * OS, posts one notification per version; it downloads nothing. Scheduled only in Desktop OS mode,
 * and cancelled when the user turns automatic checks off.
 */
class DesktopCheckJob : JobService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var job: Job? = null

    override fun onStartJob(params: JobParameters?): Boolean {
        val system = DeviceInfo.desktop
        if (system == null || !Prefs(this).desktopAutoCheck) {
            cancel(this)
            return false
        }
        job = scope.launch {
            val result = DesktopModel.runCheck(applicationContext, system)
            Log.i("ExperienceUpdater", "automatic desktop check: $result")
            DesktopModel.notifyIfNew(applicationContext, result)
            // an error (offline, rate limit) waits for the next day's run
            jobFinished(params, false)
        }
        return true
    }

    override fun onStopJob(params: JobParameters?): Boolean {
        job?.cancel()
        return true
    }

    companion object {
        const val JOB_ID = 4101
        const val INTERVAL_MS = 24L * 60 * 60 * 1000

        /** Schedules the daily check (Desktop OS mode, setting on) or cancels it. Idempotent. */
        fun sync(context: Context) {
            if (DeviceInfo.desktop != null && Prefs(context).desktopAutoCheck) schedule(context) else cancel(context)
        }

        private fun schedule(context: Context) {
            val js = context.getSystemService(JobScheduler::class.java) ?: return
            if (js.getPendingJob(JOB_ID) != null) return
            val info = JobInfo.Builder(JOB_ID, ComponentName(context, DesktopCheckJob::class.java))
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setPeriodic(INTERVAL_MS)
                .setPersisted(true)
                .build()
            runCatching { js.schedule(info) }.onFailure { Log.w("ExperienceUpdater", "daily check not scheduled: $it") }
        }

        fun cancel(context: Context) {
            context.getSystemService(JobScheduler::class.java)?.cancel(JOB_ID)
        }
    }
}
