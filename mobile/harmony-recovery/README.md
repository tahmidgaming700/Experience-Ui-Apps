# Harmony Recovery

> ## The shipped Harmony Recovery is now **TWRP-based**
>
> Harmony Recovery and Harmony Internet Recovery are a **TWRP-based recovery — an
> OrangeFox-style fork**: full TWRP 3.7.0_11 underneath (same engine), re-skinned and
> re-branded "Harmony Recovery", with **OpenRecoveryScript** and the Harmony **signed-package
> lockdown** on top. The real build is the TWRP-from-source stack in **`twrp/`** (device tree
> `twrp/device/huawei/jkm`, built by `.github/workflows/twrp-jkm-lx2.yml` and
> `jkm-lx2-internet-recovery.yml`); the lockdown lives in
> `twrp/device/huawei/jkm/harmony/` + `patches/0003-harmony-signed-lockdown.patch`. The
> flashable images are published under the Harmony release tags by
> `.github/workflows/harmony-recovery-image.yml`.
>
> - **OpenRecoveryScript is on** (native TWRP): `/cache/recovery/openrecoveryscript` +
>   `/cache/recovery/command`; no device flag disables it.
> - **Signed erecovery_ramdisk flash** and the accidental-wipe guard are kept.
> - **`boot_tested=false`** everywhere — the TWRP integration of the lockdown is
>   compile/structure-only and has never been booted (see
>   `twrp/device/huawei/jkm/harmony/README.md`).
>
> The directory below documents the **legacy from-scratch C recovery engine** that predates
> the TWRP re-base. It is retained as a reference implementation (and the source of the
> host-tested RSA-2048 verifier that the TWRP lockdown reuses, byte-for-byte), but it is no
> longer the shipped recovery.

## Legacy engine — the from-scratch C recovery (reference only)

A custom Android recovery, written from scratch. It is **not** TWRP and is not
derived from TWRP or any other existing recovery project.

> **Status: compile-only.** This recovery has never been booted or flashed on a
> device. `boot_tested` is false everywhere. The build produces a static
> aarch64 binary that has been compiled and unit-checked, nothing more. Do not
> treat it as device-verified.

## Architecture

| Module | File | Responsibility |
|--------|------|----------------|
| Entry | `src/recovery_main.c` | Main loop, menu dispatch, device detection |
| Framebuffer | `src/framebuffer.c` | Double-buffered `fb0`, primitives, rounded rects |
| Font | `src/font8x16.c` | Embedded 8x16 bitmap font (printable ASCII) |
| Input | `src/input.c` | Multi-touch + key reader over `/dev/input/event*` |
| Theme | `src/theme.c` | Material 3 Expressive color roles + elevation |
| UI | `src/ui.c` | M3 touch menu: header, cards, pill selection, progress |
| Volumes | `src/volumes.c` | fstab parse, by-name resolve, mount/format |
| Package | `src/package.c` | Signature-locked ZIP installer via `update-binary` |
| Verify | `src/verify.c` | Self-contained RSA-2048 PKCS#1 v1.5 + SHA-256 |
| Flash | `src/flash.c` | Signed partition flasher (incl. `erecovery_ramdisk`) |
| Devices | `src/devices.c` | Device profiles + installable ROM targets |
| Sideload | `src/sideload.c` | USB gadget + adbd sideload |
| Snapshot | `src/snapshot.c` | `dd`+`gzip` backup/restore, SHA-256 verify |
| SHA-256 | `src/sha256.c` | Self-contained hash (no OpenSSL dependency) |

## Material 3 Expressive UI

The UI is a framebuffer translation of Material 3 Expressive: a tonal
color-role palette (`src/theme.h`) in a dark scheme with a vivid expressive
primary, a large title header with a status chip, rounded M3 cards with
simulated elevation, and a **fully-rounded (pill) filled primary-container**
highlight for the selected item. Touch and the volume keys both drive it.

## Package signing — OEM-style lockdown

Harmony Recovery installs and flashes **only images signed by the Harmony key**,
the way shipping manufacturers lock installs to their own packages. `src/verify.c`
embeds Harmony's RSA-2048 **public** key and implements a self-contained RSA
PKCS#1 v1.5 + SHA-256 verifier (no OpenSSL, builds static). An unsigned or
foreign ZIP is refused before the installer ever runs.

Sign a package or image with the dev key:

```sh
tools/sign-package.sh earthos-mobile.zip        # -> earthos-mobile-signed.zip
```

The signer appends `sig(256) || "HARMSIG1" || payload_len(8, LE)` after the
payload; a signed ZIP is still a valid ZIP. See `keys/README.md` (the committed
signing key is a **dev/test key only**) and `src/verify.h` for the format.

## Flashing erecovery_ramdisk

On Huawei Kirin devices (e.g. the Y9 2019 / JKM-LX2) **fastboot refuses to
write `erecovery_ramdisk`**. Harmony Recovery can, through an explicit
*Flash signed image to partition* action. That path requires a valid Harmony
signature and only accepts the flash allow-list (`boot`, `recovery`,
`recovery_ramdisk`, `erecovery_ramdisk`, `dtbo`, `vendor_boot`). Casual *format*
in `src/volumes.c` still refuses these partitions — this is a deliberate,
operator-driven, signed flash, not an accidental wipe.

## Devices and ROM targets

| Device | Codename | fstab |
|--------|----------|-------|
| Huawei Y9 2019 | `jkm-lx2` | `fstab.jkm-lx2` |
| Huawei Wine | `wine` | `fstab.wine` |

