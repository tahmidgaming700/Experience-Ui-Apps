plugins {
    alias(libs.plugins.android.library)
    alias(libs.plugins.kotlin.android)
}

/*
 * :updater-core — the EarthOS OTA "core": the reusable, UI-free update logic shared by BOTH the
 * standalone EarthOS Updater app (:updater) and EarthOS Settings (:settings). It holds the OTA
 * manifest parsing (schema 1 + 2, pixel-experience-jkm-lx2.json), build Selection, the OsBuild /
 * Manifest / Offer model, RecoveryPaths (OpenRecoveryScript / Harmony reboot-to-recovery),
 * BetaEnroll, AlturaReleases, OsLane, InstallSteps, DeviceGate, InstallRecords, and the aria2c-style
 * multi-connection segmented download engine (download/Segmenter). Nothing here is Compose or app
 * plumbing: no Prefs, MediaStore, Shizuku, notifications or Activity — those stay in each consumer.
 *
 * It is a plain Android library (no applicationId, never shipped on its own): it is folded into
 * whichever APK depends on it. Extracting it lets Settings offer the SAME EarthOS Update flow the
 * standalone updater does without duplicating the logic, while the standalone :updater app keeps
 * building exactly as before (it just depends on this core). boot_tested stays false.
 *
 * Self-configured like :core-design: the root build.gradle.kts subprojects block configures only
 * com.android.application modules, so a library module sets its own compileSdk / minSdk / Java 17.
 */
android {
    namespace = "com.experience.updater.core"
    compileSdk = 35

    defaultConfig {
        minSdk = providers.gradleProperty("experience.minSdk").map { it.toInt() }.getOrElse(30)
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    testOptions { unitTests.isIncludeAndroidResources = true }
    lint {
        abortOnError = true
        checkDependencies = false
        disable += setOf("GradleDependency", "NewerVersionAvailable", "AndroidGradlePluginVersion")
    }
}

dependencies {
    // org.json ships with the Android platform; the only runtime library the core needs is
    // coroutines (the segmented Segmenter launches per-connection jobs). Kept as a lean logic
    // library — deliberately NOT depending on :core-design, so pulling the OTA core into Settings
    // or the updater never drags in Compose.
    implementation(libs.kotlinx.coroutines.android)

    testImplementation(libs.junit)
    testImplementation(libs.robolectric)
    testImplementation(libs.androidx.test.core)
}

// CI: Robolectric's own Maven download is unreliable on runners, so the workflow fetches
// android-all with curl and passes the directory here (offline mode), as for :settings / :updater.
providers.gradleProperty("robolectric.dependency.dir").orNull?.let { dir ->
    tasks.withType<Test>().configureEach {
        systemProperty("robolectric.offline", "true")
        systemProperty("robolectric.dependency.dir", dir)
        testLogging { exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL }
    }
}
