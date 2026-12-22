# Experience Desktop (`com.experience.desktopos`)

The desktop shell of **Experience Desktop OS 1.0**, an x86_64 PC operating system remastered from
BlissOS 16.9.7 FOSS (Android 13). It is installed as a privileged system app at
`/system/priv-app/ExperienceDesktop/ExperienceDesktop.apk` (see `desktop-os/apps.txt`) and replaces the
base's desktop shells (Taskbar, Smart Dock), which the remaster removes.

Status: built and unit-tested (JVM and Robolectric, Android 13 runtime). It has not been tested on a real PC,
and nothing here has run in an emulator yet; only what the CI QEMU boot test of the image actually shows
may be claimed about it.

## What it does

- **Desktop** (`ui/DesktopActivity`, the HOME activity): the system wallpaper shows through; the
  Experience wallpaper (drawn in code by `model/WallpaperRenderer`, the same artwork as the Desktop Kit)
  is set once on first run. Desktop icons (Open, Pin to taskbar, Remove, App info), and a right-click /
  long-press desktop menu: Open Files, Change wallpaper, Restore Experience wallpaper, Sort icons,
  Display settings, Personalize, Settings. Typing on the desktop opens Start with that search.
- **Taskbar** (bottom or left): Start button, search box, pinned apps and running windows (one button
  per app; the focused window is highlighted; click focuses, click again cycles an app's windows;
  right-click: Open, Pin/Unpin, App info, Force stop), and a tray with the notification count, network,
  volume, battery (hidden without a battery), clock and date, and quick settings.
- **Start menu** (`ui/FlyoutActivity`): search (Enter opens the best match), pinned apps, recent apps,
  All apps as a grid or an A-Z list, per-app menu (Pin to Start / taskbar, Add to desktop, App info,
  Uninstall), the device name, Experience Desktop settings and Power (Lock, Sleep, Restart, Shut down).
  The Home key, Ctrl+Esc, the Search key, the keyboard's All apps key and (see below) the Meta key open
  and close it.
- **Windows**: apps open as resizable freeform windows, cascaded, or filling the desktop above the
  taskbar with "Open apps maximized".
- **Experience Desktop settings** (`ui/SettingsActivity`, also in any launcher): taskbar position,
  desktop icons, pinned apps (reorder, unpin, reset), open maximized, freeform status, system / 12 / 24-hour
  clock, Meta key, accent colour (shared with the Experience apps through core-design's
  `experience_theme_seed`), wallpaper, notification access, About Experience Desktop OS (version from
  `ro.experience.desktop.version`, else the shell's own; base "BlissOS 16.9.7 FOSS (Android 13)";
  kernel and its source) and Open-source licences.
- Mouse and keyboard: hover and focus highlights, right-click menus (`MotionEvent` secondary button via
  Compose pointer events), Tab / arrow-key focus, Esc closes menus and flyouts. Touch: tap and long-press.
  Sizes are in dp, from 1280x720 to 3840x2160 (see the screenshot tests).

Build (from `apps/experience-suite`, Android SDK at `ANDROID_HOME`):

    ./gradlew :desktopos:assembleRelease :desktopos:testDebugUnitTest :desktopos:lintDebug

`desktopos/build/outputs/apk/release/desktopos-release-unsigned.apk` is signed later by CI. Offline
Robolectric: `-Probolectric.dependency.dir=DIR` with `android-all-instrumented-13-robolectric-9030017-i7.jar`
in DIR. Screenshots go to `$EXPERIENCE_PREVIEW_DIR`.

## How it becomes the default home (Android 13)

All references are to AOSP `android13-release`.

1. The HOME **role** decides the default home. `RoleService` (packages/modules/Permission
   `service/java/com/android/role/RoleService.java`) asks PermissionController to grant default roles at
   user start and again on every `ACTION_PACKAGE_ADDED/CHANGED/REMOVED` when the package-state hash
   changes; the hash includes each package's enabled and disabled components
   (`services/core/java/com/android/server/policy/role/RoleServicePlatformHelperImpl.java`,
   `computePackageStateHash`).
