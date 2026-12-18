package com.experience.design.theme

import android.app.Activity
import android.content.BroadcastReceiver
import android.content.Context
import android.content.ContextWrapper
import android.content.Intent
import android.content.IntentFilter
import android.database.ContentObserver
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.view.View
import android.view.Window
import android.view.WindowManager
import androidx.annotation.ChecksSdkIntAtLeast
import androidx.annotation.RequiresApi
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.DialogWindowProvider
import androidx.core.content.ContextCompat
import java.util.function.Consumer

/**
 * What real blur the glass design may use right now (Experience UI 2.0, Android 12+).
 *
 * Android 11 has no blur for apps, so there both flags are always false and every
 * component draws the 1.x glass ([Modifier.glass], [AmbientBackdrop]) unchanged. On
 * Android 12 (API 31) and later:
 *
 * - [content]: in-app blur through RenderEffect (Modifier.blur), drawn by the app's own
 *   GPU pass. Off while battery saver or "reduce transparency" is on.
 * - [crossWindow]: compositor blur of what is behind a window (dialogs, sheets, the
 *   launcher drawer over the wallpaper). Additionally needs
 *   WindowManager.isCrossWindowBlurEnabled: the device must declare
 *   ro.surface_flinger.supports_background_blur=1 and the user must not have turned
 *   window blurs off; SurfaceFlinger also turns it off in battery saver and tunnel mode.
 *
 * Provided by ExperienceTheme through [LocalExperienceBlur].
 */
@Immutable
class ExperienceBlur(val content: Boolean, val crossWindow: Boolean) {
    override fun equals(other: Any?) = other is ExperienceBlur && other.content == content && other.crossWindow == crossWindow
    override fun hashCode() = (if (content) 1 else 0) + (if (crossWindow) 2 else 0)
    override fun toString() = "ExperienceBlur(content=$content, crossWindow=$crossWindow)"

    companion object {
        /** No real blur: the drawn-glass fallback (always the case on Android 11 and older). */
        val Off = ExperienceBlur(content = false, crossWindow = false)

        /**
         * Settings.Secure key, "1" = reduce transparency: the glass design keeps its drawn
         * panels but stops blurring (a One UI accessibility option; no permission needed
         * to read it, Experience Settings writes it).
         */
        const val KEY_REDUCE_TRANSPARENCY = "experience_reduce_transparency"

        /** True on Android 12+ (RenderEffect and cross-window blur exist). */
        @get:ChecksSdkIntAtLeast(api = Build.VERSION_CODES.S)
        val platformSupported: Boolean get() = Build.VERSION.SDK_INT >= Build.VERSION_CODES.S

        /** Diffusion of the ambient backdrop blooms. */
        val BACKDROP_RADIUS: Dp = 56.dp
        /** Blur behind dialogs and modal sheets. */
        val DIALOG_RADIUS: Dp = 28.dp
        /** How long a dialog's blur takes to reach [DIALOG_RADIUS] when no fraction drives it. */
        const val DIALOG_FADE_MS = 220
        /** Blur of the wallpaper behind the launcher's app drawer. */
        val DRAWER_RADIUS: Dp = 36.dp

        fun reduceTransparency(context: Context): Boolean = runCatching {
            Settings.Secure.getInt(context.contentResolver, KEY_REDUCE_TRANSPARENCY, 0) == 1
        }.getOrDefault(false)
    }
}

/** The blur the glass design may use; [ExperienceBlur.Off] outside ExperienceTheme and before Android 12. */
val LocalExperienceBlur = compositionLocalOf { ExperienceBlur.Off }

/**
 * Tracks battery saver, reduce transparency and cross-window blur availability.
 * Registers nothing before Android 12 (returns [ExperienceBlur.Off]).
 */
