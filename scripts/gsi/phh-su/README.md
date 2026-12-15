# phh-su for Experience UI 2.0 (Pixel Experience 12.1 GSI)

Data for `scripts/gsi/add-phh-su.py`. ponces' Pixel Experience 12.1 v416 "slim" GSI is built as
`treble_arm64_bvN` (no su). Experience Settings needs a root shell to write TWRP's
OpenRecoveryScript and reboot to recovery (`update/Root.kt`, `update/OpenRecovery.kt`), and on the
JKM-LX2 that root is phh-su, as in Experience UI 1.x (AndyYan LineageOS 18.1 `arm64_bgS`).

## Provenance

Everything here comes from phh's own build of the same base, pinned in `manifest.json`:

| | |
|---|---|
| Release | phhusson/treble_experimentations `v416` |
| Asset | `system-squeak-arm64-ab-vanilla.img.xz` (606,191,932 bytes) |
| URL | https://github.com/phhusson/treble_experimentations/releases/download/v416/system-squeak-arm64-ab-vanilla.img.xz |
| SHA-256 (.xz) | `0d9449a45b25f9327fd139886068adff8c888063f3155f11294f9836788b61f2` |
| SHA-256 (raw ext4, 1,815,252,992 bytes) | `3394888867eb48b21d91ae2885ba1664d3b71c1ccaacc389833445be674fb4a6` |
| Build | `google/treble_arm64_bvS/phhgsi_arm64_ab:12/SQ3A.220705.003.A1/221109:userdebug/test-keys` (SDK 32) |

The files are exactly the ones phh's own `/system/bin/phh-securize.sh` deletes to remove su:

| Path in the image | Payload file | Bytes | SHA-256 | Mode, owner | SELinux label |
|---|---|---|---|---|---|
| `/system/bin/phh-su` | `payload/system/bin/phh-su` | 476,204 | `5d808872b697428d4bff8cfe6d581f8b4943e29233f00e372b80d6162bb4a0b3` | 0755 root:shell | `u:object_r:phhsu_exec:s0` |
| `/system/xbin/su` | `payload/system/xbin/su` | 11,088 | `d45afbf42392b900f63fc7c4914d5115f68d09eacb4f878a57d444b1355bc6df` | 04750 root:shell | `u:object_r:su_exec:s0` |
| `/system/etc/init/su.rc` | `payload/system/etc/init/su.rc` | 60 | `d67ba493b13461a0d9c22259c3fad88eb83abaf05b39c395e6c52bd647521a7f` | 0644 root:root | `u:object_r:system_file:s0` |
| `/system/app/me.phh.superuser/me.phh.superuser.apk` | `payload/system/app/me.phh.superuser/me.phh.superuser.apk` | 1,007,563 | `8350033f83e9029256046b1ca64519e9192f2b4a3e5bb8fdef679bbd8002ca9d` | 0644 root:root | `u:object_r:system_file:s0` |
| `/system/xbin` (directory) | | | | 0750 root:shell | `u:object_r:system_file:s0` |
| `/system/app/me.phh.superuser` (directory) | | | | 0755 root:root | `u:object_r:system_file:s0` |

Modes, owners and labels are the phh image's own inode attributes and `security.selinux` xattrs.

