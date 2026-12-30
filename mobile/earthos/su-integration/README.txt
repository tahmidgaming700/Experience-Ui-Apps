EarthOS su - superuser (root) integration
=========================================

A small, self-contained root helper for EarthOS S builds and the
supported AOSP-based ROMs. It grants a shell the requested uid after an
access check, logs every decision, and is driven by a root daemon that
authenticates callers with kernel-supplied credentials (SO_PASSCRED /
SCM_CREDENTIALS), so a caller cannot forge its uid.

This is ONLY a root helper. It does not touch the device fingerprint,
the security-patch string, SafetyNet, or Play Integrity, and it makes no
claim to pass any attestation.

Status: compile-only. NOT tested on a device. boot_tested = false.


Supported targets
-----------------
  pixelos12            PixelOS 12            Android 12  method: system_overlay
  pixelos13            PixelOS 13            Android 13  method: kernelsu
  pixelexperience12    PixelExperience 12    Android 12  method: system_overlay
  pixelexperience13    PixelExperience 13    Android 13  method: kernelsu

Each target has a matching <target>.conf describing install paths, the
partitions involved, and the root method.

Methods
-------
  system_overlay  (Android 12 targets)
      su is installed into /system/xbin and started by an init service.
      The installer remounts /system read-write, drops the binary + the
      SELinux rule, then restores /system read-only.

  kernelsu        (Android 13 targets)
      The EarthOS 13 builds ship a KernelSU-enabled kernel (CONFIG_KSU=y).
      su is wired to the in-kernel manager; the boot ramdisk is patched by
      the ROM build. The installer writes a manager hint only.


Files
-----
  su.c, su.h             source for the su client + daemon
  Makefile               builds a static aarch64 binary (make; make check)
  su                     prebuilt static aarch64 binary (make output)
  superuser-policy.te    SELinux policy module (su / su_daemon domains)
  pixelos12.conf         PixelOS 12 target
  pixelos13.conf         PixelOS 13 target (KernelSU)
  pixelexperience12.conf PixelExperience 12 target
  pixelexperience13.conf PixelExperience 13 target (KernelSU)
  install-su.sh          installer (auto-detects target or takes one arg)


Build
-----
  make                 # -> static aarch64 'su'
  make check           # verify it is a static aarch64 ELF


Install
-------
  sh install-su.sh                     # auto-detect the running ROM
  sh install-su.sh pixelexperience13   # or name the target explicitly
  sh install-su.sh --list              # list supported targets

Run it from Harmony Recovery or a rooted adb shell with the system
partition available. Reboot afterwards to start the su daemon.


Access policy (su_check_access)
-------------------------------
  root / system / shell    allowed (the trusted developer identities)
  isolated process         always denied
  normal app uid           denied unless listed in /data/adb/su/su.conf
                           as "allow_uid=<uid>" (fail-closed; there is no
                           on-device prompt UI in this build)

Every decision is appended to /data/adb/su/su.log.
