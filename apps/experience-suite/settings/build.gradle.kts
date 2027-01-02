plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
}

android {
    namespace = "com.experience.settings"
    defaultConfig { applicationId = "com.experience.settings" }
}

dependencies {
    implementation(project(":core-design"))
    // The EarthOS OTA core, shared with the standalone :updater app: Settings' "EarthOS Update"
    // section (com.experience.settings.earthos) drives the same check / segmented download / verify
    // / reboot-to-recovery flow through this library instead of duplicating the updater's logic.
    implementation(project(":updater-core"))
    testImplementation(libs.junit)
    testImplementation(libs.robolectric)
    testImplementation(libs.androidx.test.core)
    // Robolectric native-graphics screenshots of the hub and pages (previews).
    testImplementation(libs.compose.ui.test.junit4)
    debugImplementation(libs.compose.ui.test.manifest)
}

// CI: Robolectric's own Maven download is unreliable on runners, so the workflow fetches
// android-all with curl and passes the directory here (offline mode; plain and preinstrumented android-all).
providers.gradleProperty("robolectric.dependency.dir").orNull?.let { dir ->
    tasks.withType<Test>().configureEach {
        systemProperty("robolectric.offline", "true")
        systemProperty("robolectric.dependency.dir", dir)
        testLogging { exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL }
    }
}