2. `RoleControllerServiceImpl.onGrantDefaultRoles`
   (PermissionController `role/service/RoleControllerServiceImpl.java`) removes holders that no longer
   qualify and, when a role has no holder, adds its default holders or else its **fallback holder**.
   `android.app.role.HOME` in `PermissionController/res/xml/roles.xml` has no `defaultHolders`, so the
   fallback decides.
3. `HomeRoleBehavior.getFallbackHolder()` (PermissionController `role/model/HomeRoleBehavior.java`)
   queries `MAIN` + `HOME` activities, skips the Settings app (its `FallbackHome`), and returns the
   package with the **unique highest intent-filter priority**; a tie returns null (then the platform's
   resolver would show a chooser).
4. PackageManager keeps an intent-filter priority above 0 only for **privileged apps on the system
   image** (`services/core/java/com/android/server/pm/resolution/ComponentResolver.java`,
   `adjustPriority`: non-privileged apps are capped to 0; filters with the protected actions SEND,
   SENDTO, SEND_MULTIPLE or VIEW are capped too).
5. Independently of the role, `ResolveIntentHelper.chooseBestActivity`
   (`services/core/java/com/android/server/pm/ResolveIntentHelper.java`) starts the first match without a
   chooser when its priority differs from the second one's.

HOME activities in the base image (read from its APKs): `org.zeroxlab.util.tscal/.TSCalibrationStartup`
priority 100 (disables itself at first start), `com.android.provision/.DefaultActivity` priority 1
(disables itself), `com.android.launcher3` QuickstepLauncher 0 (stays: it is the recents provider),
`com.farmerbb.taskbar` and `cu.axel.smartdock` 0 (removed by the remaster), Settings `FallbackHome`
-1000, and ManagedProvisioning's PostEncryptionActivity 10 (`enabled=false`).

`ui/DesktopActivity` declares `MAIN` + `HOME` + `DEFAULT` + `LAUNCHER_APP` with **priority 2**: above
Provision and Launcher3, below the one-shot touchscreen calibration (which still runs first). So at
first boot the role goes to TSCalibration2, it disables itself, the package change re-runs the grant,
and the fallback is now the shell (unique priority 2): no chooser. Because the shell outranks
Provision, Provision never becomes the home on its own; the shell's first-run setup
(`model/FirstRun`) therefore starts `com.android.provision/.DefaultActivity` explicitly while
`Settings.Global.device_provisioned` is 0 (Provision sets `device_provisioned` and
`user_setup_complete`, then disables itself). Without a Provision app the shell sets those two values
itself, as Provision would.

What the image must contain for this:
- the APK in `/system/priv-app/` (priority > 0 needs a privileged app on the system partition);
- no other enabled HOME activity with priority >= 2 (TSCalibration2 is fine: it disables itself);
- `desktop-os/overlay/system/etc/permissions/privapp-permissions-com.experience.desktopos.xml` (the base's
  `/system/build.prop` sets **`ro.control_privapp_permissions=enforce`**: a privileged permission
  requested by a privileged app but not allow-listed makes PermissionManagerService stop the boot);
- `desktop-os/overlay/system/etc/sysconfig/experience-desktopos.xml` (hidden-API allow-list, below).

A QEMU test can check: `cmd role get-role-holders android.app.role.HOME` prints
`com.experience.desktopos`, and `dumpsys activity activities | grep -E 'topResumedActivity|ResumedActivity'`
shows `com.experience.desktopos/.ui.DesktopActivity`.

## Freeform windows (Android 13)

- `Settings.Global.enable_freeform_support` (`DEVELOPMENT_ENABLE_FREEFORM_WINDOWS_SUPPORT`) or the
  `android.software.freeform_window_management` feature turns freeform on. WindowManagerService's
  `SettingsObserver.updateFreeformWindowManagement()` applies a change at once (no reboot).
