plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
}

/*
 * Experience UI Desktop Kit: an unofficial Experience UI branding add-on for the user's OWN gbOS86
 * build (https://github.com/linuxkid473/gbos-x86, built for commit 68f7b82). An ordinary user app
 * (no platform signature, not part of any ROM image): it sets a wallpaper, a Material You accent
 * (Settings.Secure theme_customization_overlay_packages) and the user-visible device name
 * (Settings.Global device_name). It never touches ro.* properties or any identity value.
 *
 * gbOS86 runs Android 17 (SDK 37). The root build.gradle.kts sets targetSdk = 30 for the Experience
 * ROM apps; this module overrides it with 35 (the newest compileSdk here) so the app runs without
 * legacy compatibility behaviour on Android 17 (edge-to-edge, current Settings read rules).
 * targetSdk 30 would still install (Android 15 refuses only targetSdk < 24). The root block runs
 * when the application plugin is applied (before this android {} block), so these values win;
 * check with
 * build/intermediates/merged_manifest/release/processReleaseMainManifest/AndroidManifest.xml.
 *
 * Own version numbers: released on its own (experience-desktop-kit-<version>).
 */
android {
    namespace = "com.experience.desktopkit"
    defaultConfig {
        applicationId = "com.experience.desktopkit"
        minSdk = 30
        targetSdk = 35
        versionCode = 1
        versionName = "1.0"
    }
    lint {
        // Not a ROM app: targetSdk 35 is deliberate (the newest platform this repo compiles
        // against). WRITE_SECURE_SETTINGS is granted by the user with adb or root (pm grant).
        disable += setOf("OldTargetApi")
    }
}

dependencies {
    implementation(project(":core-design"))
    testImplementation(libs.junit)
    // Plain JUnit tests of the theme JSON logic: the android.jar stub of org.json only throws.
    // Test-only and used by this module alone, so it is not in the shared version catalog.
    //noinspection UseTomlInstead
    testImplementation("org.json:json:20240303")
    testImplementation(libs.robolectric)
    testImplementation(libs.androidx.test.core)
    // Robolectric native-graphics screenshots of the main screen (previews).
    testImplementation(libs.compose.ui.test.junit4)
    debugImplementation(libs.compose.ui.test.manifest)
}

// CI: Robolectric's own Maven download is unreliable on runners, so the workflow fetches
// android-all with curl and passes the directory here (offline mode), as for :updater.
providers.gradleProperty("robolectric.dependency.dir").orNull?.let { dir ->
    tasks.withType<Test>().configureEach {
        systemProperty("robolectric.offline", "true")
        systemProperty("robolectric.dependency.dir", dir)
        testLogging { exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL }
    }
}
