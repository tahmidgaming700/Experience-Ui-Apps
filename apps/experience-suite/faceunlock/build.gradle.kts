plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
}

/*
 * EarthOS Face Unlock: a standalone, ordinary add-on app (no platform signature) for the owner's
 * Huawei Y9 2019 (JKM-LX2), whose fingerprint sensor is dead hardware. It is NOT part of any phone
 * ROM image (not in experienceApps), so it is not cross-checked against Android.bp /
 * collect-app-prebuilts.sh / the image verifier; it is installed by hand like the EarthOS Updater.
 *
 * It offers CONVENIENCE-GRADE, camera-based "look-to-unlock": after the screen turns on at the
 * lockscreen it uses the FRONT camera + on-device ML Kit face detection to match the enrolled face
 * and auto-dismiss the keyguard. It NEVER replaces or weakens the PIN/pattern, which always stays
 * required as the real credential and as the fallback. All matching is on-device; nothing leaves
 * the phone (no INTERNET permission). boot_tested=false: unverified on real hardware.
 *
 * Own versioning is irrelevant (released with the suite); it uses the shared experience.versionName
 * / experience.versionCode from the root build.gradle.kts. minSdk follows experience.minSdk (30).
 */
android {
    namespace = "com.experience.faceunlock"
    defaultConfig {
        applicationId = "com.experience.faceunlock"
    }
}

dependencies {
    implementation(project(":core-design"))

    // CameraX: front-camera preview (enrol) and a brief ImageAnalysis stream (unlock).
    implementation(libs.camerax.core)
    implementation(libs.camerax.camera2)
    implementation(libs.camerax.lifecycle)
    implementation(libs.camerax.view)
    implementation(libs.kotlinx.coroutines.android)
    // LifecycleService: a Service that is a CameraX LifecycleOwner for the brief unlock scan.
    implementation("androidx.lifecycle:lifecycle-service:2.8.7")

    // On-device face detection. Bundled model (no Google Play services dependency) so it works on
    // a rooted GSI that may lack GMS. Detection only: landmarks/contours + eye-open probability;
    // no recognition/attestation service, no network.
    implementation("com.google.mlkit:face-detection:16.1.7")

    // Android Keystore-backed EncryptedSharedPreferences for the enrolled face template.
    implementation("androidx.security:security-crypto:1.1.0-alpha06")

    testImplementation(libs.junit)
    testImplementation(libs.robolectric)
    testImplementation(libs.androidx.test.core)
}

// CI: Robolectric's own Maven download is unreliable on runners; the workflow passes a fetched
// android-all directory here (offline mode), as for :updater and :settings.
providers.gradleProperty("robolectric.dependency.dir").orNull?.let { dir ->
    tasks.withType<Test>().configureEach {
        systemProperty("robolectric.offline", "true")
        systemProperty("robolectric.dependency.dir", dir)
        testLogging { exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL }
    }
}