Each device fstab carries the by-name map including `erecovery_ramdisk`. The
recovery auto-detects the device from `androidboot.device` and falls back to
the Y9 2019 profile. Installable signed ROM targets: **EarthOS Mobile** and
**Altura OS Mobile**.

## Menu

Reboot, Install package (signed ZIP), Flash signed image to partition, Wipe
data / factory reset, Wipe cache, Backup partitions, Restore partitions, Apply
update from ADB, Power off.

## Userspace (bundled tools)

The recovery C code runs the real work by calling external programs — `dd | gzip`
for backup/restore, `unzip` plus the shell that runs `META-INF/.../update-binary`
for ZIP install, and `mkfs.ext4` / `mkfs.f2fs` / `mkfs.vfat` for format. A ramdisk
with only the recovery binary would hit *"command not found"* for all of those, so
the image bundles a real aarch64 userspace, built by `tools/build-userspace.sh` in
an Alpine arm64 container and wired in by `tools/pack-ramdisk.sh`:

| Bundled | From | Gives |
|---------|------|-------|
| `/sbin/busybox` (fully static) | Alpine `busybox-static` | `sh`, `dd`, `gzip`/`gunzip`/`zcat`, `unzip`, `mount`/`umount`, `mkfs.vfat`, `blkid`, coreutils, `reboot`/`poweroff` |
| `/bin/sh`, `/sbin/sh` → busybox | — | C `system()` execs `/bin/sh`; without this nothing runs |
| `/sbin/mke2fs`, `/sbin/mkfs.ext4` | Alpine `e2fsprogs` | format ext4 (`/system`, `/cache`) |
| `/sbin/mkfs.f2fs` | Alpine `f2fs-tools` | format f2fs (`/data`) |
| `/lib/ld-musl-aarch64.so.1` + closure | — | loader/libs for the two musl `mkfs` tools |

Provenance (package versions + every file's sha256) is written to
`/etc/userspace-tools.json`. busybox is fully static; the two `mkfs` tools are
musl-dynamic and ship with their lib closure.

**Not yet bundled: `adbd`.** There is no clean static aarch64 `adbd` to pin, so
**ADB sideload is wired in the code but will not run until an `adbd` binary is
added** — this is stated here rather than faked.

With the userspace in place, backup, restore, signed-image flash, ZIP install,
mount and ext4/f2fs/vfat format have the programs they call. **This still has not
been booted on a device** (`boot_tested=false`): bundling the tools makes the
features *able* to run; it does not prove the ramdisk boots or that each operation
succeeds on the real hardware.

## Safety

`src/volumes.c` keeps a never-touch list (`xloader`, `fastboot`, `oeminfo`,
`vbmeta*`, `erecovery_*`, `modemnvm*`, and other critical images). Format and
restore refuse to write any partition whose label matches, so a wrong tap can't
brick the device. The signed-flash path is the single, deliberate exception for
the images one legitimately reflashes.

## Harmony Internet Recovery

**Harmony Internet Recovery** is the network-enabled sibling of Harmony
Recovery. It is **not** TWRP and shares none of the legacy TWRP internet-recovery
pipeline — it reuses this same C engine (UI, device profiles, the RSA verifier,
the signed installer and flasher) and adds an *install an OS over the network*
flow.

| Module | File | Responsibility |
|--------|------|----------------|
| Entry | `src/inetrec_main.c` | OS picker → fetch → verify → install/flash |
| Network | `src/net.c` | Orchestrates `ip`/`udhcpc`/`wpa_supplicant`/`curl` |
| Catalog | `src/online.c` | Per-device Harmony-signed OS sources |

It detects the device (`jkm-lx2` = Huawei Y9 2019, `wine` = Huawei Wine), brings
up a link (USB tether first, then Wi-Fi), downloads the Harmony-signed EarthOS
Mobile or Altura OS Mobile image for that device from the source listed in
`online-manifest.conf`, **verifies the Harmony signature (`src/verify.c`) before
it writes anything**, and only then installs the signed ZIP (`package.c`) or
flashes the signed image (`flash.c`). An unsigned or foreign-signed download is
refused — the same OEM-style lockdown as the on-disk recovery.

`src/net.c` implements no TCP/DHCP/TLS itself; it fork/execs the small static
tools on the ramdisk and checks their exit status, so the crypto surface stays
in `curl`/`wpa_supplicant`. Set `HARMONY_NET_OFFLINE=1` (or run without the
tools) for the headless CI fallback.

### Packing to `erecovery_ramdisk`

Harmony Internet Recovery is small enough to live on the **`erecovery_ramdisk`**
partition. On Huawei Kirin devices **fastboot refuses to flash
`erecovery_ramdisk`**, so you write it with Harmony Recovery's signed-flash path
instead — a deliberate, operator-driven flash of a Harmony-signed image. The
packed ramdisk image must be **≤ 33554432 bytes (32 MiB)** to fit the partition.

> **Status: compile-only.** Like Harmony Recovery, this has never been booted or
> flashed on a device. `boot_tested` is false.

## Build

```sh
make                 # cross-compiles both with aarch64-linux-gnu-gcc
# -> build/harmony-recovery  (static aarch64 ELF)
# -> build/harmony-inetrec   (static aarch64 ELF, Harmony Internet Recovery)

make harmony-recovery   # just the on-disk recovery
make harmony-inetrec    # just the internet recovery
```

Override the toolchain prefix with `make CROSS=aarch64-linux-android-` if you
build against an Android sysroot instead of the GNU cross toolchain.
