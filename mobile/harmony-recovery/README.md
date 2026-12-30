# Harmony Recovery

Custom Android recovery with touch-driven Material 3 Expressive UI.

## Features

- Touch-driven framebuffer UI (dark theme, blue accent)
- Install ZIP from storage or ADB sideload
- Wipe data, cache, dalvik-cache with confirmation
- Partition backup (gzip compressed, SHA-256 verified)
- Partition restore with integrity check
- File browser for ZIP selection
- Real-time progress and system log
- Status bar with battery and time
- Multi-touch filtering (first finger only)
- Static aarch64 binary — no external dependencies

## Build

Requires `aarch64-linux-gnu-gcc`:

    make

Output: `build/harmony-recovery` (static ELF, aarch64).

Install into a recovery ramdisk:

    make install DESTDIR=/path/to/ramdisk

## Menu

| Item         | Action                                      |
|------------- |---------------------------------------------|
| Install ZIP  | Browse /sdcard or /external_sd for .zip     |
| Wipe         | Data (factory reset), cache, dalvik-cache   |
| Backup       | dd + gzip boot/recovery/system to /sdcard   |
| Restore      | Decompress and dd back, SHA-256 verified    |
| ADB Sideload | Start adbd, receive zip over USB            |
| Mount        | View and toggle partition mounts            |
| Reboot       | System, recovery, bootloader, power off     |

## Status

BOOT_TEST_RESULT: Not tested on any device. Cross-compiled only.
