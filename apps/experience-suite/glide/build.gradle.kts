plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
}

/*
 * Experience Glide: a standalone home app for phones with little RAM (first target: the Huawei Y9
 * 2019, JKM-LX2, Kirin 710, 4 GB). An ordinary user app: no root, no platform signature, not part of
 * any ROM image.
 *
 * Deliberately built on plain Views, without Compose or any AndroidX library: the process starts with
 * less to load, and a panel that moves only changes its translation, which the render thread applies
 * to an already recorded display list.
 */
android {
    namespace = "com.experience.glide"
    defaultConfig {
        applicationId = "com.experience.glide"
        minSdk = 30
        versionCode = 1
        versionName = "0.1"
    }
    buildFeatures { compose = false }
}

dependencies {
    testImplementation(libs.junit)
    testImplementation(libs.robolectric)
    testImplementation(libs.androidx.test.core)
}

// Same offline Robolectric switch as :updater.
providers.gradleProperty("robolectric.dependency.dir").orNull?.let { dir ->
    tasks.withType<Test>().configureEach {
        systemProperty("robolectric.offline", "true")
        systemProperty("robolectric.dependency.dir", dir)
        testLogging { exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL }
    }
}
