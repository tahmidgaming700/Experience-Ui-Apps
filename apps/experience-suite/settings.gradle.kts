pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}

rootProject.name = "experience-suite"

include(":core-design")

// Each Experience application is an independent APK module. The list is the
// single source of truth used by scripts/rom/collect-app-prebuilts.sh.
val experienceApps = listOf(
    "launcher", "settings", "setupwizard", "dialer", "messages", "contacts",
    "notes", "clock", "calendar", "calculator", "files", "gallery", "camera", "converter",
    "desktop",
)
experienceApps.filter { file(it).isDirectory }.forEach { include(":$it") }

// Android TV-only modules. Kept out of experienceApps on purpose: that list is
// cross-checked against the phone/source ROM (collect-app-prebuilts.sh, Android.bp,
// verify-system-image.py), and the phone images must not install the TV home.
// The TV GSI pipeline (scripts/gsi/repack-tv.sh) picks these up by name.
val experienceTvApps = listOf("tvlauncher")
experienceTvApps.filter { file(it).isDirectory }.forEach { include(":$it") }

// Standalone apps that are never part of any ROM image (not in experienceApps, so they are not
// cross-checked against Android.bp / collect-app-prebuilts.sh): Experience Updater is a normal
// user app installed by hand on the owner's JKM-LX2 (Pixel Experience 12.1 / 13, Android 14).
// Released by .github/workflows/experience-updater-release.yml.
// Experience UI Desktop Kit (desktopkit) is an ordinary user app for the user's OWN gbOS86 build
// (x86_64, Android 17 desktop): wallpaper, Material You accent and device name only. It is copied
// to the gbOS86 FAT volume by the user and is never part of an Experience ROM image.
val experienceStandaloneApps = listOf("updater", "desktopkit")
experienceStandaloneApps.filter { file(it).isDirectory }.forEach { include(":$it") }
