Y9 Root Helper
==============
Temporary root attempt tool for Huawei Y9 2019 (JKM-LX2).
Kernel 4.9.148, aarch64, Android 12 GSI.

PURPOSE: Get temporary root to dd-flash erecovery_ramdisk partition,
which fastboot refuses to write.

WARNING: These exploits may crash or reboot your phone. Each runs in
a subprocess so crashes are contained. No data is modified unless an
exploit succeeds and you provide an erecovery image.

EXPLOITS INCLUDED:
  CVE-2019-2215  Binder UAF (most likely — Huawei Y9 listed as affected)
  CVE-2019-13272 ptrace TRACEME race (4.9.148 is in vulnerable range)
  CVE-2016-5195  Dirty COW (long shot — likely patched in 4.9)

SETUP:
  On build machine (already done if you have the bin/ folder):
    bash build.sh

  Push to phone:
    adb push root-helper/ /data/local/tmp/root-helper/

  Run probe (safe, checks for root paths):
    adb shell sh /data/local/tmp/root-helper/probe.sh

  Run all exploits:
    adb shell sh /data/local/tmp/root-helper/run-all.sh

  Run all exploits + flash erecovery if root obtained:
    adb shell sh /data/local/tmp/root-helper/run-all.sh /sdcard/erecovery.img

  Run individual exploits:
    adb shell /data/local/tmp/root-helper/bin/binder_uaf --probe
    adb shell /data/local/tmp/root-helper/bin/binder_uaf --exploit /system/bin/sh
    adb shell /data/local/tmp/root-helper/bin/ptrace_race --probe
    adb shell /data/local/tmp/root-helper/bin/ptrace_race --exploit /system/bin/sh
    adb shell /data/local/tmp/root-helper/bin/dirtycow --test
    adb shell /data/local/tmp/root-helper/bin/dirtycow --run-as

IF NO EXPLOIT WORKS:
  Alternative 1: Build a kernel with built-in root access
    (ask for an Altura kernel with CONFIG_ANDROID_PARANOID_NETWORK=n
     and a /proc/altura_root interface)
  Alternative 2: Use testpoint to deep-flash rooted firmware
  Alternative 3: Try Magisk with correct Huawei boot image format
    (Huawei uses RAMDISK partition, not standard boot partition)

NOT TESTED ON A PHONE. Compile-only. Use at your own risk.
