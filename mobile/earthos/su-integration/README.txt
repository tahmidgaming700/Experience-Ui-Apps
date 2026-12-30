EarthOS S — SU (Root) Integration
===================================
Manufacturer: Harmony

Integrates root access (su) into PixelOS 12 and PixelOS 13 builds,
so every EarthOS S installation ships with root out of the box.

What is included
----------------
  su.c / su.h       Source for the su binary (C, aarch64 static)
  Makefile           Cross-compile: make CC=aarch64-linux-gnu-gcc
  install-su.sh      Installer script (run in recovery or from
                     the dual-boot installer)
  superuser-policy.te  SELinux policy module for the su domain
  pixelos12.conf     Config for PixelOS 12 (Android 12, API 31)
  pixelos13.conf     Config for PixelOS 13 (Android 13, API 33)

How root works
--------------
  PixelOS 12:
    - setuid su binary at /system/xbin/su
    - SELinux policy granting su domain full access
    - su daemon started via init on boot
    - build.prop patched: ro.debuggable=1, persist.sys.root_access=3

  PixelOS 13:
    - same as 12, plus:
    - if kernel has CONFIG_KSU=y, KernelSU is used as the primary
      root provider (the su binary still works as a fallback)
    - KernelSU Manager APK installed to /system/app/

Access control
--------------
  The su binary checks the caller UID:
    - 0 (root), 1000 (system), 2000 (shell): always allowed
    - 10000-19999 (apps): allowed if listed in /data/su/su.conf,
      or if persist.sys.root_access >= 1
    - all others: denied

  Every access attempt is logged to /data/su/su.log.

  To allow a specific app:
    echo "allow 10123" >> /data/su/su.conf

  To allow all apps:
    echo "allow *" >> /data/su/su.conf

How to install
--------------
  Option A: from recovery
    1. Flash PixelOS 12 or 13.
    2. Mount /system read-write.
    3. Run: sh install-su.sh --system /system
    4. Reboot.

  Option B: from the dual-boot installer
    The dual-boot installer calls install-su.sh automatically
    when setting up the EarthOS S system partition.

  Option C: build the su binary yourself
    make CC=aarch64-linux-gnu-gcc
    make install DESTDIR=/path/to/system-mount

Build the su binary
-------------------
  Requires: aarch64-linux-gnu-gcc (cross-compiler)

    make CC=aarch64-linux-gnu-gcc
    make check   # verifies it is a static aarch64 ELF

  The resulting binary is ~40 KB, statically linked, no external
  dependencies.

Notes
-----
  - BOOT_TEST_RESULT: Not tested on any phone.  Compile / QEMU only.
  - The su binary is set to mode 6755 (setuid + setgid root).
  - Log rotation: when su.log exceeds 1 MB, it is renamed to
    su.log.old and a new log is started.
  - The SELinux policy grants the su domain unrestricted access.
    This is intentional for a development / power-user OS.