- `force_resizable_activities` makes every activity resizable and `enable_non_resizable_multi_window`
  (Android 12+) lets non-resizable apps into windows too. The shell turns all three on once, on first
  run (`WRITE_SECURE_SETTINGS`, signature|privileged|development|role|installer), and never writes them
  again, so a user who turns them off in Developer options keeps that choice; Experience Desktop
  settings can turn them back on.
- A display opens new tasks as windows by itself only in desktop mode: `DisplayWindowSettings`
  uses `WINDOWING_MODE_FREEFORM` when freeform is supported and the device has `FEATURE_PC` (BlissOS's
  PC-Mode boot entry binds `pc.xml`) or the display forces desktop mode. Otherwise
  `TaskLaunchParamsModifier` needs launch bounds plus the freeform launch windowing mode. The shell
  passes `ActivityOptions.setLaunchBounds()` (public) and `setLaunchWindowingMode(5)` (hidden, by
  reflection); if that fails the app opens full screen. `SafeActivityOptions.checkPermissions` puts no
  permission on either.
- Android 13 freeform windows have the platform's caption bar (maximize, close). Other apps cannot
  minimize a window; the Home key brings the desktop to the front.

### Limits of a home-screen taskbar (Android 13)

The desktop and its taskbar are one HOME activity. Android 13 stacks every app window (freeform task)
above the home task, and a tap on the home window does not bring it forward
(`WindowManagerService.handleTaskFocusChange` ignores home). So:

- **A window can cover the taskbar.** A window dragged over it, or switched to full screen with the
  caption's maximize button, hides the taskbar until the desktop comes to the front: press Home or the
  Meta key, or Ctrl+Esc. New windows are placed inside the work area above the taskbar, but the shell
  cannot keep the user from moving them: reserving the taskbar's space needs a system bar window,
  which a privileged app cannot add on Android 13.
- **Menus are not covered.** The Start menu, the tray flyouts and the right-click menus of the
  desktop, its icons and the taskbar open in the shell's own full-screen flyout task
  (`ui/FlyoutActivity`), which is started above every window; a popup of the desktop window would
  open behind any window that overlaps it.
- **No single-window close.** Removing another app's task needs REMOVE_TASKS (signature|recents|role),
  so the taskbar offers only **Force stop** (FORCE_STOP_PACKAGES): it closes every window of the app at
  once without saving and cancels its alarms and jobs until it is opened again. The shell asks first,
  and does not offer it for itself, clock and calendar apps, or apps that hold SCHEDULE_EXACT_ALARM /
  USE_EXACT_ALARM. Each window's own caption close button closes just that window.
- **"Open" on a running app** brings its window forward; whether an app can have a second window is
  up to the app.

## Permissions

| Permission | Protection (AOSP 13) | Used for |
| --- | --- | --- |
| REAL_GET_TASKS | signature\|privileged | Taskbar windows (`ActivityManager.getRunningTasks`, polled every second while visible: TaskStackListener is hidden) |
| WRITE_SECURE_SETTINGS | signature\|privileged\|development\|role\|installer | Freeform switches, Meta key, accent, provisioning fallback |
| REBOOT | signature\|privileged | Restart (`PowerManager.reboot`) |
| SHUTDOWN | signature\|privileged\|role | Shut down (framework `ShutdownActivity`, `com.android.internal.intent.action.REQUEST_SHUTDOWN`) |
| ACCESS_NOTIFICATIONS | signature\|privileged\|appop | Tray count (`INotificationManager.getActiveNotificationsWithAttribution`) |
| FORCE_STOP_PACKAGES | signature\|privileged | Taskbar > Force stop, after a confirmation (`ActivityManager.forceStopPackage`) |
| REORDER_TASKS, EXPAND_STATUS_BAR, SET_WALLPAPER, QUERY_ALL_PACKAGES, ACCESS_NETWORK_STATE, ACCESS_WIFI_STATE, REQUEST_DELETE_PACKAGES | normal | Focus windows, system panels, wallpaper, app list, tray, uninstall |

The six privileged ones are exactly the entries of the privapp allow-list
(`tests/desktopos/test_shell_app.py` checks it). Not possible for a privileged app on Android 13, so not
used:

