package com.experience.faceunlock.unlock

import android.app.Activity
import android.app.KeyguardManager
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.util.Log

/**
 * A transparent, no-history activity shown over the keyguard after a confident face match. It only
 * calls [KeyguardManager.requestDismissKeyguard]; it does NOT and CANNOT bypass the credential — if
 * the device requires a PIN/pattern to actually leave the lock screen, the system enforces that. On
 * any failure it just finishes and the lock screen remains, so the PIN/pattern fallback is intact.
 */
class DismissKeyguardActivity : Activity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val keyguard = getSystemService(KeyguardManager::class.java)
        if (keyguard == null || !keyguard.isKeyguardLocked) { finish(); return }
        keyguard.requestDismissKeyguard(this, object : KeyguardManager.KeyguardDismissCallback() {
            override fun onDismissSucceeded() { Log.i(TAG, "keyguard dismissed"); finish() }
            override fun onDismissCancelled() { Log.i(TAG, "dismiss cancelled; PIN/pattern still required"); finish() }
            override fun onDismissError() { Log.i(TAG, "dismiss error; lock screen kept"); finish() }
        })
    }

    companion object {
        private const val TAG = "FaceUnlockDismiss"

        fun launch(context: Context) {
            val intent = Intent(context, DismissKeyguardActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_ANIMATION)
            context.startActivity(intent)
        }
    }
}
