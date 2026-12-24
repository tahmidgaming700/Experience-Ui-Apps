# Altura Kernel for Huawei Y9 2019 - 1.0 (pre-release)

> BOOT_TEST_RESULT: Not tested on any phone. It was only compiled by GitHub Actions; nobody has booted it.

## What it is

- Our own build of the Linux kernel. Its version is **4.9.148-altura**.
- Built from community Kirin 710 EMUI 9.1 source:
  [Iceows/android_kernel_huawei_kirin710-9](https://github.com/Iceows/android_kernel_huawei_kirin710-9),
  commit `259fed3e43b6edada452e43cf008da7c86160277`.
- Only for the **Huawei Y9 2019 (model JKM, for example JKM-LX2)** with
  **EMUI 9.1 firmware and a GSI** (for example our Experience UI GSI).
- Android (your GSI) keeps running on top of it. This is **not** Altura OS for
  phones. That is not ready.
- SELinux stays **enforcing**. No root, no KernelSU, no spoofing.
- The only change to the source's own settings is the version name
  (`-altura`).

## Files

| File | What it is |
|---|---|
| `AlturaKernel-Y9-1.0-JKM.img` | The kernel. Flash it to the `kernel` partition. |
| `SHA256SUMS` | Checksums of all files. |
| `FLASHING.txt` | The steps below, as plain text. |
| `kernel-build.json` | Build facts: kernel version, source commit, toolchain, checksums. |
| `config-4.9.148-altura` | The full kernel configuration used. |
| `android_kernel_huawei_kirin710-9-259fed3e....tar.gz` | The exact kernel source used (GPL source). |
| `altura-y9-kernel-1.0-changes.tar.gz` | Our config change, patches list, pins and build scripts. |

## Before you flash

1. Charge the phone to more than 50%.
2. The bootloader must be unlocked.
3. **Back up your current kernel first.** You need root (su).
   - Find the partition (on the phone, in `adb shell`):

         ls -l /dev/block/bootdevice/by-name/kernel
         ls -l /dev/block/by-name/kernel

     Use the path that exists.
   - Copy it to the memory card:

         su -c 'dd if=/dev/block/bootdevice/by-name/kernel of=/sdcard/kernel-backup.img'

     or, if only the second path exists:

         su -c 'dd if=/dev/block/by-name/kernel of=/sdcard/kernel-backup.img'

   - Copy it to your computer: `adb pull /sdcard/kernel-backup.img`.
     It is about 24 MB. Do not go on without it.
4. Check the download on the computer (all release files in one folder):
   `sha256sum -c SHA256SUMS`. Every line must say OK.

## Flash

1. Reboot to fastboot: `adb reboot bootloader`, or turn the phone off, hold
   **Volume Down** and plug in USB.
2. `fastboot flash kernel AlturaKernel-Y9-1.0-JKM.img`
3. `fastboot reboot`

The first start can take a few minutes. Flashing a kernel does not wipe your
data.

## Check that it is running

Settings > About phone > Kernel version (on some GSIs: About phone > Android
version > Kernel version) shows `4.9.148-altura`. Or: `adb shell uname -r`.
It must end with `-altura`.

## If it does not start

If the phone stays on the logo for more than 5 minutes, or keeps restarting:

1. Hold **Power + Volume Down** until it turns off. Keep holding Volume Down
   and plug in USB to get to fastboot.
2. `fastboot flash kernel kernel-backup.img`
3. `fastboot reboot`

Your data is not wiped by flashing a kernel.

## Never do this

- **Never** flash `dts`, `xloader`, `fastboot`, `oeminfo`, `nvme` or any
  `modemnvm*` partition. They can brick the phone or lose your IMEI.
- **Never** use `fastboot erase`.
- Only flash this file to the `kernel` partition.

## Why this source

- It is Huawei's EMUI 9.1 Kirin 710 kernel source (Linux 4.9.148) with the
  loop device and mount fixes that Android 13 and 14 GSIs need.
- It has Huawei's own JKM code: ten JKM camera drivers (for example
  `imx371JKM.c`, `hi1333JKM.c`), all compiled into this kernel, and the JKM
  display panel settings.
