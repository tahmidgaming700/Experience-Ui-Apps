# QEMU test overlay of Altura OS Mobile (Y9) 1.0

Everything in this directory exists only for the automated QEMU tests of
`.github/workflows/altura-os-y9.yml`. None of it is a release asset, and nothing here was run on a
phone.

| file | what it is |
|---|---|
| `boottest` | In-guest reporter. The rootfs build installs it at `/usr/libexec/altura-y9/boottest`; `altura-boottest.service` starts it only with the kernel argument `altura.boottest=1` (and the script itself exits at once without it), so it is inert on the phone. It writes `ALTURA-BT <key> <value>` lines to the QEMU serial port `/dev/ttyAMA0` and, at the end of a boot test, powers the virtual machine off through systemd and the initramfs exitrd. It changes nothing else. |
| `fake-vendor/build.prop` | A FAKE vendor tree. `scripts/y9-os/make-test-disk.py` packs it into an EROFS image on the synthetic disk's `vendor_a` partition, so the initramfs finds a vendor partition by name and magic. It is not from any phone. |
| `qemu49.fragment` | Config fragment for the 4.9 QEMU test kernel (AOSP common `deprecated/android-4.9-q`, arm64 `defconfig` + this file): virtio devices built in, cgroup v1 with the devices controller, namespaces, the phone kernel's built-in command line with `CONFIG_CMDLINE_EXTEND`, and `CONFIG_EMBEDDED_INITRAMFS_OVERRIDES_SKIP`. |
| `kernel49.lock` | Pinned inputs of that kernel: branch, commit, git tree and content hash, the phone kernel's init patch, the QEMU-only patches. |
| `patches/0001-qemu49-allow-aosp-gcc-4.9.patch` | QEMU-only: lifts the "GCC 5.1 or newer" gate that 4.9.337 has on arm64, so the test kernel is built with the same AOSP GCC 4.9 as the phone kernel. Never applied to the phone kernel. |

The tests that use these files:

- `scripts/y9-os/build-qemu-kernel.sh` builds `Image-4.9-qemu` (the initramfs embedded) and
  `Image-4.9-qemu-noinit` (a copy of that cpio without `/init`). Both are test-only.
- `scripts/y9-os/boottest.py qemu49` runs P1 (the built-in `/init` runs although
  `skip_initramfs` is on the command line), P2 (without `/init` the kernel mounts `root=` itself) and
  P4 (`scripts/y9-os/cgroup-devices-test.sh`: the container's device deny lines refuse block-device
  writes and whole-disk opens on cgroup v1) and writes `kernel49-test.json`.
- `scripts/y9-os/boottest.py run` boots the real initramfs and rootfs on a Debian 6.12 test kernel
  (altura session, then phosh) and on the 4.9 test kernel (P3), checks on the host that no
  protected partition and no file outside `/altura` changed, and writes `qemu-results.json`.