@Composable
fun rememberExperienceBlur(): ExperienceBlur {
    if (!ExperienceBlur.platformSupported) return ExperienceBlur.Off
    val context = LocalContext.current
    var reduce by remember { mutableStateOf(ExperienceBlur.reduceTransparency(context)) }
    var powerSave by remember { mutableStateOf(isPowerSave(context)) }
    var crossWindow by remember { mutableStateOf(false) }

    DisposableEffect(context) {
        val resolver = context.contentResolver
        val observer = object : ContentObserver(Handler(Looper.getMainLooper())) {
            override fun onChange(selfChange: Boolean) { reduce = ExperienceBlur.reduceTransparency(context) }
        }
        runCatching { resolver.registerContentObserver(Settings.Secure.getUriFor(ExperienceBlur.KEY_REDUCE_TRANSPARENCY), false, observer) }
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(c: Context, intent: Intent) { powerSave = isPowerSave(context) }
        }
        val registered = runCatching {
            ContextCompat.registerReceiver(context, receiver, IntentFilter(PowerManager.ACTION_POWER_SAVE_MODE_CHANGED), ContextCompat.RECEIVER_NOT_EXPORTED)
        }.isSuccess
        val unregisterBlur = Api31.listenCrossWindowBlur(context) { crossWindow = it }
        onDispose {
            runCatching { resolver.unregisterContentObserver(observer) }
            if (registered) runCatching { context.unregisterReceiver(receiver) }
            unregisterBlur()
        }
    }
    val content = !reduce && !powerSave
    return remember(content, crossWindow) { ExperienceBlur(content = content, crossWindow = content && crossWindow) }
}

private fun isPowerSave(context: Context): Boolean =
    runCatching { context.getSystemService(PowerManager::class.java)?.isPowerSaveMode == true }.getOrDefault(false)

private fun Context.findActivity(): Activity? {
    var c: Context? = this
    while (c is ContextWrapper) {
        if (c is Activity) return c
        c = c.baseContext
    }
    return null
}

/** The dialog/sheet window a composable is drawn in, or null outside a dialog. */
private fun View.dialogWindow(): Window? {
    (this as? DialogWindowProvider)?.let { return it.window }
    var p = parent
    while (p != null) {
        if (p is DialogWindowProvider) return p.window
        p = p.parent
    }
    return null
}

/** The activity window a composable is drawn in (null inside a dialog or without an activity). */
private fun View.activityWindow(): Window? = if (dialogWindow() != null) null else context.findActivity()?.window

/**
 * Blurs everything behind the dialog or modal sheet this is called in (Android 12+
 * cross-window blur, FLAG_BLUR_BEHIND) and lightens its dim so the blur reads. Call it
 * inside the dialog/sheet content. Returns true while the blur is on, so the caller can
 * make its surface more translucent; false means the drawn-glass fallback (Android 11,
 * battery saver, reduce transparency, blur unsupported or disabled).
 *
 * The radius follows [fraction] (0..1, read every frame while it changes), so a sheet can
 * ramp the blur in and out with its own show/hide animation. Without [fraction] the blur
 * fades in over [ExperienceBlur.DIALOG_FADE_MS] as the dialog appears.
 */
@Composable
fun rememberDialogBlurBehind(radius: Dp = ExperienceBlur.DIALOG_RADIUS, fraction: (() -> Float)? = null): Boolean {
    if (!ExperienceBlur.platformSupported) return false
    val view = LocalView.current
    val window = remember(view) { view.dialogWindow() }
    val active = LocalExperienceBlur.current.crossWindow && window != null
    val px = with(LocalDensity.current) { radius.toPx() }
    // The window's own dim, restored when the blur goes away (blur off, battery saver).
    val dim = remember(window) { window?.attributes?.dimAmount }
    val fadeIn = remember { Animatable(0f) }
    LaunchedEffect(active) { if (active) fadeIn.animateTo(1f, tween(ExperienceBlur.DIALOG_FADE_MS)) }
    val currentFraction by rememberUpdatedState(fraction ?: { fadeIn.value })
    LaunchedEffect(window, active, px) {
        if (window == null || !active) return@LaunchedEffect
        val blurDim = minOf(dim ?: 0.3f, 0.3f)
        snapshotFlow { (currentFraction().coerceIn(0f, 1f) * px).toInt() }
            .collect { Api31.setBlurBehind(window, it, dimAmount = blurDim) }
    }
    DisposableEffect(window, active) {
        onDispose { if (window != null && active) Api31.setBlurBehind(window, 0, dimAmount = dim ?: 0f) }
    }
    return active
}

