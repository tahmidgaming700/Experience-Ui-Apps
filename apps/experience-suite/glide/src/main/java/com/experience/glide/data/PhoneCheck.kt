package com.experience.glide.data

import android.app.ActivityManager
import android.content.Context
import android.content.pm.PackageManager
import android.opengl.EGL14
import android.opengl.EGLConfig
import android.opengl.GLES20
import android.os.Build
import android.system.Os
import java.io.File

/** What this phone's hardware offers, as plain text. Reads only; call it off the main thread. */
object PhoneCheck {
    fun report(context: Context): String = buildString {
        appendLine("Phone: ${Build.MANUFACTURER} ${Build.MODEL} (${Build.HARDWARE})")
        appendLine("Android: ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})")
        appendLine("Kernel: ${runCatching { Os.uname().release }.getOrDefault("unknown")}")
        val memory = ActivityManager.MemoryInfo().also { context.getSystemService(ActivityManager::class.java).getMemoryInfo(it) }
        appendLine("Memory: ${gigabytes(memory.availMem)} free of ${gigabytes(memory.totalMem)}")
        appendLine("CPU cores: ${cores()}")
        appendLine("32-bit code: ${if (Build.SUPPORTED_32_BIT_ABIS.isEmpty()) "no" else "yes"}")
        appendLine("GPU: ${gpu()}")
        appendLine("Vulkan: ${vulkan(context)}")
        append("CPU virtualization (/dev/kvm): ${kvm()}")
    }

    fun gigabytes(bytes: Long) = String.format(java.util.Locale.ROOT, "%.1f GB", bytes / 1e9)

    /** "4 × 2.19 GHz, 4 × 1.71 GHz" */
    private fun cores(): String {
        val speeds = (0 until Runtime.getRuntime().availableProcessors()).map { cpu ->
            runCatching { File("/sys/devices/system/cpu/cpu$cpu/cpufreq/cpuinfo_max_freq").readText().trim().toLong() }.getOrDefault(0L)
        }
        return speeds.groupingBy { it }.eachCount().toSortedMap(reverseOrder()).entries.joinToString { (khz, n) ->
            "$n × " + if (khz > 0) String.format(java.util.Locale.ROOT, "%.2f GHz", khz / 1e6) else "unknown speed"
        }
    }

    private fun kvm(): String {
        val node = File("/dev/kvm")
        return when {
            node.canRead() && node.canWrite() -> "available to apps"
            node.exists() -> "present, but closed to apps"
            else -> "not found (Android can also hide it from apps)"
        }
    }

    private fun vulkan(context: Context): String {
        val feature = context.packageManager.systemAvailableFeatures.firstOrNull { it.name == PackageManager.FEATURE_VULKAN_HARDWARE_VERSION }
            ?: return "not reported"
        return "${feature.version ushr 22}.${(feature.version ushr 12) and 0x3ff}"
    }

    private fun gpu(): String = runCatching {
        val display = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY)
        val version = IntArray(2)
        check(EGL14.eglInitialize(display, version, 0, version, 1))
        val configs = arrayOfNulls<EGLConfig>(1)
        val count = IntArray(1)
        val wanted = intArrayOf(EGL14.EGL_RENDERABLE_TYPE, EGL14.EGL_OPENGL_ES2_BIT, EGL14.EGL_SURFACE_TYPE, EGL14.EGL_PBUFFER_BIT, EGL14.EGL_NONE)
        check(EGL14.eglChooseConfig(display, wanted, 0, configs, 0, 1, count, 0) && count[0] > 0)
        val glContext = EGL14.eglCreateContext(display, configs[0], EGL14.EGL_NO_CONTEXT, intArrayOf(EGL14.EGL_CONTEXT_CLIENT_VERSION, 2, EGL14.EGL_NONE), 0)
        val surface = EGL14.eglCreatePbufferSurface(display, configs[0], intArrayOf(EGL14.EGL_WIDTH, 1, EGL14.EGL_HEIGHT, 1, EGL14.EGL_NONE), 0)
        try {
            check(EGL14.eglMakeCurrent(display, surface, surface, glContext))
            "${GLES20.glGetString(GLES20.GL_RENDERER)}, ${GLES20.glGetString(GLES20.GL_VERSION)}"
        } finally {
            // The display is shared with the app's own renderer, so it is not terminated.
            EGL14.eglMakeCurrent(display, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT)
            EGL14.eglDestroySurface(display, surface)
            EGL14.eglDestroyContext(display, glContext)
        }
    }.getOrDefault("unknown")
}
