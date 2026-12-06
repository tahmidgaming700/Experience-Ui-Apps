plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
}

// Experience TV Home: the Android TV launcher of the Experience UI TV GSI.
// TV-only: not part of experienceApps, never installed by the phone images.
android {
    namespace = "com.experience.tvlauncher"
    defaultConfig { applicationId = "com.experience.tvlauncher" }
    lint {
        // The TV home is reached through HOME, not from a launcher: listing itself in
        // LEANBACK_LAUNCHER would put the home screen among its own apps.
        disable += "MissingLeanbackLauncher"
    }
}

dependencies {
    implementation(project(":core-design"))
    implementation(libs.androidx.tv.material)
    testImplementation(libs.junit)
    testImplementation(libs.robolectric)
    testImplementation(libs.androidx.test.core)
    // Robolectric native-graphics screenshots of the home screen (design previews).
    testImplementation(libs.compose.ui.test.junit4)
    debugImplementation(libs.compose.ui.test.manifest)
}
