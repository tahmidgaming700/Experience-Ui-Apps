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

// Each EarthOS application is an independent APK module. The list is the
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

// Standalone apps that are never part of any phone ROM image (not in experienceApps, so they are not
// cross-checked against Android.bp / collect-app-prebuilts.sh): EarthOS Updater is a normal
// user app installed by hand on the owner's JKM-LX2 (Pixel Experience 12.1 / 13, Android 14),
// released by .github/workflows/experience-updater-release.yml; EarthOS S Desktop also
// preinstalls it (desktop-os/apps.txt), where it runs in its Desktop OS mode.
// EarthOS Desktop Kit (desktopkit) is an ordinary user app for the user's OWN gbOS86 build
// (x86_64, Android 17 desktop): wallpaper, Material You accent and device name only. It is copied
// to the gbOS86 FAT volume by the user and is never part of an EarthOS ROM image.
// EarthOS Desktop (desktopos, com.experience.desktopos) is the desktop shell of EarthOS Desktop
// OS (a remaster of BlissOS 16.9.7 FOSS, Android 13, for x86_64 PCs): a privileged app of that image
// only (desktop-os/apps.txt), never part of an EarthOS ROM, so it is not in experienceApps either.
// EarthOS Intelligence (com.experience.intelligence) is the EarthOS AI assistant — a normal user
// app the owner installs by hand, powered by the user's own Anthropic (Claude) API key. Like the
// updater it is never part of a phone ROM image (not in experienceApps, so not cross-checked
// against Android.bp / collect-app-prebuilts.sh / verify-system-image.py).
// EarthOS Face Unlock (com.experience.faceunlock) is a standalone add-on app the owner installs by
// hand on the JKM-LX2 (whose fingerprint sensor is dead hardware): camera-based look-to-unlock.
// Like the updater it is never part of a phone ROM image (not in experienceApps, so not
// cross-checked against Android.bp / collect-app-prebuilts.sh / verify-system-image.py).
// boot_tested=false; convenience-grade, the PIN/pattern stays the real credential and fallback.
val experienceStandaloneApps = listOf("updater", "desktopkit", "desktopos", "intelligence", "faceunlock")
experienceStandaloneApps.filter { file(it).isDirectory }.forEach { include(":$it") }

// Shared library modules (folded into whichever APK depends on them; never an app on their own, so
// NOT in experienceApps / experienceStandaloneApps and never collected by collect-app-prebuilts.sh).
// :updater-core is the EarthOS OTA core — the reusable update logic (manifest parsing, build
// selection, RecoveryPaths/ORS reboot-to-recovery, BetaEnroll, AlturaReleases, the segmented
// download engine) shared by the standalone :updater app AND :settings, so Settings can offer the
// same "EarthOS Update" flow without duplicating the updater's logic.
val experienceLibraries = listOf("updater-core")
experienceLibraries.filter { file(it).isDirectory }.forEach { include(":$it") }
