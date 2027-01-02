plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
}

/*
 * EarthOS Intelligence: the EarthOS AI assistant, powered by the Claude (Anthropic) Messages API.
 * It is a standalone, ordinary app (no system or privileged permissions) for the owner's
 * Huawei Y9 2019 (JKM-LX2). It is not part of any phone ROM image and is installed by hand.
 *
 * The owner supplies their OWN Anthropic API key in-app (onboarding / settings). The key is kept
 * in Android Keystore-backed EncryptedSharedPreferences (androidx.security.crypto) — never
 * hardcoded, defaulted, or committed (this repository is PUBLIC). No key, no calls: the UI prompts
 * the owner to add one. No telemetry; the only network endpoint is api.anthropic.com.
 *
 * minSdk 30 like every other EarthOS module; targetSdk 30 is set in the root build.gradle.kts.
 * Own version numbers: Intelligence is released on its own (experience-intelligence-<version>).
 */
android {
    namespace = "com.experience.intelligence"
    defaultConfig {
        applicationId = "com.experience.intelligence"
        minSdk = 30
        versionCode = 1
        versionName = "1.0.0"
    }
}

dependencies {
    implementation(project(":core-design"))
    // Android Keystore-backed EncryptedSharedPreferences for the user-supplied API key.
    implementation("androidx.security:security-crypto:1.1.0-alpha06")
    testImplementation(libs.junit)
    testImplementation(libs.robolectric)
    testImplementation(libs.androidx.test.core)
}

// CI: Robolectric's own Maven download is unreliable on runners, so the workflow fetches
// android-all with curl and passes the directory here (offline mode), as for :updater / :settings.
providers.gradleProperty("robolectric.dependency.dir").orNull?.let { dir ->
    tasks.withType<Test>().configureEach {
        systemProperty("robolectric.offline", "true")
        systemProperty("robolectric.dependency.dir", dir)
        testLogging { exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL }
    }
}