- A community guide for the JKM-AL00b (the Chinese JKM) flashes this
  source's own prebuilt kernel with `fastboot flash kernel` and reports that
  Android 14 starts
  ([guide](https://github.com/erha-erha/huawei-enjoy9plus-a14-flash-guide)).

## Known risks

- Nobody has booted this build.
- The community guide used this source's **permissive** prebuilt. The
  **enforcing** variant (this one) has not been reported with a GSI on a JKM.
  If your GSI does not start with SELinux enforcing, put your backup back.
- The version name changes to `4.9.148-altura`. Kernel modules built for
  another version will not load. The drivers are built into the kernel; the
  only module the build makes is a placeholder, not shipped, the same as the
  source's own prebuilt (which says `4.9.148+`).

## Source code (GPL)

- Kernel source: https://github.com/Iceows/android_kernel_huawei_kirin710-9
  at commit `259fed3e43b6edada452e43cf008da7c86160277`. The exact tarball is
  attached to this release (sha256
  `8d5e84ec775fa1ed3c5c7b9d11974823fb66c7b80becc61449ea067ec06ca725`).
- Our changes, pins and build scripts are in this repository:
  `mobile/y9-kernel/`, `scripts/y9-kernel/`,
  `.github/workflows/altura-y9-kernel.yml`, and attached as
  `altura-y9-kernel-1.0-changes.tar.gz`.

## Build evidence

- Toolchain: AOSP `aarch64-linux-android-4.9` (GCC 4.9.x 20150123), commit
  `a9b70fc1b59747d1334677e539b2ef4c752a59a1` (tag `android-10.0.0_r43`). The
  source's own prebuilt kernel reports the same compiler.
- Config: the source's `merge_kirin710_defconfig` plus
  `mobile/y9-kernel/config/altura.fragment`. Compared with the source's plain
  defconfig, exactly one line differs: `CONFIG_LOCALVERSION="-altura"`.
- Patches: none.
- Packing: the source's own `tools/mkbootimg` with the arguments of its
  `Build_kernel.sh` (enforcing variant). Proof that the arguments are right:
  repacking the source's own `Image.gz` with them gives its prebuilt
  `Kirin710_EMUI9.1-2025.11.16-04_35.img` byte for byte. Every build checks
  this, and AOSP `unpack_bootimg` reads our image back as a second check.
- Image header: checked field by field against the source's own prebuilt
  `Kirin710_EMUI9.1-2025.11.16-04_35.img` (sha256
  `06b102be7b3a0fa9458e566d0239e1368f53acdaaa94747ea3338503374b9238`).
  Only the kernel itself (and so `kernel_size` and `id`) may differ.
- The stock JKM-LX2 kernel (the `KERNEL` item of the official 9.1.0.373
  package) has the same header version, page size, load addresses and command
  line. Its OS patch level field says 2020-10; ours, like the source's
  prebuilt, says 2019-05. Its own version is `4.9.148`. The workflow checks this
  with `scripts/gsi/check-kernel-image.py --stock-from-firmware`.

### Header comparison

Our image is from the local test build (2026-12-24, 4 cores, about 4 minutes with a
warm compiler cache). The CI build has a different build time inside the
kernel, so its `kernel_size`, `id` and checksums differ slightly; use the
release's `SHA256SUMS`.

| Field | Altura (local build) | Community prebuilt (enforcing) | Stock JKM-LX2 9.1.0.373 | Same as prebuilt? |
|---|---|---|---|---|
| magic | `ANDROID!` | `ANDROID!` | `ANDROID!` (after Huawei's 4096-byte header) | yes |
| header_version | 1 | 1 | 1 | yes |
| page_size | 2048 | 2048 | 2048 | yes |
| kernel_addr (base 0x0 + kernel_offset) | `0x00080000` | `0x00080000` | `0x00080000` | yes |
| ramdisk_size | 0 | 0 | 0 | yes |
| ramdisk_addr | `0x07c00000` | `0x07c00000` | `0x07c00000` | yes |
| second_size | 0 | 0 | 0 | yes |
| second_addr | `0x00f00000` | `0x00f00000` | `0x00f00000` | yes |
| tags_addr | `0x07a00000` | `0x07a00000` | `0x07a00000` | yes |
| os_version | 9.0.0 | 9.0.0 | 9.0.0 | yes |
| os_patch_level | 2019-05 | 2019-05 | 2020-10 | yes |
| board (product name) | empty | empty | empty | yes |
| cmdline | see below | see below | see below | yes |
| extra_cmdline | empty | empty | empty | yes |
| recovery_dtbo_size / offset | 0 / 0 | 0 / 0 | 0 / 0 | yes |
| header_size | 1648 | 1648 | 1648 | yes |
| kernel_size | 13,091,426 | 13,091,264 | 13,348,763 | differs (kernel) |
| id | `daf235dfd4a71ecd...` | `dd85d37828772c78...` | - | differs (kernel) |
| file size | 13,094,912 | 13,094,912 | 25,165,824 (whole partition) | - |
| kernel version | `4.9.148-altura` | `4.9.148+` | `4.9.148` | differs (name) |
| compiler | GCC 4.9.x 20150123 | GCC 4.9.x 20150123 | - | yes |

Command line (all three):
`loglevel=4 initcall_debug=n page_tracker=on unmovable_isolate1=2:192M,3:224M,4:256M printktimer=0xfff0a000,0x534,0x538 androidboot.selinux=enforcing buildvariant=user`

Local build facts: `Image.gz` 13,091,426 bytes; image sha256
`3402f13aedfc3118463d0b7a5e5a13c33a69c520be4ccfec3921995961c2d287` (local
only, not the released file). `scripts/gsi/check-kernel-image.py` against the
stock JKM-LX2 kernel: 34 of 34 checks passed (header, load addresses, command
line, gzip arm64 kernel, Linux 4.9.148, embedded config with EROFS, F2FS with
encryption, ext4, loop, binder, BPF).
