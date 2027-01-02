# EarthOS Setup Wizard

`apps/experience-suite/setupwizard` · `com.experience.setupwizard` · display name **EarthOS Setup**

> **boot_tested=false.** Nothing here has run on real hardware. This is compile /
> structure-validation only. The step/navigation state machine and the provisioned-flag
> completion are unit-tested on the JVM with a fake `SystemSetup`; the Compose UI and the
> privileged `AndroidSystemSetup` are not device-verified.

## What it is

The first-boot setup experience for EarthOS — rebuilt from the old PixelExperience-style
flow into a short, modern, EarthOS-branded wizard. It is the device's first HOME activity
(manifest `intent-filter` priority 5, so it wins over the launcher) until it marks the
device provisioned and disables itself, after which HOME resolves to EarthOS Launcher.

The old flow (Google sign-in, accessibility, date/time, privacy, copy-data, accounts,
navigation) is gone. The new flow is seven steps, hero'd by the original four-point
**EarthOS Intelligence spark** (`ui/EarthSpark.kt`, a brand-gradient star + bloom — NOT any
third-party assistant logo).

## The flow (the state machine)

`model/SetupPage.kt` holds the ordered enum and the pure `SetupFlow` navigator. In order:

1. **WELCOME** — EarthOS wordmark + the Intelligence spark hero + Start (and an emergency
   dialer when telephony is present). Not skippable.
2. **LANGUAGE** — language **and** region on one screen (`ui/pages/LanguageRegionPage.kt`,
   backed by `LocaleCatalog`). The chosen locale is applied by the view model when the user
   leaves the step (the config change recreates the activity; the page is restored from
   `SavedStateHandle`). Not skippable.
3. **NETWORK** — a simple Wi‑Fi screen: shows the live `NetworkStatus` and opens the system
   Wi‑Fi picker (`Settings.ACTION_WIFI_SETTINGS`). Skippable.
4. **SECURITY** — sets a PIN / pattern / password via the system
   `DevicePolicyManager.ACTION_SET_NEW_PASSWORD` screen; reflects
   `KeyguardManager.isDeviceSecure` (`SystemSetup.isDeviceSecure`). Not skippable. This is
   the phone's **real** credential.
5. **FACE_UNLOCK** — the owner's fingerprint sensor is dead hardware, so the wizard offers
   **no fingerprint**; instead it offers camera **look‑to‑unlock** and launches EarthOS Face
   Unlock enrolment (see below). Carries the honest note: convenience‑grade, a photo can
   fool a camera, the PIN/pattern stays required, matching is on‑device. Skippable.
6. **INTELLIGENCE** — introduces the Claude‑powered EarthOS Intelligence assistant, with an
   optional **Add API key** deep‑link and a **Set up later** skip. Skippable.
7. **FINISH** — a summary of the choices + the Finish button (wired to the provisioned
   completion). Not skippable.

`SetupFlow.of(faceUnlock, intelligence)` drops the Face Unlock or Intelligence step when
that standalone add‑on app isn't installed; a saved page id for a dropped step resolves
forward to the next page that is in the flow. The view model computes those flags from
`SystemSetup.isInstalled(...)`.

## Launching the add-on apps (explicit intents)

`ui/AppLinks.kt`:

- **Face Unlock enrolment** — `faceUnlockEnrollIntent()` first targets the explicit
  component `com.experience.faceunlock/.EnrollActivity`; that activity is `exported=false`,
  so when it can't be resolved from here the helper falls back to the Face Unlock app's
  launcher entry (which offers enrolment). Null when the app isn't installed → the page
  shows a **"set up later in Settings"** fallback. Opening it sets a persisted
  `faceEnrollStarted` flag.
- **Intelligence onboarding** — `intelligenceOnboardingIntent()` deep‑links into
  `com.experience.intelligence` via its launch intent with an
  `EXTRA_INTELLIGENCE_ONBOARDING` hint so it opens on "add your API key". Null → fallback.
  The wizard never collects the key itself.

Package ids are load-bearing constants on `SetupViewModel` (`FACE_UNLOCK_PACKAGE`,
`FACE_UNLOCK_ENROLL_ACTIVITY`, `INTELLIGENCE_PACKAGE`).

## Provisioned flag (so the wizard doesn't re-run)

`system/SetupCompletion.kt`, run from `SetupViewModel.finish()`:

1. `markProvisioned()` → `Settings.Global.DEVICE_PROVISIONED = 1` and
   `Settings.Secure.USER_SETUP_COMPLETE = 1`,
2. EarthOS Launcher becomes the HOME role holder (if installed),
3. the status bar is unlocked,
4. the wizard's own HOME activity is disabled.

Every step runs even if an earlier one fails; failures are surfaced on a dialog. On next
boot `SetupActivity` sees `isProvisioned()` and hands straight over to HOME.

## Branding / identifiers

Display text is **EarthOS** (app label "EarthOS Setup"). The `applicationId`
`com.experience.setupwizard` and all `com.experience.*` package ids stay (load‑bearing for
OTA continuity). All user-facing strings are in `res/values/strings.xml`. The spark is an
original mark — no third‑party logos or wordmarks.

## Build & test

- App module listed in `apps/experience-suite/settings.gradle.kts` under `experienceApps`
  (unchanged).
- State machine / view model / provisioned flag: JVM unit tests under
  `src/test/.../model/SetupFlowTest.kt`, `SetupViewModelTest.kt`,
  `system/SetupCompletionTest.kt` (pure Kotlin, fake `SystemSetup`, no device).
