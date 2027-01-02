package com.experience.faceunlock

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.experience.design.ExperienceActivity
import com.experience.faceunlock.service.ScreenUnlockService
import com.experience.faceunlock.store.SecureTemplateStore
import com.experience.faceunlock.ui.FaceUnlockHome
import com.experience.faceunlock.ui.HomeActions
import com.experience.faceunlock.ui.HomeState

class MainActivity : ExperienceActivity() {

    @Composable
    override fun Content() {
        val context = LocalContext.current
        val prefs = remember { FacePrefs(context) }
        val store = remember { SecureTemplateStore(context) }
        var resumed by remember { mutableIntStateOf(0) }
        LifecycleResumeEffect(Unit) { resumed++; onPauseOrDispose { } }

        var enabled by remember { mutableStateOf(prefs.enabled) }
        var requireEyesOpen by remember { mutableStateOf(prefs.requireEyesOpen) }
        var autoScan by remember { mutableStateOf(prefs.autoScan) }
        val enrolled = remember(resumed) { store.isEnrolled() }

        // If enrolment was removed out from under an enabled state, keep the service honest.
        fun syncService() {
            if (prefs.enabled && store.isEnrolled()) ScreenUnlockService.start(context)
            else ScreenUnlockService.stop(context)
        }

        FaceUnlockHome(
            HomeState(enabled = enabled, enrolled = enrolled, requireEyesOpen = requireEyesOpen, autoScan = autoScan),
            HomeActions(
                onEnable = { on ->
                    enabled = on; prefs.enabled = on
                    syncService()
                },
                onEnroll = { startActivity(Intent(context, EnrollActivity::class.java)) },
                onDelete = {
                    store.clear()
                    prefs.enabled = false; enabled = false
                    ScreenUnlockService.stop(context)
                    resumed++
                },
                onRequireEyesOpen = { on -> requireEyesOpen = on; prefs.requireEyesOpen = on },
                onAutoScan = { on -> autoScan = on; prefs.autoScan = on },
            ),
        )
    }

    companion object {
        fun pendingIntent(context: Context): PendingIntent {
            val intent = Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            return PendingIntent.getActivity(context, 0, intent, PendingIntent.FLAG_IMMUTABLE)
        }
    }
}
