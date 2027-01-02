plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
}

/*
 * EarthOS Updater: a standalone, ordinary app (no system or privileged permissions, no
 * platform signature) for the owner's Huawei Y9 2019 (JKM-LX2). It is not part of any phone ROM image.
 * EarthOS S Desktop preinstalls it as a plain system app (desktop-os/apps.txt): there it runs in
 * its Desktop OS mode (com.experience.updater.desktop), detected by ro.experience.desktop.version.
 *
 * minSdk 30 is fixed (not the experience.minSdk property used by the ROM apps): the app needs the
 * Android 11 storage APIs (StorageVolume.getDirectory / getMediaStoreVolumeName,
 * MediaStore.getExternalVolumeNames) to save updates on the microSD card. It installs on Pixel
 * EarthOS 12.1 (API 32), 13 (33) and Android 14 (34). targetSdk stays 30 like every other
 * EarthOS module (set in the root build.gradle.kts).
 *
 * Own version numbers: the updater is released on its own (experience-updater-<version>).
 */
android {
    namespace = "com.experience.updater"
    defaultConfig {
        applicationId = "com.experience.updater"
        minSdk = 30
        versionCode = 13
        versionName = "1.8.4"
    }
}

dependencies {
    implementation(project(":core-design"))
    // The EarthOS OTA core: the reusable update logic (manifest parsing, build selection,
    // RecoveryPaths/ORS reboot-to-recovery, BetaEnroll, AlturaReleases, the segmented download
    // engine) the updater used to hold directly. Now shared with :settings via this library, so the
    // logic lives in one place; the standalone updater app is unchanged (it just depends on it).
    implementation(project(":updater-core"))
    // Shizuku: run privileged shell commands over binder (root- or ADB-started) when a real su
    // binary can't be exec'd by the app (e.g. phh-su in /data/local/tmp, blocked by SELinux).
    implementation("dev.rikka.shizuku:api:13.1.5")
    implementation("dev.rikka.shizuku:provider:13.1.5")
    testImplementation(libs.junit)
    testImplementation(libs.robolectric)
    testImplementation(libs.androidx.test.core)
    // Robolectric native-graphics screenshots of the main screen (previews).
    testImplementation(libs.compose.ui.test.junit4)
    debugImplementation(libs.compose.ui.test.manifest)
}

// CI: Robolectric's own Maven download is unreliable on runners, so the workflow fetches
// android-all with curl and passes the directory here (offline mode), as for :settings.
providers.gradleProperty("robolectric.dependency.dir").orNull?.let { dir ->
    tasks.withType<Test>().configureEach {
        systemProperty("robolectric.offline", "true")
        systemProperty("robolectric.dependency.dir", dir)
        testLogging { exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL }
    }
}
