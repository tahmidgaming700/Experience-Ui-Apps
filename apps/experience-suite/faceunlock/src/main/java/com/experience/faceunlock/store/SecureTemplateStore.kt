package com.experience.faceunlock.store

import android.content.Context
import android.content.SharedPreferences
import android.util.Log
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.experience.faceunlock.logic.FaceTemplate
import com.experience.faceunlock.logic.TemplateStore

/**
 * [TemplateStore] backed by Android-Keystore-encrypted SharedPreferences: the enrolled template is
 * encrypted at rest with a hardware-backed (where available) AES-256 master key, in a file private
 * to this app. Only the serialised [FaceTemplate] string is stored — no images, no raw frames, and
 * nothing ever leaves the device. If the encrypted store cannot be opened (e.g. key invalidated),
 * the enrolment is treated as absent, so the PIN/pattern lock simply stays in force.
 */
class SecureTemplateStore(context: Context) : TemplateStore {

    private val prefs: SharedPreferences? = runCatching {
        val key = MasterKey.Builder(context.applicationContext)
            .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
            .build()
        EncryptedSharedPreferences.create(
            context.applicationContext,
            FILE_NAME,
            key,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
        )
    }.onFailure { Log.w(TAG, "encrypted store unavailable: ${it.message}") }.getOrNull()

    override fun load(): FaceTemplate.Template? =
        FaceTemplate.deserialize(prefs?.getString(KEY_TEMPLATE, null))

    override fun save(template: FaceTemplate.Template) {
        prefs?.edit()?.putString(KEY_TEMPLATE, FaceTemplate.serialize(template))?.apply()
    }

    override fun clear() {
        prefs?.edit()?.remove(KEY_TEMPLATE)?.apply()
    }

    private companion object {
        const val TAG = "FaceUnlockStore"
        const val FILE_NAME = "faceunlock_template"
        const val KEY_TEMPLATE = "enrolled_template"
    }
}
