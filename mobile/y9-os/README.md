# mobile/y9-os: Altura OS Mobile for Huawei Y9 2019 (JKM), version 1.1

Experimental. **Not tested on any phone.** Built and tested only in QEMU virtual machines on
GitHub Actions. User documentation is in [docs/y9-os/](../../docs/y9-os/README.md); the release
notes are [docs/releases/altura-os-y9-1.1.md](../../docs/releases/altura-os-y9-1.1.md).

## Editions

Version 1.1 ships in **two editions** that share one base (kernel, initramfs, the Android/Halium
container, the Droidian base) and differ only in the mobile shell:

| edition | shell | compositor | keyboard | package delta |
|---|---|---|---|---|
| **Phosh** (default) | GTK4 altura-shell on phosh/phoc (upstream phosh selectable) | phoc | squeekboard | `rootfs/packages-phosh.txt` |
| **Plasma Mobile** | KDE Plasma Mobile (plasmashell mobile) | KWin | Maliit | `rootfs/packages-plasma.txt` |

The edition is chosen at rootfs-build time with `ALTURA_EDITION=phosh|plasma`;
`rootfs/hooks/50-shell.sh` records it in `/etc/altura-y9/edition` and activates the staged overlay.
The build installs `rootfs/packages-base.txt` plus the edition delta, where `base ∪ packages-phosh
== packages.txt`. The session launcher (`/usr/libexec/altura-y9/session`) starts the matching shell;
the installer flashes a per-edition `rootfs.img` and records the edition in `manifest.json`. Both
editions are QEMU/structure-validated only — neither has been booted on a phone. Descriptors are in
`rootfs/editions/{phosh,plasma}.conf`.

This directory holds the phone-specific inputs. Generic shell code stays in `altura/shell/`
(no device names there).

| path | what it is |
|---|---|
| `VERSION` | `1.1`. The release tag must be `altura-os-y9-<VERSION>`. |
| `initramfs/` | our small busybox startup code (`init`, `lib/*.sh`, `shutdown`), the reboot helper source, pinned Debian packages (`pins.txt`) and the exact file list. It is built into the kernel. |
| `rootfs/` | the root file system recipe: Droidian snapshot lock and key, package and exclude lists, build hooks, and the overlay (systemd units, the container guard, the partition-mounter replacement, logs, password, report, `bootctl`, `clear-bcb`). |
| `installer/` | the TWRP installer (`update-binary`, one script for install, to-android, to-altura and remove), its static gate and the text files shipped in the zips. |
| `pc/` | `altura-y9-pc.sh`: the PC route (adb in TWRP plus fastboot) with the read-only `facts` and `logs` commands. |
| `qemu/` | test-only files for the QEMU boot tests (a labelled fake vendor, the in-guest reporter, the 4.9 QEMU kernel pins). Never shipped to a phone as a feature; inert outside QEMU. |

Kernel inputs (the `os` profile) are in `mobile/y9-kernel/`. Build scripts are in
`scripts/y9-os/` and `scripts/y9-kernel/`; tests are in `tests/y9os/` and `tests/y9kernel/`.
The workflow is `.github/workflows/altura-os-y9.yml`.

There is no disable-encryption (DFE) zip in 1.1: no recovery zip can turn off Android's data
encryption on our read-only GSI system images. The research, a prepared but unused build-time
overlay and its checks are in `mobile/y9-dfe/`, `scripts/y9-dfe/`, `docs/y9-dfe/` and
`tests/y9dfe/`; the workflow only runs those checks and releases nothing from them.
