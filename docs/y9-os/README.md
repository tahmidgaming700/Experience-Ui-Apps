# Altura OS Mobile for Huawei Y9 2019 (JKM), version 1.0

> **Not tested on any phone.** Built and tested only in QEMU virtual machines on GitHub Actions;
> nobody has booted it on a Huawei Y9 2019. Experimental pre-release: tag `altura-os-y9-1.0`.

Altura OS Mobile is Altura OS (a Linux system, not Android) for one phone, the Huawei Y9 2019
(model JKM, for example JKM-LX2) on EMUI 9.1 firmware. Version 1.0 is a **kernel-swap, no-wipe**
build:

- Our own kernel `4.9.148-altura-os` (the "os" profile of the Altura Kernel for Huawei Y9 2019)
  goes into the `kernel` partition, with our small startup code built in. The kernel refuses
  writes to the NV (`nvme`) partition.
- The system lives in image files in `/data/altura/` (or on a microSD card): `rootfs.img`
  (6 GiB) and `home.img` (2 GiB).
- The system is a Debian-based userland from Droidian's rolling package snapshot 101.20261023
  (mostly Debian 13 trixie packages, with some newer Debian packages such as glibc 2.43,
  base-files 13.8). It uses packages from Droidian's repository; it is not endorsed by
  Droidian, Halium or UBports.
- The default session is Altura's shell in a phone layout on phoc; phosh is the automatic
  fallback.
- Android (your GSI) stays installed. Whatever kernel is in the `kernel` partition decides what
  starts: the Altura OS kernel starts Altura, your backed-up Android kernel starts Android.

What is not known: whether it starts on the phone at all, and whether the display, touch, GPU,
Wi-Fi, Bluetooth, audio, calls, SMS, mobile data, camera, GPS, fingerprint, sensors, charging or
suspend work. There is no mandatory access control in Altura OS Mobile 1.0 (SELinux is switched
off in Linux mode) and no lock screen.

Android's data stays encrypted: Altura uses only `/data/altura` and cannot read Android's own
files; share files through the microSD card. There is no zip that turns off Android's encryption
in 1.0 (why: [docs/y9-dfe/README.md](../y9-dfe/README.md); such a build would need a Format Data,
which erases everything on the internal storage).

## Pages

| page | what |
|---|---|
| [INSTALL.md](INSTALL.md) | requirements, never-do list, facts, Internet Recovery first, backups, known-good kernels, the staged first use, install, pending wipes, going back |
| [SWITCH.md](SWITCH.md) | switching between Android and Altura |
| [REMOVE.md](REMOVE.md) | removing Altura OS Mobile (keeps your backups, never wipes) |
| [REPORTING.md](REPORTING.md) | what to send back after each step, and how to redact it |
| [REPORT-TEMPLATE.txt](REPORT-TEMPLATE.txt) | the report form |
| [ARCHITECTURE.md](ARCHITECTURE.md) | how it works: boot path, startup code, storage, safety layers, interfaces |
| [release notes](../releases/altura-os-y9-1.0.md) | what was checked, claims, assets |

## Source

- `mobile/y9-os/`: startup code, root file system recipe, installer, PC script, QEMU test files.
- `mobile/y9-kernel/`: kernel inputs (`profiles/os.conf`, `config/os.fragment`, patches).
- `scripts/y9-os/`, `scripts/y9-kernel/`: build and test scripts.
- `altura/shell/`: the shell (generic code; the phone layout).
- `tests/y9os/`, `tests/y9kernel/`: tests.
- `.github/workflows/altura-os-y9.yml`: builds, tests and (only on a manual run with
  `publish: true`) publishes the pre-release.
