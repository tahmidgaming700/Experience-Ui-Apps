# Altura Kernel for Huawei Y9 2019 — permissive 1.0 (pre-release)

> BOOT_TEST_RESULT: Not tested on any phone. It was only compiled by GitHub Actions; nobody has booted it, and no GSI is known to boot with it.

## What it is

- The same kernel as the Altura Kernel 1.0 (**4.9.148**), built from the same
  community Kirin 710 EMUI 9.1 source
  ([Iceows/android_kernel_huawei_kirin710-9](https://github.com/Iceows/android_kernel_huawei_kirin710-9),
  commit `259fed3e43b6edada452e43cf008da7c86160277`), **with SELinux forced
  permissive**. Its version is **4.9.148-altura-perm**, so `uname -r` tells it
  apart from the enforcing 1.0 kernel (`4.9.148-altura`).
- Only for the **Huawei Y9 2019 (model JKM, for example JKM-LX2)** with
  **EMUI 9.1 firmware and a GSI**.
- Android (your GSI) keeps running on top of it.

## Why it exists

A "user" GSI turns SELinux enforcing on early in boot. On this old 4.9 kernel an
Android 13/14 GSI's policy can trigger SELinux denials that stop it from booting
(the phone reboots a few times and the bootloader drops into recovery). A
permissive kernel is a common way to get such a GSI to boot.

## What "permissive" means here

- SELinux stays fully compiled in and **loaded**; it is only **non-enforcing**.
  Denials are written to the log, not blocked. Android still works.
- The kernel starts permissive, ignores an `enforcing=1` kernel command line,
  and turns any userspace `setenforce 1` into a no-op
  (`patches/0003-selinux-force-permissive.patch`). Nothing can switch it back to
  enforcing without flashing a different kernel.
- **This lowers your phone's security.** With SELinux permissive, an app or
  process that gets root is no longer contained by SELinux. Use it only to get a
  GSI to boot, on a phone you accept this risk on.

## Honest limits

- **Not booted on any phone.** Only compiled by GitHub Actions. Whether it lets
  your GSI boot is unverified.
- **Permissive may not be enough for Android 14.** Android 14 GSIs often fail to
  boot on a 4.9 kernel for reasons other than SELinux (missing kernel features).
  An Android 13 GSI is the more likely one to boot.
- No root, no KernelSU, no spoofing. SELinux is only set permissive, nothing
  else is changed from the 1.0 kernel.

## Files

| File | What it is |
|---|---|
| `AlturaKernel-Y9-permissive-1.0-JKM.img` | The kernel. Flash it to the `kernel` partition. |
| `SHA256SUMS` | Checksums of all files. |
| `kernel-build.json` | Build facts: kernel version, source commit, toolchain, checksums. |
| `config-4.9.148-altura-perm` | The full kernel configuration used. |
| `android_kernel_huawei_kirin710-9-259fed3e....tar.gz` | The exact kernel source used (GPL source). |
| `altura-y9-kernel-permissive-1.0-changes.tar.gz` | Our config change, patches list, pins and build scripts. |

## Flash (no power button needed)

Your phone's bootloader `fastboot` can write the `kernel` partition. Back up your
current kernel first.

1. Boot to fastboot: `adb reboot bootloader` (or power off and hold Volume Down
   while plugging in the USB cable).
2. Check the hash on your PC matches `SHA256SUMS`, then:

       fastboot flash kernel AlturaKernel-Y9-permissive-1.0-JKM.img
       fastboot reboot

3. Check it is running: `adb shell uname -r` must print `4.9.148-altura-perm`,
   and `adb shell getenforce` should say `Permissive`.

If the GSI still does not boot, put a working kernel back
(`fastboot flash kernel <your backup>.img`). Flashing a kernel does not wipe
your data.
