package com.experience.desktopos.model

import java.time.Instant
import java.time.ZoneId
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.util.Locale

/** Desktop settings (Experience Desktop settings screen). */
data class DesktopSettings(
    val taskbarPosition: TaskbarPosition = TaskbarPosition.BOTTOM,
    /** Open apps in a window that fills the desktop (above the taskbar) instead of a smaller one. */
    val openMaximized: Boolean = false,
    /** 24-hour clock; null = follow the system setting. */
    val clock24h: Boolean? = null,
    /** Accent seed (ARGB) shared with the Experience apps; null = the system accent. */
    val accentSeed: Int? = null,
    /** A lone Meta (logo) key press opens Start. */
    val metaKeyOpensStart: Boolean = true,
    val showDesktopIcons: Boolean = true,
)

/** Accents offered in the settings (the Experience accent seeds, M3 tone 40). */
object Accents {
    data class Accent(val name: String, val seed: Int)

    val ALL: List<Accent> = listOf(
        Accent("Indigo", 0xFF4355B9.toInt()),
        Accent("Azure", 0xFF00639B.toInt()),
        Accent("Teal", 0xFF006A60.toInt()),
        Accent("Violet", 0xFF7444AA.toInt()),
        Accent("Rose", 0xFFA2335F.toInt()),
        Accent("Coral", 0xFFA73A26.toInt()),
    )
}

/** Tray clock text. */
object ClockFormat {
    fun time(epochMillis: Long, zone: ZoneId, use24h: Boolean, locale: Locale = Locale.getDefault()): String {
        val t = ZonedDateTime.ofInstant(Instant.ofEpochMilli(epochMillis), zone)
        val pattern = if (use24h) "HH:mm" else "h:mm a"
        return DateTimeFormatter.ofPattern(pattern, locale).format(t)
    }

    fun date(epochMillis: Long, zone: ZoneId, locale: Locale = Locale.getDefault()): String {
        val t = ZonedDateTime.ofInstant(Instant.ofEpochMilli(epochMillis), zone)
        return DateTimeFormatter.ofLocalizedDate(FormatStyle.SHORT).withLocale(locale).format(t)
    }

    fun longDate(epochMillis: Long, zone: ZoneId, locale: Locale = Locale.getDefault()): String {
        val t = ZonedDateTime.ofInstant(Instant.ofEpochMilli(epochMillis), zone)
        return DateTimeFormatter.ofLocalizedDate(FormatStyle.FULL).withLocale(locale).format(t)
    }
}

/** Battery as the tray shows it. */
data class BatteryStatus(val present: Boolean, val percent: Int, val charging: Boolean) {
    companion object {
        /** From ACTION_BATTERY_CHANGED extras (EXTRA_PRESENT, EXTRA_LEVEL, EXTRA_SCALE, EXTRA_PLUGGED). */
        fun from(present: Boolean, level: Int, scale: Int, plugged: Int): BatteryStatus {
            val pct = if (level >= 0 && scale > 0) (level * 100f / scale).toInt().coerceIn(0, 100) else -1
            // A desktop PC reports no battery (or a fake one at 0 of 0): hide the icon then.
            return BatteryStatus(present = present && pct >= 0, percent = pct.coerceAtLeast(0), charging = plugged != 0)
        }
    }
}

enum class NetworkKind { NONE, WIFI, ETHERNET, OTHER }

/** Network as the tray shows it. [wifiLevel] 0..4 when on Wi-Fi. */
data class NetworkStatus(val kind: NetworkKind = NetworkKind.NONE, val wifiLevel: Int = 0, val validated: Boolean = false)

/** Volume as the tray shows it (STREAM_MUSIC). */
data class VolumeStatus(val level: Int = 0, val max: Int = 15, val muted: Boolean = false) {
    val fraction: Float get() = if (max <= 0 || muted) 0f else level.toFloat() / max
}

/** One active notification, reduced to what the count needs. */
data class NotificationInfo(val packageName: String, val isGroupSummary: Boolean, val isOngoing: Boolean, val isClearable: Boolean)

object NotificationCount {
    /**
     * Notifications the user can act on: clearable, not ongoing (media, downloads, foreground
     * services) and not a group summary (its children are counted).
     */
    fun count(list: List<NotificationInfo>): Int = list.count { !it.isGroupSummary && it.isClearable && !it.isOngoing }

    /** Badge text: "" for none, "9+" above nine. */
    fun badge(count: Int): String = when {
        count <= 0 -> ""
        count > 9 -> "9+"
        else -> count.toString()
    }
}

/** About Experience Desktop OS. */
object AboutInfo {
    const val BASE = "BlissOS 16.9.7 FOSS (Android 13)"
    /** GPL source pins; they must equal desktop-os/base.lock (tests/desktopos/test_shell_app.py checks it). */
    const val KERNEL_SOURCE = "https://github.com/android-generic/kernel_common, branch hm/gloria, commit 874e123a2f570d0a99a976cfda74c25600fe2c14 (Linux 6.1.112)"
    const val KERNELSU_SOURCE = "https://github.com/tiann/KernelSU, commit bd9fcc5417dc223150708a7bb102182598b800c4 (the kernel tree's KernelSU submodule)"
    const val INSTALLER_SOURCE = "https://github.com/BlissOS/bootable_newinstaller, commit bec189cd65d7a789ee3f0242e9df7f4296368ee7"

    /** The OS version: ro.experience.desktop.version when the image sets it, else the shell's own version. */
    fun version(prop: String?, appVersion: String): String =
        prop?.trim()?.takeIf { it.isNotEmpty() } ?: appVersion

    data class Licence(val name: String, val licence: String, val note: String)

    val LICENCES: List<Licence> = listOf(
        Licence("Experience Desktop (this shell) and the Experience apps", "Apache License 2.0", "Source: the Experience-Ui-Apps repository (apps/experience-suite)."),
        Licence("BlissOS 16.9.7 FOSS", "Apache License 2.0 (and the licences of its components)", "The base system. BlissOS is a project of BlissLabs; Experience Desktop OS is not made or endorsed by BlissLabs."),
        Licence("Android Open Source Project 13", "Apache License 2.0", "The framework, system apps and libraries; NOTICE files are kept in the system image."),
        Licence("Linux kernel 6.1", "GNU General Public License v2.0", "Source: $KERNEL_SOURCE. Pinned in desktop-os/base.lock."),
        Licence("KernelSU (built into the kernel)", "GNU General Public License v2.0 (kernel part)", "Source: $KERNELSU_SOURCE."),
        Licence("Initrd and installer", "GNU General Public License (as stated in each file)", "Source: $INSTALLER_SOURCE. The modified initrd script is in desktop-os/ of the Experience-Ui-Apps repository."),
        Licence("Jetpack Compose, AndroidX, Material Components", "Apache License 2.0", "Libraries used by the Experience apps."),
        Licence("Kotlin standard library and coroutines", "Apache License 2.0", "Libraries used by the Experience apps."),
        Licence("Poppins typeface", "SIL Open Font License 1.1", "Display font of the Experience apps."),
    )
}