/**
 * Blurs what is behind this activity's window, i.e. the wallpaper for a launcher
 * (Window.setBackgroundBlurRadius, Android 12+), by [fraction] (0..1, read every frame
 * while it animates) of [maxRadius]. Returns true while cross-window blur is available.
 */
@Composable
fun rememberWindowBackgroundBlur(fraction: () -> Float, maxRadius: Dp = ExperienceBlur.DRAWER_RADIUS): Boolean {
    if (!ExperienceBlur.platformSupported) return false
    val view = LocalView.current
    val window = remember(view) { view.activityWindow() }
    val active = LocalExperienceBlur.current.crossWindow && window != null
    val px = with(LocalDensity.current) { maxRadius.toPx() }
    val currentFraction by rememberUpdatedState(fraction)
    LaunchedEffect(window, active, px) {
        if (window == null) return@LaunchedEffect
        if (!active) { Api31.setBackgroundBlur(window, 0); return@LaunchedEffect }
        snapshotFlow { (currentFraction().coerceIn(0f, 1f) * px).toInt() }
            .collect { Api31.setBackgroundBlur(window, it) }
    }
    DisposableEffect(window) { onDispose { if (window != null) Api31.setBackgroundBlur(window, 0) } }
    return active
}

/** Android 12 (API 31) window blur calls, kept in one class so older platforms never link them. */
private object Api31 {
    /** Registers a cross-window blur listener (called at once with the current state); returns the unregister action. */
    fun listenCrossWindowBlur(context: Context, onChange: (Boolean) -> Unit): () -> Unit {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return {}
        return listen31(context, onChange)
    }

    @RequiresApi(Build.VERSION_CODES.S)
    private fun listen31(context: Context, onChange: (Boolean) -> Unit): () -> Unit {
        val wm = (context.findActivity() ?: context).getSystemService(WindowManager::class.java) ?: return {}
        val listener = Consumer<Boolean> { onChange(it) }
        return runCatching {
            wm.addCrossWindowBlurEnabledListener(context.mainExecutor, listener)
            ({ runCatching { wm.removeCrossWindowBlurEnabledListener(listener) }; Unit })
        }.getOrElse {
            onChange(runCatching { wm.isCrossWindowBlurEnabled }.getOrDefault(false))
            ({})
        }
    }

    fun setBlurBehind(window: Window, radiusPx: Int, dimAmount: Float) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return
        blurBehind31(window, radiusPx, dimAmount)
    }

    @RequiresApi(Build.VERSION_CODES.S)
    private fun blurBehind31(window: Window, radiusPx: Int, dimAmount: Float) {
        runCatching {
            val lp = window.attributes
            if (radiusPx > 0) lp.flags = lp.flags or WindowManager.LayoutParams.FLAG_BLUR_BEHIND
            else lp.flags = lp.flags and WindowManager.LayoutParams.FLAG_BLUR_BEHIND.inv()
            lp.blurBehindRadius = radiusPx
            lp.dimAmount = dimAmount
            window.attributes = lp
        }
    }

    fun setBackgroundBlur(window: Window, radiusPx: Int) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return
        backgroundBlur31(window, radiusPx)
    }

    @RequiresApi(Build.VERSION_CODES.S)
    private fun backgroundBlur31(window: Window, radiusPx: Int) {
        runCatching { window.setBackgroundBlurRadius(radiusPx) }
    }
}
