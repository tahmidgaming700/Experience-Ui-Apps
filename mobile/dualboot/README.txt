EarthOS S Dual-Boot Installer
=============================
Version 1.0
Manufacturer: Harmony

Install EarthOS S alongside your existing Android ROM so you can
choose which OS to boot using the hardware volume keys.

Supported devices
-----------------
  - ARM64 (aarch64) with unlocked bootloader
  - Android 12 or 13 base
  - A-only or dynamic (super) partition layout
  - At least 12 GB free on userdata

What it does
------------
  1. Shrinks the userdata partition (up to 40%, max 8 GB).
  2. Creates two new partitions: earthos_system, earthos_data.
  3. Installs EarthOS S system image.
  4. Patches the boot ramdisk to show a dual-boot menu at startup.
  5. Sets up shared media storage between both OSes.

How to install
--------------
  1. Back up all your data.
  2. Boot into a custom recovery (Harmony Recovery recommended).
  3. Flash this zip: mobile/dualboot/
     (zip the directory, or use "adb sideload").
  4. Reboot.

Choosing your OS at boot
-------------------------
  After the bootloader splash, the dual-boot menu appears for 5
  seconds:
    - Volume UP   = Android (default)
    - Volume DOWN = EarthOS S
    - Wait / Power = boot the default OS

  The default can be changed in /data/earthos/dualboot.conf:
    DEFAULT_OS=earthos   (or "android")
    TIMEOUT_SECS=10      (seconds to wait)

How to remove
-------------
  1. Boot into recovery.
  2. Run: partition-tool.sh remove
     This deletes the EarthOS partitions and expands userdata back
     to its original size.
  3. Reflash the original boot image (or flash a stock ROM).

Notes
-----
  - BOOT_TEST_RESULT: Not tested on any phone.  QEMU / compile only.
  - The installer backs up your boot image before patching.
  - If the boot patch fails, the installer rolls back automatically.
  - EarthOS S includes root (su) by default.
  - Shared storage: both OSes can read /data/media/0.
