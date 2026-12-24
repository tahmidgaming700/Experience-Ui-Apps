# Altura Kernel for Huawei Y9 2019 (JKM)

> BOOT_TEST_RESULT: Not tested on any phone. It was only compiled by GitHub Actions; nobody has booted it.

## What it is

- Our own build of the Linux kernel. Its version is `4.9.148-altura`.
- It is built from community Kirin 710 EMUI 9.1 source
  ([Iceows/android_kernel_huawei_kirin710-9](https://github.com/Iceows/android_kernel_huawei_kirin710-9),
  commit `259fed3e43b6edada452e43cf008da7c86160277`).
- It is for the Huawei Y9 2019 (model JKM, for example JKM-LX2) with EMUI 9.1
  firmware and a GSI (for example our Experience UI GSI).
- Android (the GSI) keeps running on top of it. This is **not** Altura OS for
  phones. That is not ready.
- SELinux stays **enforcing**. There is no root, no KernelSU and no spoofing
  in this kernel.

How to flash, back up and undo: [FLASHING.txt](FLASHING.txt). The same text is
attached to the release.

## Why this source

- Iceows' tree is Huawei's EMUI 9.1 Kirin 710 kernel source (Linux 4.9.148)
  with fixes that Android 13 and 14 GSIs need (loop device and mount
  backports, commits from 2025-10 and 2025-11).
- It contains Huawei's own JKM code: ten JKM camera sensor drivers
  (`drivers/media/huawei/camera/platform/kirin710/sensor/*JKM*.c`, for
  example `imx371JKM.c`, `hi1333JKM.c`), all compiled into our build, and the
  JKM display panel settings (`drivers/devkit/lcdkit/lcdkit1.0/include/jkm_*.h`).
  So the JKM was one of the phones this source was written for.
- A community guide for the JKM-AL00b (Huawei Enjoy 9 Plus, the Chinese JKM)
  flashes this tree's own prebuilt kernel with `fastboot flash kernel` and
  reports that Android 14 starts
  ([erha-erha/huawei-enjoy9plus-a14-flash-guide](https://github.com/erha-erha/huawei-enjoy9plus-a14-flash-guide)).
  That guide used the permissive image. We build the enforcing one.
- Earlier work in this repository compared the stock JKM-LX2 and JKM-AL00b
  kernels: same boot header, load addresses and command line
  ([PixelOS 14 notes](../releases/jkm-lx2-personal-pixelos14.md#the-kernel-iceows-kirin-710-emui-91-kernel)).

## What we changed

Only the kernel version name. Everything else is the tree's own
`merge_kirin710_defconfig`.

- `mobile/y9-kernel/config/altura.fragment`: `CONFIG_LOCALVERSION="-altura"`.
  It also repeats the SELinux and binder settings with their current values,
  so the build fails if they ever change.
- `mobile/y9-kernel/patches/`: no patches are needed for 1.0.
- The image header (load addresses, page size, command line, OS version and
  patch level) is copied from the tree's own `Build_kernel.sh` (enforcing
  variant). See `mobile/y9-kernel/bootimg.json`.

## How it is built

- `scripts/y9-kernel/build.sh` downloads the source and the toolchain,
  checks them against `mobile/y9-kernel/kernel.lock`, builds `Image.gz`, packs
  `AlturaKernel-Y9-1.0-JKM.img` with the tree's own `tools/mkbootimg` (the
  tool its `Build_kernel.sh` uses), and writes `kernel-build.json`. Before
  packing, it repacks the tree's own `Image.gz` with the same arguments and
  checks that the result is byte for byte the tree's prebuilt image.
- Toolchain: AOSP prebuilt GCC 4.9 for aarch64 (`aarch64-linux-android-4.9`,
  commit `a9b70fc1b59747d1334677e539b2ef4c752a59a1`, tag `android-10.0.0_r43`).
  The tree's own prebuilt kernel was built with the same compiler
  ("4.9.x 20150123 (prerelease)").
- `scripts/y9-kernel/check.py` checks the result: header values, the
  `-altura` version, SELinux and binder built in, nothing that forces
  permissive. It also compares our header with the tree's prebuilt enforcing
  image field by field.
- GitHub Actions: `.github/workflows/altura-y9-kernel.yml`. A push to that file
  builds and checks. A manual run with `publish: true` makes a pre-release.

Local build (Ubuntu 24.04):

    sudo apt-get install -y bc bison flex libssl-dev ccache python-is-python3
    bash scripts/y9-kernel/build.sh      # output in out/y9-kernel/

## Known risks

- Nobody has booted this build. The enforcing variant of this tree has not
  been reported on a JKM with a GSI. If it does not start, put your backup
  back (see FLASHING.txt).
- The kernel version name changes from `4.9.148` to `4.9.148-altura`. Kernel
  modules built for another version will not load. The tree builds its
  drivers into the kernel. The only module the build makes is a placeholder
  (`hisi_dummy_ko`), and it is not shipped, the same as the tree's own
  prebuilt. The stock JKM-LX2 kernel says `4.9.148` and the tree's prebuilt
  says `4.9.148+`; the JKM-AL00b guide used the `+` one, so a changed version
  name is already in use. If Wi-Fi or anything else does not work, put your
  backup back.
- Your `kernel-backup.img` is a copy of the whole partition. Flashing it back
  with fastboot is the same method the community uses, but we have not tried
  it on this phone.
