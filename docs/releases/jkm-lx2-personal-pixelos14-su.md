# Personal build for the owner's Huawei Y9 2019 (JKM-LX2): PixelOS 14 with phh su

The **su variant** of the [personal PixelOS 14 build](jkm-lx2-personal-pixelos14.md): the same
PixelOS 14 (Android 14) image, the same removals, the same third-party kernel and the same
installer that **keeps your data**, plus **phh su** (phh's superuser: root on request, with a
Superuser app that is meant to ask you each time; not tried on Android 14). It is a **separate
pre-release** (tag `jkm-lx2-personal-pixelos14-su`, zip
`ExperienceUpdate-jkm-lx2-pixelos14-su-personal.zip`), offered only in the update channels named
when it is published (there is no default; the intended one is **beta**, and stable keeps the plain
build). Everything the
[plain build's notes](jkm-lx2-personal-pixelos14.md) say about the kernel, the flashing risks, the
factory reset and the way back applies here unchanged; this page adds what root changes.

<!-- changelog -->
PixelOS 14 (Android 14) with phh su (root). Keeps your data - back up first. Also replaces the kernel.
Root: phh su and its Superuser app are added (as in phh's own TrebleDroid builds); the Superuser app is meant to ask before any app gets root (not tried on Android 14; if it cannot run, every request is denied). Only apps that run /system/bin/phh-su can ask (the Experience apps do); apps that look for a plain su command (Termux, most root apps, root checkers) find none. Any app you grant root can do anything on the phone: read every app's data and your accounts, change or break the system. Only allow apps you trust. With USB debugging on (it is, without authorization, in this userdebug build) the adb shell can become root without a prompt.
Writes the system partition AND the kernel partition (Iceows' patched Kirin 710 kernel, a third-party build; SELinux is permissive, so it does not limit root either). The recovery uses the same kernel: the current kernel is saved to the microSD card first (Download/ExperienceUpdates/backup-kernel-stock-<date>.img when it is the stock kernel); if neither Android nor the recovery starts, restore the stock kernel with a computer: fastboot flash kernel <that file>.
Otherwise the same as the plain PixelOS 14 build: MisterZtr's last PixelOS GSI (v2024.08.24, security patch 2024-08-05; archived), no Experience apps. PixelOS reports Pixel device identities to some Google apps and hooks Play Integrity checks (PropImitationHooks, upstream; this build adds no spoofing of its own); banking apps may still refuse a phone with su.
Not boot-tested: nobody has tried it on a phone, and phh su has not been tried on Android 14 on this phone. Android 14 with a new kernel may need a factory reset (erases the phone). Install with the recovery's Apply update from SD card (about 1.5 GB), then tap Reboot system now. To remove root, install the plain PixelOS 14 zip (keeps data).
Needs the stock EMUI 9.1 vendor. Offered only to pure Pixel Experience 13 (Android 13) and to PixelOS 14 itself, never to Experience UI.
Built for a JKM-LX2 whose system partition was repartitioned to 22,573,744,128 bytes; a recovery that reports only kirin710 needs exactly that size, so a stock JKM-LX2 (2,508,193,792 bytes) is refused there.
<!-- /changelog -->

> **Read this first**
> - **Everything in the plain build's "Read this first" applies.** This zip **replaces the
>   kernel**, which the recovery also uses: have a computer with fastboot ready, and keep the
>   kernel backup the installer saves to the microSD card
>   (`fastboot flash kernel backup-kernel-stock-<date>.img`; see
>   [If nothing starts](jkm-lx2-personal-pixelos14.md#if-nothing-starts)). SELinux is
>   **permissive**, the kernel is a **third-party** build, the security patch is **2024-08-05**
>   with no newer one coming, PixelOS ships **PropImitationHooks** (upstream), and a **factory
>   reset** (erases the phone) may be needed.
> - **Which apps can get root.** Only apps that run `/system/bin/phh-su` (the Experience apps'
>   root helper does). The only `su` on the command path is `/system/xbin/su`, inside a directory
>   apps cannot open (0750 root:shell); phh's own GSIs bind-mount a `su` for apps in their
>   `rw-system.sh`, PixelOS's does not, and this build adds none. So Termux's `su`, libsu-based
>   apps and root checkers report no root.
> - **Root is all-powerful.** An app you allow in the Superuser prompt runs as root: it can read
>   and change every other app's data, your accounts and saved passwords, install or remove
>   anything, change the system and the kernel partition, and hide itself. With SELinux permissive
>   nothing else limits it. Only allow apps you trust; deny anything you did not start yourself.
> - **adb is a root shell.** This `userdebug` PixelOS has USB debugging on without authorization,
>   and `/system/xbin/su` (04750 root:shell) can be run by the adb `shell` user without a prompt:
>   anyone with the phone unlocked and a USB cable gets root. Turn USB debugging off in
>   Developer options if that matters.
> - **Banking and integrity checks.** Apps that look for su (banking, some games, DRM) may refuse
>   to run. This build adds no hiding and no spoofing.
> - **Not boot-tested. Not tried on a phone.** Neither PixelOS 14 on this phone nor phh su on
>   PixelOS 14 has been tried. The Superuser app targets Android 5.1 (SDK 22). Android 14 refuses
>   to *install* apps below SDK 23; an app already in the system partition is probably exempt, but
>   that is untried. If it does not run, phh su denies every request (it fails closed). If it does,
>   Android 14 may show "This app was built for an older version of Android" when it first asks.
> - **The repository is public.** Published as a **pre-release** (never "latest", not on the
>   website); every phone reading `pixel-experience-jkm-lx2.json` in the channels it is published to
>   (named at dispatch; no default) is offered it as an ordinary update, including phones on the
>   plain PixelOS 14 there.

| File | What it is |
|---|---|
| `ExperienceUpdate-jkm-lx2-pixelos14-su-personal.zip` | The TWRP zip: `system.img` (PixelOS 14 with phh su, EROFS, as 128 MiB pieces `system.img.000` ...), `kernel.img` (Iceows' kernel) and the installer (the plain build's `update-binary-pixelos14`). Signed with the public AOSP test key. |
| `ExperienceUpdate-jkm-lx2-pixelos14-su-personal.zip.sha256` | Checksum. |
| `repack-manifest.json`, `verification.json`, `kernel-check.json`, `identity-hooks.txt`, `installer-check.txt`, `system-build.prop`, `SHA256SUMS` | As in the plain build; `repack-manifest.json` also lists the added files (`added`) and the changed date (`pure_base.changed_properties`), and `verification.json` checks both. |
| `jkm-lx2-personal-pixelos14.md` | The plain build's notes (the kernel, the installer, the way back). |

## What is added

Exactly the files phh's own su builds carry (the ones phh's `phh-securize.sh` deletes to remove
su), pinned in [`scripts/gsi/phh-su/manifest.json`](../../scripts/gsi/phh-su/manifest.json) and
taken from phhusson/treble_experimentations `v416` (`system-squeak-arm64-ab-vanilla`), the same
payload the Experience UI 2.0 builds carry (see [`scripts/gsi/phh-su/README.md`](../../scripts/gsi/phh-su/README.md)):

| Path | Mode, owner | SELinux label | What it is |
|---|---|---|---|
| `/system/bin/phh-su` | 0755 root:shell | `u:object_r:phhsu_exec:s0` | phh's su daemon and client (static 32-bit ARM; Iceows' kernel has `CONFIG_COMPAT=y`) |
| `/system/xbin/su` | 04750 root:shell | `u:object_r:su_exec:s0` | AOSP's debug su (only root and the shell user can run it) |
| `/system/xbin` (directory) | 0750 root:shell | `u:object_r:system_file:s0` | |
| `/system/etc/init/su.rc` | 0644 root:root | `u:object_r:system_file:s0` | `service sudaemon /system/bin/phh-su --daemon` (class main) |
| `/system/app/me.phh.superuser/me.phh.superuser.apk` | 0644 root:root | `u:object_r:system_file:s0` | Superuser 1.0.3.3 (F-Droid build), the app that asks you |
| `/system/app/me.phh.superuser` (directory) | 0755 root:root | `u:object_r:system_file:s0` | |

**SELinux.** PixelOS 14 is built on TrebleDroid, whose `system_ext` policy carries phh su's rules
even in builds without su (PixelOS's own `phh-ota.rc`, `evgrab.rc` and others run as
`u:r:phhsu_daemon:s0`). `scripts/gsi/make-erofs-system.py` checks the base before it adds
anything: all 188 statements of `phh-su/policy/phhsu.cil` (the `phhsu_daemon`/`phhsu_exec` types,
`typepermissive phhsu_daemon`, the init transition, the socket rules) are in its
`plat_sepolicy.cil` + `system_ext_sepolicy.cil`, the AOSP `su`/`su_exec` types are in
`plat_sepolicy.cil`, and its `plat_file_contexts`/`system_ext_file_contexts` give every added path
the label in the table (`/system/bin/phh-su` -> `phhsu_exec`, `/system/xbin/su` -> `su_exec`, the
rest `system_file`). So **no policy file is changed** and the `*_sepolicy_and_mapping.sha256`
files stay the base's. Each file's label is stored in the EROFS image as its `security.selinux`
extended attribute (with the trailing NUL, as in Android's own images), and the comparison after
the build reads it back from the mounted image. The kernel is permissive anyway (Iceows' `PM`
build), so a missing rule would be logged, not enforced.

**How it gets into the EROFS image.** The base is mounted read-only and never written. The added
files go into a staging directory (content, mode, owner, label) whose existing parent directories
(`/`, `/system`, `/system/bin`, `/system/etc/init`, `/system/app`) are copies of the base's (mode,
owner, every extended attribute); the staging directory is mounted over the base as a read-only
overlay, and `mkfs.erofs` (same options as the plain build) reads that. The comparison afterwards
expects every base path except the removals unchanged and **exactly these six paths** added, each
with the pinned content, mode, owner, group and label and no other extended attribute. The
image is about 1.5 MB larger than the plain one and still far below the stock 2,508,193,792-byte
system partition, let alone the repartitioned 22,573,744,128-byte one this build is made for (the
build requires at least 48 MiB to spare).

**One property changes:** `ro.system.build.date.utc` in `/system/build.prop` is the base's plus one
second (1724494044 -> 1724494045 for v2024.08.24; `make-erofs-system.py --system-date-utc-plus 1`).
The file is otherwise the base's, byte for byte, with the base's mode, owner and label, and the
comparison checks exactly that. Experience Updater identifies an installed pure build by this
date, and records an install as done once the date changes; with the plain build's date it would
never see the su build as installed and would offer it again after every install. The
human-readable `ro.system.build.date` and the fingerprint are left as the base's.

Build number `PX14S.<UTC timestamp>` (the plain build is `PX14.<timestamp>`); the updater manifest
names it "PixelOS 14 (phh su)".

## Channels: named at dispatch (intended: su in beta, plain in stable)

`pixel-experience-jkm-lx2.json` holds one build per Android version per channel. An su run must
name its channels (`beta`, `stable` or `stable and beta`; `default` is refused): there it
**replaces** the plain PixelOS 14 build, and every phone on that channel that runs plain PixelOS
14 is offered the su build as an ordinary update. The intended setup is su in **beta** only, so
stable keeps the plain build (the su run never touches a channel it was not dispatched for). A later
plain run with the default channels leaves beta's su build alone and updates stable only; to put
the plain build back in beta, dispatch the plain build with channels `beta` after removing the su
build from beta (`PX14S.*` sorts above `PX14.*`, so the manifest writer refuses to put a plain build
over it). The two builds have separate tags and zips: neither run can replace, roll back or delete
the other's release.

Because the two images have different `ro.system.build.date.utc` values (above), Experience Updater
recognises either one after an install through it or by hand, and the manifest step refuses a run
whose date equals the other build's. Going from su back to plain is not offered as an update
(`PX14S.*` is the higher build number): install the plain zip from the recovery.

## Install

As in the plain build ([Install](jkm-lx2-personal-pixelos14.md#install)): back up from Android,
put this zip and the Pixel Experience 13 zip (the way back) on the microSD card, check
`sha256sum -c ExperienceUpdate-jkm-lx2-pixelos14-su-personal.zip.sha256`, recovery > **Apply
update from SD card**, then **Reboot system now**; copy the kernel backup to a computer. On the
first start, open **Superuser** once so it can answer requests (if it is missing or does not open,
phh su denies every request). If Android 14 does not start:
recovery > **Factory data reset** (erases the phone). If nothing starts:
`fastboot flash kernel backup-kernel-stock-<date>.img` (see
[If nothing starts](jkm-lx2-personal-pixelos14.md#if-nothing-starts)).

To remove root, install the plain `ExperienceUpdate-jkm-lx2-pixelos14-personal.zip` (it keeps
data and writes the whole system partition again).

## Sources and credits

- phh su and Superuser: Pierre-Hugues Husson (phhusson), from Koushik Dutta's Superuser
  (github.com/phhusson/Superuser, Apache-2.0); AOSP `su` (system/extras, Apache-2.0); the binaries
  are phh's own, from phhusson/treble_experimentations `v416`.
- Everything else: see the [plain build](jkm-lx2-personal-pixelos14.md#sources-and-credits).
- Not boot-tested; `boot_tested` is false in the update manifest.
