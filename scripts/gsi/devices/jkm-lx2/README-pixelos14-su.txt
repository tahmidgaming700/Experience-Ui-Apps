PixelOS 14 (Android 14) WITH PHH SU (ROOT) - personal build for one Huawei Y9 2019 (JKM-LX2)
=========================================================================================

This is the su variant of the personal PixelOS 14 build. It is the same zip as the plain build
(same PixelOS 14 base, same removals, same Iceows kernel, same installer that backs up the kernel
to the microSD card and keeps your data), except that phh's superuser (phh su) is added to
the system image, and ro.system.build.date.utc is raised by one second so the Experience
Updater can tell this build from the plain one. Everything in the plain build's notes further
below applies to this zip too, including every flashing risk.

Root (phh su)
  * Four files are added, exactly as phh's own TrebleDroid builds ship them (pinned by SHA-256 in
    scripts/gsi/phh-su/manifest.json, taken from phhusson/treble_experimentations v416):
      /system/bin/phh-su                 su daemon and client (u:object_r:phhsu_exec:s0)
      /system/xbin/su                    AOSP debug su, set-user-ID root, only for root and the
                                         shell (adb) user (04750 root:shell, u:object_r:su_exec:s0)
      /system/etc/init/su.rc             starts "sudaemon" (/system/bin/phh-su --daemon) at boot
      /system/app/me.phh.superuser/      the Superuser app, which is meant to ask you to allow
                                         or deny each app's root request (not tried)
    PixelOS's own SELinux policy already contains phh su's rules and labels (it is built on
    TrebleDroid, whose policy has them even when no su is shipped); nothing in the policy is
    changed. Every other file of the image is the plain build's, byte for byte, except the one
    date line in /system/build.prop.
  * ONLY APPS THAT RUN /system/bin/phh-su CAN GET ROOT (the Experience apps do). There is no su
    command apps can see: Termux's "su", most root apps and root checkers will say there is no
    root.
  * ROOT MEANS AN APP YOU ALLOW CAN DO ANYTHING: read and change every app's data, your
    accounts and passwords, install or remove anything, and change the system for good. Only
    allow apps you trust, and deny requests you did not expect. Banking apps and Google Play's
    integrity checks may refuse to work on a phone with su.
  * SELinux is PERMISSIVE on this phone (Iceows' kernel), so SELinux does not limit root either.
  * USB debugging is on without authorisation in this userdebug build, and /system/xbin/su can
    be run by the adb shell user: anyone with your unlocked phone and a USB cable gets a root
    shell without a prompt. Turn off USB debugging in Developer options if that matters to you.
  * The Superuser app was made for old Android versions (it targets Android 5.1). Whether it
    runs on Android 14 is untried; if it does not, phh su denies every root request. If it does,
    Android 14 may show "This app was built for an older version of Android" when it first asks.
    phh su on Android 14 has NOT been tried on this phone.
  * To remove root, install the plain PixelOS 14 zip (it keeps your data and writes the whole
    system partition again).

NOT BOOT-TESTED. Nobody has installed this zip on a phone or booted the system it writes.

-----------------------------------------------------------------------------------------
The plain PixelOS 14 build's notes (all of it applies to this zip, apart from root):
-----------------------------------------------------------------------------------------