- **Lock / Sleep**: `PowerManager.goToSleep` needs DEVICE_POWER and silent device-admin activation needs
  MANAGE_DEVICE_ADMINS (both signature|role). The shell uses `DevicePolicyManager.lockNow()` through a
  device admin with the force-lock policy only; the user allows it once in the system's consent
  screen. Both actions turn the screen off and lock.
- **Notification listener grant**: `ManagedServices` keeps approvals in NotificationManagerService's own
  policy file. `Settings.Secure.enabled_notification_listeners` is read only to migrate a policy file
  that has no managed-services section (`readPolicyXml` > `ManagedServices.migrateToXml`) and when
  restoring a backup, so writing it at run time grants nothing; `setNotificationListenerAccessGranted`
  needs MANAGE_NOTIFICATION_LISTENERS (signature|installer). So the shell never writes that setting: it
  counts with ACCESS_NOTIFICATIONS, and uses its own `NotificationCountService` if the user grants
  notification access. (On a fresh `/data` NotificationManagerService applies
  `config_defaultListenerAccessPackages`, so an image overlay could pre-grant it; 1.0 does not.)

## Meta (logo) key

`PhoneWindowManager.interceptKeyBeforeDispatching` consumes a lone `KEYCODE_META_LEFT/RIGHT` press and
calls `launchAssistAction` (SearchManager > SystemUI `AssistManager`), which starts the component in
`Settings.Secure.assistant` with `ACTION_ASSIST`. Apps never receive the key. On first run, and only
when no assistant is configured, the shell sets that setting to `ui/StartKeyActivity`, which toggles
Start (setting "Meta key opens Start"; turning it off clears the value again). Whether BlissOS's
SystemUI follows this path is not verified. `KEYCODE_ALL_APPS` starts `ACTION_ALL_APPS`, also handled
by `StartKeyActivity`; the Home key, Ctrl+Esc and the Search key always work.

## Hidden APIs

`system/Hidden.kt`, each guarded with a fallback: `ActivityOptions.setLaunchWindowingMode`,
`StatusBarManager.expandNotificationsPanel` / `expandSettingsPanel`,
`NotificationManager.getService().getActiveNotificationsWithAttribution`,
`ActivityManager.forceStopPackage`, `SystemProperties.get`. The image allow-lists the shell with
`<hidden-api-whitelisted-app>` in `/system/etc/sysconfig/experience-desktopos.xml` (SystemConfig reads
`/system/etc/sysconfig` with ALLOW_ALL; `ApplicationInfo.isAllowedToUseHiddenApis()` then exempts a
system app on that list).

## Without privileges

Sideloaded as a normal app the shell still runs as a home screen: apps open full screen, the taskbar
shows pinned apps only, Restart / Shut down / Force stop are unavailable with a message, and the desktop and
settings list what is limited and why (`model/Capabilities`). Nothing throws when a permission is
missing (`SystemAndroidTest`).

## Tests

- `src/test/.../model/*Test.kt` (JVM): pins, search ranking, A-Z index, default apps, task list
  mapping and stable order, taskbar click, window geometry from 720p to 4K, first-run decisions,
  capability messages, battery / notification count / clock / About.
- `SystemAndroidTest` (Robolectric, Android 13): grants, setup with and without
  WRITE_SECURE_SETTINGS, provisioning fallback, Meta key claim / release, accent sharing, power
  actions without permission, store persistence, launch with and without freeform, wallpaper, HOME
  activities by component and the apps never force-stopped, the taskbar menu (Force stop asks first),
  and the flyout's start/stop balance.
- `PreviewScreenshots` (Robolectric native graphics, Android 13): desktop at 1920x1080 (also 1280x720
  and 3840x2160, and with the taskbar on the left), desktop menu, Start menu (pinned, power, all apps
  list and grid, search), tray flyouts, settings (privileged and sideloaded), About, licences.

Not verified: anything on a device, emulator or real PC; the HOME role outcome, freeform launches,
hidden-API access, the Meta key path, power actions and the notification count on BlissOS itself,
and whether the right-click menus land exactly under the pointer when they open in the flyout task.
