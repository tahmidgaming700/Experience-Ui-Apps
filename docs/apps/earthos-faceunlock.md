# EarthOS Face Unlock

`apps/experience-suite/faceunlock` · `com.experience.faceunlock` · display name **EarthOS Face Unlock**

> **boot_tested=false.** Nothing here has run on real hardware. This is a
> **convenience-grade** camera face unlock: compile / structure-validation only, unverified on the
> owner's Huawei Y9 2019 (JKM-LX2). It is less secure than a fingerprint or a dedicated face sensor.

## Why it exists

The owner's fingerprint sensor (and its cable) is **dead hardware** — Settings shows no fingerprint
or face-unlock option at all, and the broken flex cable would have to be replaced at a repair shop.
As a software stopgap the owner chose **"look-to-unlock"**: after the screen turns on at the lock
screen, the **front camera** briefly looks for the enrolled face and, on a confident match, asks the
system to dismiss the keyguard.

It is a **standalone add-on app** installed by hand (like EarthOS Updater / Intelligence), **not**
part of any phone ROM image — so it is deliberately left out of the cross-checked `experienceApps`
list in `settings.gradle.kts` (it is in `experienceStandaloneApps`) and is not wired into
Android.bp / `collect-app-prebuilts.sh` / the image verifier.

## Security tradeoff (stated honestly in the UI)

- **Less secure than a fingerprint.** A photo of the enrolled person can sometimes fool it.
- The match is a **geometric descriptor** from ML Kit face landmarks (eye/nose/mouth/cheek/ear
  offsets + head pose), not a deep-learning identity embedding and not a biometric attestation.
- **The PIN/pattern is never replaced or weakened.** On no-match, timeout, or any error the app does
  nothing and the normal lock screen stays. `DismissKeyguardActivity` only calls
  `KeyguardManager.requestDismissKeyguard`; if the device requires a credential to leave the lock
  screen, the system still enforces it.
- **Best-effort liveness** only: an optional "require eyes open" gate (ML Kit eye-open probability).
  This is **not** real anti-spoofing.

## Module layout

| Area | Files |
|------|-------|
| Pure logic (JVM-unit-tested) | `logic/FaceTemplate.kt` (normalise, cosine, average, threshold match, serialise), `logic/FaceEmbedding.kt` (landmarks → scale/translation-invariant vector), `logic/FaceMatcher.kt` (NotEnrolled / Match / NoMatch decision), `logic/TemplateStore.kt` (store interface + in-memory) |
| Camera / ML Kit | `camera/FaceDetection.kt` (detector options, `Face` → geometry, liveness), `camera/FaceScanner.kt` (CameraX front-camera `ImageAnalysis` → embedding flow) |
| Secure store | `store/SecureTemplateStore.kt` (Android-Keystore `EncryptedSharedPreferences`) |
| UI | `MainActivity.kt`, `ui/FaceUnlockHome.kt` (status, honest framing, toggles), `EnrollActivity.kt`, `ui/EnrollScreen.kt` (front-camera enrol) |
| Service / keyguard | `service/ScreenUnlockService.kt` (foreground watcher), `service/BootReceiver.kt`, `service/UnlockAdminReceiver.kt` (empty-policy device admin), `unlock/DismissKeyguardActivity.kt` |
| Settings | `FacePrefs.kt` (enable, require-eyes-open, auto vs tap-to-scan) |

## Enrol → match pipeline

1. **Enrol** (`EnrollScreen`): CameraX binds the **front** camera preview; `FaceScanner` runs ML Kit
   face detection (bundled model, `com.google.mlkit:face-detection`) on frames; the largest face's
   landmarks are turned into a fixed 22-float, scale/translation-invariant vector
   (`FaceEmbedding.embed`). A few usable frames are **averaged + L2-normalised** into one
   `FaceTemplate` and saved.
2. **Store**: the template is serialised to a short text line and written to
   **Keystore-backed `EncryptedSharedPreferences`**, private to the app. **No image, no raw frame,
   and nothing leaves the device.**
3. **Unlock** (`ScreenUnlockService`): a low-profile foreground service registers an
   `ACTION_SCREEN_ON` receiver (which cannot be declared in the manifest). When the keyguard is
   locked and auto-scan is on, it runs **one brief** front-camera scan (≤5 frames, ~2.5 s), embeds
   each frame and asks `FaceMatcher` to compare against the enrolled template by **cosine similarity
   ≥ threshold (default 0.92)**.
4. **Keyguard dismiss**: on `Match`, `DismissKeyguardActivity` (shown over the keyguard) calls
   `requestDismissKeyguard`. On `NoMatch` / timeout / error, nothing happens and the PIN/pattern lock
   remains.

## Privacy: on-device only

- **No `INTERNET` permission.** No networking or telemetry APIs anywhere in the module.
- All detection and matching run on-device; face data is never uploaded or logged.

## Tests

- **Kotlin unit tests** (`src/test`, pure JVM, no camera/device): `FaceTemplateTest` (normalise /
  cosine / average / threshold / (de)serialise), `FaceMatcherTest` (enrolled-store wrapper +
  NotEnrolled/Match/NoMatch, custom thresholds, best-frame-in-batch, length-mismatch safety),
  `FaceEmbeddingTest` (fixed dim, scale/translation invariance, degenerate input). Run with
  `./gradlew :faceunlock:test`.
- **Static checks** (`tests/androui/test_faceunlock.py`, stdlib, runs in `pytest`): standalone
  registration with `com.experience.faceunlock` kept, Kotlin brace/paren/bracket balance + internal
  import resolution, **no internet permission / no network libs**, manifest wiring (camera FGS,
  guarded device-admin, show-when-locked dismiss activity), empty device-admin policy, and the
  honest UI framing + preserved PIN fallback.
