package com.experience.desktopkit

import android.graphics.Bitmap
import android.util.Log
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.experience.design.ExperienceActivity
import com.experience.desktopkit.logic.DeviceName
import com.experience.desktopkit.logic.ResetOutcome
import com.experience.desktopkit.logic.RootGrant
import com.experience.desktopkit.logic.WallpaperRenderer
import com.experience.desktopkit.system.DesktopKit
import com.experience.desktopkit.ui.Busy
import com.experience.desktopkit.ui.DesktopKitContent
import com.experience.desktopkit.ui.UiActions
import com.experience.desktopkit.ui.UiState
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class MainActivity : ExperienceActivity() {
    @Composable
    override fun Content() {
        val context = LocalContext.current
        val kit = remember { DesktopKit(context) }
        val scope = rememberCoroutineScope()
        val snackbar = remember { SnackbarHostState() }
        val clipboard = LocalClipboardManager.current
        var resumed by remember { mutableIntStateOf(0) }
        var changed by remember { mutableIntStateOf(0) }
        var busy by remember { mutableStateOf<Busy?>(null) }
        LifecycleResumeEffect(Unit) { resumed++; onPauseOrDispose { } }

        // Re-read on every resume: the permission may have been granted over adb meanwhile.
        val canWrite = remember(resumed, changed) { kit.canWriteSecureSettings() }
        val accent = remember(resumed, changed) { kit.currentAccentSeed() }
        val name = remember(resumed, changed) { kit.currentDeviceName() }
        val wallpaperAllowed = remember(resumed) { runCatching { kit.wallpaperAllowed() }.getOrDefault(false) }
        val configuration = LocalConfiguration.current
        val size = remember(configuration.screenWidthDp, configuration.screenHeightDp) {
            runCatching { kit.wallpaperSize() }.getOrNull()
        }
        var preview by remember { mutableStateOf<ImageBitmap?>(null) }
        LaunchedEffect(size) {
            preview = size?.let { s ->
                withContext(Dispatchers.Default) {
                    val scale = minOf(1.0, 480.0 / maxOf(s.width, s.height))
                    val w = maxOf(1, (s.width * scale).toInt())
                    val h = maxOf(1, (s.height * scale).toInt())
                    Bitmap.createBitmap(WallpaperRenderer.render(w, h), w, h, Bitmap.Config.ARGB_8888).asImageBitmap()
                }
            }
        }

        fun run(kind: Busy, work: suspend () -> String) {
            if (busy != null) return
            busy = kind
            scope.launch {
                val message = try {
                    work()
                } catch (e: CancellationException) {
                    // The activity went away: no snackbar on a cancelled scope.
                    throw e
                } catch (e: SecurityException) {
                    Log.w(TAG, "$kind refused", e)
                    "Android refused the change: ${e.message ?: "permission denied"}"
                } catch (e: Exception) {
                    Log.w(TAG, "$kind failed", e)
                    "Failed: ${e.message ?: e.javaClass.simpleName}"
                }
                busy = null
                changed++
                snackbar.showSnackbar(message)
            }
        }

        val state = UiState(
            versionName = BuildConfig.VERSION_NAME,
            canWriteSecure = canWrite,
            currentAccent = accent,
            currentDeviceName = name,
            wallpaperSize = size,
            wallpaperPreview = preview,
            wallpaperAllowed = wallpaperAllowed,
            busy = busy,
        )
        DesktopKitContent(
            state,
            UiActions(
                onApplyWallpaper = {
                    run(Busy.WALLPAPER) {
                        val s = size ?: error("display size unknown")
                        withContext(Dispatchers.Default) {
                            val bitmap = kit.renderWallpaper(s)
                            withContext(Dispatchers.IO) { kit.applyWallpaper(bitmap) }
                            bitmap.recycle()
                        }
                        "Experience wallpaper set (${s.width} x ${s.height})."
                    }
                },
                onApplyAccent = { a ->
                    run(Busy.ACCENT) {
                        withContext(Dispatchers.IO) { kit.applyAccent(a.seed) }
                        "${a.name} accent set."
                    }
                },
                onApplyName = { n ->
                    run(Busy.NAME) {
                        val valid = DeviceName.validate(n) as? DeviceName.Result.Valid ?: error("invalid name")
                        withContext(Dispatchers.IO) { kit.applyDeviceName(valid) }
                        "Device name set to \"${valid.name}\"."
                    }
                },
                onCopyAdb = {
                    clipboard.setText(AnnotatedString(RootGrant.ADB_COMMAND))
                    scope.launch { snackbar.showSnackbar("adb command copied.") }
                },
                onGrantRoot = {
                    run(Busy.ROOT) {
                        withContext(Dispatchers.IO) { RootGrant.run(isGranted = { kit.canWriteSecureSettings() }) }.message
                    }
                },
                onReset = {
                    run(Busy.RESET) {
                        val r = withContext(Dispatchers.IO) { kit.resetAll() }
                        resetMessage(r)
                    }
                },
            ),
            snackbar,
        )
    }

    private fun resetMessage(r: DesktopKit.ResetReport): String {
        val parts = buildList {
            when (r.theme) {
                ResetOutcome.RESTORED -> add("accent restored")
                ResetOutcome.STRIPPED -> add("Experience accent removed")
                ResetOutcome.LEFT_ALONE -> add("accent changed elsewhere, left as is")
                else -> {}
            }
            when (r.deviceName) {
                ResetOutcome.RESTORED -> add("device name restored")
                ResetOutcome.LEFT_ALONE -> add("device name changed elsewhere, left as is")
                else -> {}
            }
            if (r.wallpaperCleared) add("default wallpaper back")
        }
        val done = if (parts.isEmpty()) "Nothing to reset." else parts.joinToString(", ").replaceFirstChar { it.uppercase() } + "."
        return if (r.error != null) "$done ${r.error}" else done
    }

    private companion object {
        const val TAG = "ExperienceDesktopKit"
    }
}