* `phh-su`: static 32-bit ARM binary, phh's Superuser daemon and client
  (github.com/phhusson/Superuser, a fork of Koushik Dutta's Superuser). `su.rc` starts it as
  `service sudaemon /system/bin/phh-su --daemon` (class main, no seclabel: init enters
  `phhsu_daemon` through `typetransition init phhsu_exec process phhsu_daemon`). A client run by
  an app connects to the daemon's socket in /dev, and the daemon asks the Superuser app to grant it.
* `xbin/su`: AOSP's debug `su` (system/extras/su, Apache-2.0), shipped by phh next to phh-su.
  `/system/xbin` is 0750 root:shell, so apps cannot see it; Experience Settings' `Root.findSu()`
  then uses `/system/bin/phh-su` (its third candidate).
* `me.phh.superuser.apk`: "Superuser" 1.0.3.3 (versionCode 1033), the F-Droid build (signer
  `CN=FDroid`, certificate SHA-256 `975d8607278d2e35bad9af39d63d77625f38fceff8c5b6034f611ca49a9a2f77`),
  a plain /system/app (no privileged permissions, so no privapp allowlist). It prompts the user to
  grant root to each app. It targets an old SDK, so Android 12 may show its "built for an older
  version of Android" notice when its request screen first opens, as on phh's own image.

Not copied: `/system/app/me.phh.superuser/oat/arm64/me.phh.superuser.{odex,vdex}` (compiled
against phh's boot image, not PE's; the APK contains its `classes.dex`, so ART compiles it on the
device) and `/system/bin/phh-securize.sh`.

The payload is 1,494,915 bytes, so it is committed. CI can instead rebuild it from the pinned image:
`add-phh-su.py fetch --out DIR` downloads the image, checks both SHA-256s, extracts with debugfs,
checks every file against the pins, deletes the image, and `add-phh-su.py apply --payload DIR` uses
it. `add-phh-su.py extract --phh-image <local .img or .img.xz> --out DIR` does the same from a local
copy. Both reproduce this directory byte for byte.

## SELinux

`policy/phhsu.cil` holds the 188 statements of phh's
`/system/system_ext/etc/selinux/system_ext_sepolicy.cil` (SHA-256 `9660d764…3060`) that mention a
`phhsu_*` type (typeattributeset lists reduced to their phhsu members): the `phhsu_daemon`,
`phhsu_exec` and `phhsu_daemon_tmpfs` types, `(typepermissive phhsu_daemon)`, the init type
transition, the /dev type transitions for its socket, `appdomain`/`shell` connectto and execute
rules, and the daemon's own rules. `policy/file_contexts` holds the phh lines that label the files.

phh-su's policy is not in `plat_sepolicy.cil` in either image: it is part of phh's treble
system_ext policy, which ponces' PE 12.1 ships unchanged even though its build has no su (PE's
`vndk.rc` and `phh-ota.rc` already run helpers as `u:r:phhsu_daemon:s0`). In PE 12.1 v416 all 188
statements are present (non-attribute rules byte-identical; every attribute membership present),
`/system/bin/phh-su` is labeled `phhsu_exec` by PE's `system_ext_file_contexts`, and the AOSP
`su`/`su_exec` types and the `/system/xbin/su` line are in PE's userdebug `plat_sepolicy.cil` /
`plat_file_contexts`. So on PE no policy file changes and both sha256 files stay as they are.

The script still checks this on every image, and appends only what is missing (statements to
`system_ext_sepolicy.cil`, lines to `system_ext_file_contexts`). After such an edit it rewrites
`system_ext_sepolicy_and_mapping.sha256` the way AOSP builds it (system/sepolicy Android.bp,
android12L-release: `cat system_ext_sepolicy.cil system_ext_mapping_file | sha256sum`, where the
mapping file is the partition's own `mapping/<PLATFORM_SEPOLICY_VERSION>.cil`, 32.0 on 12L; the
plat file is `cat plat_sepolicy.cil mapping/32.0.cil | sha256sum`). The script first confirms the
image's current hash file reproduces with that formula and refuses to edit otherwise. init
(system/core/init/selinux.cpp `FindPrecompiledSplitPolicy`) uses the vendor's
`precompiled_sepolicy` only if `plat_`, `system_ext_` and `product_sepolicy_and_mapping.sha256`
each equal the vendor's `precompiled_sepolicy.<name>` (a hash present on one side only also means
compile). An Android 9 vendor (EMUI 9.1) has no `precompiled_sepolicy.system_ext_…sha256`, so on
the JKM-LX2 init always compiles: `secilc plat_sepolicy.cil -m -M true -G -N -c 30
mapping/28.0.cil [mapping/28.0.compat.cil] system_ext_sepolicy.cil [system_ext mapping/28.0.cil]
[system_ext mapping/28.0.compat.cil] /vendor/etc/selinux/plat_pub_versioned.cil
/vendor/etc/selinux/vendor_sepolicy.cil`.

