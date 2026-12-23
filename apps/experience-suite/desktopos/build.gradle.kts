plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
}

/*
 * Experience Desktop: the desktop shell (home screen, taskbar, Start menu, system tray) of
 * Experience Desktop OS, an x86_64 PC operating system remastered from BlissOS 16.9.7 FOSS
 * (Android 13). Installed as a privileged system app at /system/priv-app/ExperienceDesktop by
 * scripts/desktopos (see desktop-os/apps.txt); its privileged permissions are allow-listed by
 * desktop-os/overlay/system/etc/permissions/privapp-permissions-com.experience.desktopos.xml, which
 * must list exactly the signature|privileged permissions requested in AndroidManifest.xml (the base
 * sets ro.control_privapp_permissions=enforce, so a mismatch stops the OS from booting; checked by
 * tests/desktopos/test_shell_app.py).
 *
 * The root build.gradle.kts sets targetSdk 30 for the Experience UI (Android 11) ROM apps. The shell
 * runs on Android 13 (SDK 33), so it targets 33: Android 13 behaviour without compatibility shims.
 * minSdk stays 30 so the APK can still be sideloaded on Android 11/12 test devices, where it degrades
 * (no privileged permissions) instead of refusing to install. The root block runs when the
 * application plugin is applied (before this android {} block), so these values win.
 *
 * Own version numbers (the shell of Experience Desktop OS), not the suite's Experience UI ones.
 * 1.0.1 (Experience Desktop OS 1.0.1): Experience Updater is among the default desktop icons, and is
 * added once to the desktop and Start pins of a 1.0 desktop kept by an upgrade.
 */
android {
    namespace = "com.experience.desktopos"
    defaultConfig {
        applicationId = "com.experience.desktopos"
        minSdk = 30
        targetSdk = 33
        versionCode = 2
        versionName = "1.0.1"
    }
    lint {
        // targetSdk 33 is deliberate: the platform of Experience Desktop OS (Android 13).
        // PrivateApi: hidden platform APIs are called by reflection only where no public API
        // exists (launch windowing mode, notification panel, privileged notification list), each
        // guarded and with a fallback; the OS allow-lists the shell for hidden APIs
        // (desktop-os/overlay/system/etc/sysconfig/experience-desktopos.xml).
        disable += setOf("OldTargetApi", "PrivateApi", "DiscouragedPrivateApi")
    }
}

dependencies {
    implementation(project(":core-design"))
    testImplementation(libs.junit)
    testImplementation(libs.robolectric)
    testImplementation(libs.androidx.test.core)
    // Robolectric native-graphics screenshots of the desktop, Start menu and settings (previews).
    testImplementation(libs.compose.ui.test.junit4)
    debugImplementation(libs.compose.ui.test.manifest)
}

// CI: Robolectric's own Maven download is unreliable on runners, so a workflow can fetch the
// android-all jar (Android 13: android-all-instrumented-13-robolectric-9030017-i7.jar) with curl and
// pass the directory here (offline mode), as for :updater and :desktopkit.
providers.gradleProperty("robolectric.dependency.dir").orNull?.let { dir ->
    tasks.withType<Test>().configureEach {
        systemProperty("robolectric.offline", "true")
        systemProperty("robolectric.dependency.dir", dir)
        testLogging { exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL }
    }
}

// Screenshot renders go to $EXPERIENCE_PREVIEW_DIR (default: the JVM temp dir).
tasks.withType<Test>().configureEach {
    System.getenv("EXPERIENCE_PREVIEW_DIR")?.let { environment("EXPERIENCE_PREVIEW_DIR", it) }
    maxHeapSize = "2g"
}
