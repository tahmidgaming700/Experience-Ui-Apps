package com.experience.setupwizard.ui

import android.app.admin.DevicePolicyManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import com.experience.setupwizard.SetupViewModel

/**
 * Intents the wizard fires into the standalone EarthOS add-on apps and the system. Each
 * returns null when nothing can handle it, so the caller can fall back to a "set up later
 * in Settings" message instead of crashing.
 */

/**
 * EarthOS Face Unlock enrolment. Tries the explicit enrol activity first
 * (com.experience.faceunlock/.EnrollActivity); if it is not resolvable from here (it is
 * exported=false), falls back to the app's launcher entry, which offers enrolment. Null
 * when Face Unlock is not installed at all.
 */
fun faceUnlockEnrollIntent(context: Context): Intent? {
    val pm = context.packageManager
    val explicit = Intent(Intent.ACTION_MAIN).apply {
        component = ComponentName(SetupViewModel.FACE_UNLOCK_PACKAGE, SetupViewModel.FACE_UNLOCK_ENROLL_ACTIVITY)
        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }
    if (explicit.resolveActivity(pm) != null) return explicit
    return pm.getLaunchIntentForPackage(SetupViewModel.FACE_UNLOCK_PACKAGE)?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
}

/**
 * EarthOS Intelligence onboarding (the Claude-powered assistant). Deep-links into the
 * app's launcher entry with an onboarding hint so it opens straight on "add your API key".
 * Null when Intelligence is not installed.
 */
fun intelligenceOnboardingIntent(context: Context): Intent? =
    context.packageManager.getLaunchIntentForPackage(SetupViewModel.INTELLIGENCE_PACKAGE)?.apply {
        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        putExtra(EXTRA_INTELLIGENCE_ONBOARDING, true)
    }

/** System "set or change a screen lock" screen (PIN / pattern / password). */
fun setScreenLockIntent(): Intent =
    Intent(DevicePolicyManager.ACTION_SET_NEW_PASSWORD).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

/** Settings entry the fallbacks point people at when an add-on app is missing. */
fun securitySettingsIntent(): Intent =
    Intent(android.provider.Settings.ACTION_SECURITY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

const val EXTRA_INTELLIGENCE_ONBOARDING = "com.experience.intelligence.extra.ONBOARDING"