## Use

After `repack-gsi.py --profile pe12` (which removes the base's shared blocks and leaves a 64 MiB
reserve), before `verify-system-image.py` and before `fit-device-image.py` deduplicates and fits:

    python3 -I scripts/gsi/add-phh-su.py apply --image "$OUT/image/system.img" \
        --repack-manifest "$OUT/image/repack-manifest.json"

`scripts/gsi/repack.sh` runs exactly this for `EXPERIENCE_PROFILE=pe12` (with
`--payload "$EXPERIENCE_PHH_SU_PAYLOAD"` when that is set, e.g. by the gsi12 workflow's
`phh_su_from_source` input), so every 2.0 image (`ExperienceUI-2.0-arm64_bgS`) and the JKM-LX2
fit made from it carry phh-su; `verify-system-image.py --base-profile pe12` checks the files,
modes, owners and labels against `manifest.json` again.

It refuses an image that already has any su (`/system/bin/phh-su`, `/system/xbin/su`,
`/system/bin/su`, `su.rc`, the Superuser app), that is not SDK 32, that still has `shared_blocks`,
whose policy lacks the AOSP su domain, or when any payload or policy file differs from its pin.
Afterwards it checks every file's content, mode, owner and label and runs `e2fsck -fn`.
`add-phh-su.py verify --image system.img` repeats the file checks on any later image.

PE's `rw-system.sh` always applies phh's "securize" property set (it resets `ro.debuggable=0`,
`ro.secure=1`, `ro.build.type=user`) and has no `/mnt/phh/xbin` bind mount; phh-su does not depend
on those properties, and apps reach it as `/system/bin/phh-su`.

## PixelOS 14 (Android 14, EROFS): the JKM-LX2 su build

The JKM-LX2 personal PixelOS 14 build has an su variant (`.github/workflows/jkm-lx2-personal-pixelos14.yml`
with the input `su`; `docs/releases/jkm-lx2-personal-pixelos14-su.md`) that carries this same
payload. `add-phh-su.py` edits ext4 images with debugfs and only accepts SDK 32; the PixelOS 14
image is EROFS, built from the read-only base by `scripts/gsi/make-erofs-system.py`, so there:

    make-erofs-system.py build ... --add-manifest scripts/gsi/phh-su/manifest.json
    make-erofs-system.py compare ... --add-manifest scripts/gsi/phh-su/manifest.json

`build` checks every payload file against `manifest.json`, refuses a base that has any
`refuse_if_present` path, and checks the base's policy with this script's own CIL and
file_contexts code (read only): every statement of `policy/phhsu.cil` must already be in
`plat_sepolicy.cil` + `system_ext_sepolicy.cil`, `plat_types_required` must be declared, and the
base's file_contexts must give every added path the pinned label. On MisterZtr's PixelOS 14 slim
GSI (v2024.08.24, TrebleDroid-based) all 188 statements are present and every label matches, so
no policy file changes; a base where anything is missing is refused (nothing is edited). The files
are then written with their mode, owner and `security.selinux` (label + NUL) into a staging tree
mounted over the base as a read-only overlay, and the EROFS image is built from that. `compare`
expects exactly these six paths on top of the base, each as pinned. Android 14 still runs the
static 32-bit `phh-su` (the JKM-LX2 kernels have `CONFIG_COMPAT=y`) and `xbin/su` links only
against libc/libc++/libm/libdl. phh su on Android 14 has not been tried on a phone.

The su build also raises `ro.system.build.date.utc` in `/system/build.prop` by one second
(`--system-date-utc-plus 1`, checked by `compare`), the only property it changes: Experience
Updater identifies an installed pure build, and confirms its own install, by that date, so the su
and plain builds of the same base must not share it. As on PE 12.1, PixelOS's `rw-system.sh` has
no `/mnt/phh/xbin` bind mount and nothing adds a `su` on apps' command path: only apps that run
`/system/bin/phh-su` (the Experience apps' `Root.kt`) can ask for root, and `/system/xbin/su`
(0750 directory) serves root and the adb shell only.
