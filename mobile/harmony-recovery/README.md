# Harmony Recovery

A custom Android recovery, written from scratch. It is **not** TWRP and is not
derived from TWRP or any other existing recovery project.

> **Status: compile-only.** This recovery has never been booted or flashed on a
> device. `boot_tested` is false everywhere. The build produces a static
> aarch64 binary that has been compiled and unit-checked, nothing more. Do not
> treat it as device-verified.

## Architecture

| Module | File | Responsibility |
|--------|------|----------------|
| Entry | `src/recovery_main.c` | Main loop, menu dispatch |
| Framebuffer | `src/framebuffer.c` | Double-buffered `fb0`, primitives, gradients |
| Font | `src/font8x16.c` | Embedded 8x16 bitmap font (printable ASCII) |
| Input | `src/input.c` | Multi-touch + key reader over `/dev/input/event*` |
| UI | `src/ui.c` | Touch menu, cards, progress bar, log |
| Volumes | `src/volumes.c` | fstab parse, by-name resolve, mount/format |
| Package | `src/package.c` | ZIP installer via `update-binary` + recovery API pipe |
| Sideload | `src/sideload.c` | USB gadget + adbd sideload |
| Snapshot | `src/snapshot.c` | `dd`+`gzip` backup/restore, SHA-256 verify |
| SHA-256 | `src/sha256.c` | Self-contained hash (no OpenSSL dependency) |

## Menu

Reboot, Install package (ZIP), Wipe data / factory reset, Wipe cache, Backup
partitions, Restore partitions, Apply update from ADB, Power off.

## Safety

`src/volumes.c` keeps a never-touch list (`xloader`, `fastboot`, `oeminfo`,
`vbmeta*`, `erecovery_*`, `modemnvm*`, and other critical images). Format and
restore refuse to write any partition whose label matches, so a wrong tap can't
brick the device.

## Build

```sh
make                 # cross-compiles with aarch64-linux-gnu-gcc
# -> build/harmony-recovery  (static aarch64 ELF)
```

Override the toolchain prefix with `make CROSS=aarch64-linux-android-` if you
build against an Android sysroot instead of the GNU cross toolchain.
