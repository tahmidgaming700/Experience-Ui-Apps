# Altura OS kernel

Altura OS 1.0 runs a Linux kernel that we compile ourselves from the
**unmodified kernel.org release**, currently longterm **6.18.70**, configured
from Debian's own 6.18 amd64 kernel config for Debian 13 "trixie" (the
trixie-backports kernel 6.18.15-1~bpo13+1) plus a few Altura OS changes.

| What | Where |
| --- | --- |
| Pinned version, tarball URL + sha256, PGP signers, Debian config source | `kernel.lock` |
| Debian's 6.18 config we start from (verbatim copy, sha256 pinned in the lock) | `base/config-6.18.15+deb13-amd64` |
| Altura OS options (all enforced) | `config/altura.fragment`, `config/build.fragment` |
| Debian options that may be dropped, each with its reason (everything else is enforced) | `config/base-dropped.allow` |
| Patches | `patches/` (none; 1.1 checked the BGRT code, see `patches/README.md`) |
| Build script | `scripts/altura/kernel/build.sh <outdir>` |
| Config checker used by the build | `scripts/altura/kernel/check-config.py` |
| QEMU boot smoke test | `scripts/altura/kernel/smoke-test.sh <image.deb>` |
| Build machine packages | `scripts/altura/kernel/build-deps.txt` |
| Offline tests | `tests/altura/test_kernel_lock.py` |

## What is different from Debian's kernel

* Newer kernel (6.18 longterm instead of trixie's 6.12), release string
  `6.18.70-altura`, package version `6.18.70-altura1`.
* Binder IPC and binderfs **built in** (`ANDROID_BINDER_IPC=y`,
  `ANDROID_BINDERFS=y`, no static binder devices) so the Waydroid Android-app
  container works without extra modules. Altura OS itself is not Android.
* `simpledrm` built in (`DRM=y`, `DRM_SIMPLEDRM=y`, `SYSFB_SIMPLEFB=y`), so
  Plymouth has a DRM device from the start; `efifb` stays as fallback.
* `ACPI_BGRT=y` and DMI sysfs: the brand splash (`altura/brandboot`) reads the
  PC firmware's own boot logo from `/sys/firmware/acpi/bgrt/` and the maker
  name from `/sys/class/dmi/id/` at boot. No maker logos are stored anywhere.
* squashfs, overlayfs, loop and iso9660 built in for the live ISO.
* No debug info (`DEBUG_INFO_NONE=y`). This makes the build faster and smaller
  but also means no BTF: BPF tools that need kernel BTF and systemd's
  `RestrictFileSystems=` do not work (systemd logs a warning and carries on).
  It also turns off what needs BTF: sched_ext schedulers, BPF qdiscs, BTF
  arguments in trace events.
* Rust off, so the config is the same on every build machine (this drops two
  Rust-only PHY drivers and the QR code on the kernel panic screen).
* x32 ABI off (`X86_X32_ABI`): Debian builds it but switches it off at run time
  with a Debian-only patch; without that patch, not building it is the way to
  keep it off. 64-bit and 32-bit (i386) programs are not affected.
* Debian-only patches are not in our kernel, so their options do not exist:
  lockdown under Secure Boot (irrelevant: our kernel cannot boot with Secure
  Boot on), `perf_event_paranoid` defaulting to 3 (the kernel.org default 2
  applies unless a sysctl sets it), and Intel IOMMU on except for integrated
  GPUs (the kernel.org default, off unless `intel_iommu=on`, applies).
* Everything else (drivers for GPUs, Wi-Fi, storage, USB, sound, input, file
  systems, security modules, Hyper-V guest support, legacy iptables) is
  Debian's choice for 6.18, updated to 6.18.70 by `make olddefconfig`.

`build.sh` fails if any line of the fragments did not end up in the final
`.config` exactly as written (Kconfig can silently drop an option whose
dependencies are not met), and again checks the config inside the built
package. It also fails if any option that Debian's config enables (`=y` or
`=m`) is not enabled in the final config, unless a fragment sets it or
`config/base-dropped.allow` lists it with a reason. (An earlier version started
from Debian's 6.12 config; on 6.18 that silently lost Hyper-V guest drivers,
legacy iptables and several new laptop drivers. The fragment now pins those.)

To check only the configuration (about half a minute, no compile):
`ALTURA_KERNEL_CONFIG_ONLY=1 scripts/altura/kernel/build.sh out/` writes
`out/config-6.18.70-altura` after all checks.

## Secure Boot

Debian's kernels are signed with Debian's Secure Boot key; ours cannot be.
**The Altura OS kernel is not signed for UEFI Secure Boot, so Secure Boot must
be disabled in the PC's firmware settings to boot Altura OS.**

Kernel modules are signed during the build with a throw-away key that the
kernel build generates; the public half is built into the kernel and the
private key is deleted with the build tree (`build.sh` checks it is not in any
package). Module signatures are checked but not enforced
(`MODULE_SIG_FORCE` is off), so out-of-tree modules built later (DKMS) still
load, with a "tainted" flag. Nobody, including us, can sign further modules
for a given build.

## Building

```sh
sudo apt-get install -y --no-install-recommends $(grep -v '^#' scripts/altura/kernel/build-deps.txt)
ALTURA_KERNEL_CACHE=~/.cache/altura-kernel ALTURA_KERNEL_PGP=1 \
  scripts/altura/kernel/build.sh out/
scripts/altura/kernel/smoke-test.sh out/linux-image-6.18.70-altura_6.18.70-altura1_amd64.deb
```

Output: `linux-image-6.18.70-altura_6.18.70-altura1_amd64.deb`,
`linux-headers-6.18.70-altura_6.18.70-altura1_amd64.deb`,
`config-6.18.70-altura`, `kernel-build.json`, `kernel-source.txt`.
The `linux-libc-dev` package that `bindeb-pkg` also makes is deliberately not
copied: the image must keep Debian's.

The build tree needs about 6 GB of free disk (deleted at the end unless
`ALTURA_KERNEL_KEEP_WORK=1`); the packages are about 100 MB. See the header of
`build.sh` for all environment variables. ccache is used automatically when
installed (`CCACHE_DIR` is honoured).

## GPL corresponding source

The source of the binary packages is: the pristine kernel.org tarball named in
`kernel.lock`, the Debian base config, the fragments and the (currently empty)
patch list, all in this repository except the tarball. Every build writes
`kernel-source.txt` listing them with their sha256; the release that ships the
packages attaches the tarball as well.

## Updating to a newer 6.18.y

1. Look up the newest 6.18 longterm on <https://www.kernel.org/releases.json>.
2. Take its sha256 from <https://cdn.kernel.org/pub/linux/kernel/v6.x/sha256sums.asc>
   after checking that file's PGP signature (kernel.org autosigner key).
3. Update `version`, `released`, `url`, `sha256`, `tar_sign_url`, `pkgversion`
   in `kernel.lock`; run `ALTURA_KERNEL_CONFIG_ONLY=1 build.sh` first: a stable
   update can rename an option, which the base-coverage check then reports;
   then build with `ALTURA_KERNEL_PGP=1`; run the smoke test.
4. When Debian publishes a newer 6.18 kernel for trixie, its config can replace
   the base: update the `debian_config_*` keys (check the deb's sha256 against
   the signed Packages index), copy the config into `base/`, and review
   `config/base-dropped.allow` (entries that no longer apply fail the tests).
