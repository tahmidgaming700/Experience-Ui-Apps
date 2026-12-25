# Turning off Android's data encryption on the Huawei Y9 2019 (JKM): why there is no recovery zip

Status: research result, 2026-12-25. **There is no recovery zip** for this, and none is planned for
the current GSIs. What exists is an optional, prepared but unused system-image overlay for a
possible future PixelOS 14 build, its checks, and a read-only vendor check. It has **never been
tested on a phone**, and none of it is in any workflow or release.

The question: can a TWRP zip turn off Android's data encryption ("DFE", disable forced encryption)
so that Altura OS Mobile (Linux) can read Android's files on the data partition? The owner accepts
one Format Data (back up first).

Short answer:

- On this phone the file that switches encryption on is `/vendor/etc/fstab.kirin710` (the `/data`
  line has `fileencryption=aes-256-xts:aes-256-cts`). The vendor partition is **EROFS** (a
  read-only file system) and verified with AVB. Rebuilding or rewriting vendor, odm or vbmeta is on
  our never-touch list, so the classic DFE zip (edit the vendor fstab) is out.
- The usual workaround is to override that file from the system partition. A recovery zip cannot
  do that either, because **both of our GSI system images are read-only by construction**:
  PixelOS 14 (Android 14) is EROFS, and Pixel Experience 13 (Android 13) is ext4 with the
  **`shared_blocks`** feature, which the kernel mounts read-only only (and the image has about
  56 MiB free, far too little to unshare it on the phone).
- So the override can only be put in at **build time**, inside the system image. That is
  possible for the PixelOS 14 build with the mechanism its phh-su variant already uses
  (`make-erofs-system.py --add-manifest`). The overlay for that is in `mobile/y9-dfe/system-overlay`,
  checked by `scripts/y9-dfe/check-dfe.sh` and `tests/y9dfe/test_dfe.py`, but no workflow uses it.
  Whether to make such a build is the owner's decision (see "If a DFE build is wanted").
- Today, the safe way to share files between Android and Altura OS Mobile is the **microSD card**
  (see "What to do instead").

## 1. Facts (with evidence)

| # | Fact | Evidence |
|---|------|----------|
| E1 | The stock vendor fstab is `/vendor/etc/fstab.kirin710`, 2,264 bytes, SHA-256 `5b22740a4b87eeb38e06b282c1c019a210f1cab51faaf0a3eabee7ca3ce7dce3`, label `u:object_r:vendor_configs_file:s0`, mode 0644. Its `/data` line: `/dev/block/by-name/userdata /data f2fs nosuid,nodev,noatime,discard,inline_data,inline_xattr wait,check,fileencryption=aes-256-xts:aes-256-cts,reservedsize=20M`. | VENDOR item of JKM-LGRP2-OVS 9.1.0.373 `update_full_base.zip` (SHA-256 `a32c67f5...`, the package `scripts/twrp/jkm_stock.py` reads), sparse image unpacked and the file read from the EROFS image; label from the image's shared xattr |
| E2 | The vendor's `/vendor/etc/init/hw/init.kirin710.rc` runs `mount_all /vendor/etc/fstab.${ro.hardware}` on `fs` and on `charger`. `androidboot.hardware=kirin710`. There is no `/odm/etc/fstab.*`. | same vendor image, init.kirin710.rc lines 333-334 and 347-352; odm image `/etc` listing; research-bootchain (cmdline) |
| E3 | The device-tree fstab mounts `vendor`, `odm` and `preavs` as EROFS, `ro`, `wait,avb` in first stage. No `/data` entry there. | stock DT (base.dts, `firmware/android/fstab`) |
| E4 | vold reads the same file: `ReadDefaultFstab()` = DT fstab + `GetFstabPath()`, which tries `/odm/etc/fstab.<hardware>` then `/vendor/etc/fstab.<hardware>`. vold starts on `early-fs` (before `fs`). | AOSP 14 `fs_mgr/libfstab` (`fs_mgr_fstab.cpp` GetFstabPath, ReadDefaultFstab), `vold/main.cpp` process_config, `rootdir/init.rc` (`on early-fs: start vold`) |
| E5 | With no encryption flag on `/data`, `fs_mgr_mount_all` returns `FS_MGR_MNTALL_DEV_NOT_ENCRYPTABLE`, init sets `ro.crypto.state=unsupported` and continues; `ro.crypto.type` stays unset, so `installkey`, vold's key setup and `mkdir ... encryption=` are skipped. init.rc has an explicit `on zygote-start && property:ro.crypto.state=unsupported` path. FBE is required only for new launches; this vendor reports `ro.product.first_api_level=27`. | AOSP 14 `fs_mgr.cpp` handle_encryptable, `init/builtins.cpp` queue_fs_event, do_installkey, is_file_crypto; `vold/FsCrypt.cpp` IsFbeEnabled checks; init.rc lines 1072-1093; vendor `default.prop` |
| E6 | Both GSIs are TrebleDroid-based and carry phh's patch "FDE is dead. Fallback FDE to no encryption" (old `encryptable=`/`forceencrypt=` flags no longer make the fstab invalid) and its relatives for unencrypted devices. | `ponces/treble_aosp` android-14.0 `patches/trebledroid/platform_system_core/0010-*`, `0015-*`; the GSIs' `/system/bin/init` has no upstream string `flag no longer supported` and has `forcefdeorfbe=` (checked on PixelOS_treble_arm64_bN_slim-14.0-20240824 and PixelExperience_arm64-ab-slim-13.0-20230914, both SHA-256 pinned in the workflows) |
| E7 | AOSP policy does not let init mount over a file; TrebleDroid adds `(allow init vendor_configs_file (file (getattr mounton)))`, and its own `vndk.rc` already bind-mounts a system file over a vendor file (`/vendor/etc/usb_audio_policy_configuration.xml`). | AOSP 14 `sepolicy/public/init.te` (only `dir mounton`); TrebleDroid `device_phh_treble` `sepolicy/vndk_detect.te:20`, `vndk.rc:4`; the rule is in `system_ext_sepolicy.cil` of both GSIs (`dfe.py check-base` passes on both) |
| E8 | PixelOS 14 system image: EROFS. PE 13 system image: ext4 with `shared_blocks` ("deduplicated filesystems mount read-only only"), about 56 MiB free. A recovery cannot add a file to either. | `.github/workflows/jkm-lx2-personal-pixelos14.yml` header; `scripts/gsi/ext4-dedup.c`; `docs/releases/jkm-lx2-personal-pe13.md` ("The image is read-only"); `debugfs stats` of both base images |
| E9 | Before `fs`, nothing else that init reads is writable: no boot ramdisk (system-as-root), and vendor, odm, product, cust, version and preavs are AVB-verified. `/data`, `/cache` and `/splash2` are mounted by the very `mount_all` we would need to change. | stock GPT and DT vbmeta parts list (`vbmeta,kernel,vendor,odm,cust,version,product,system,...`); research-install |

## 2. Why no recovery zip

A DFE zip has to change what init and vold read for `/data` (E2, E4) before they read it. The only
places that are read early are vendor/odm (EROFS + AVB, never written by us), the kernel command
line (in the bootloader's hands) and the system partition. The system partition is the one the
GSI zips write, but as a whole image; from TWRP, both images are read-only (E8). A zip that only
works on a writable system would refuse on every JKM build we ship, so shipping it would mislead.

Ideas that were rejected:

- Rewriting vendor with a modified fstab: needs a new EROFS image the 2018 Huawei 4.9 EROFS driver
  can read, breaks the AVB hashtree, and vendor is on the never-touch list.
- Unsharing the PE 13 ext4 image on the phone (`e2fsck -E unshare_blocks`): needs about 290 MiB
  more than the image has, and our rules forbid fsck/resize on phone partitions.
- Changing `androidboot.hardware` in the kernel image header: the vendor's `mount_all` would then
  find no fstab and init would ask for recovery; many HALs also key on that name.
- TrebleDroid's `rw-system.sh` (runs on `post-fs`): too late, after `mount_all`, and not writable.

## 3. What would work: a DFE PixelOS 14 build (prepared, not wired)

`mobile/y9-dfe/system-overlay/` adds three paths to the system image:

| path | label | what |
|------|-------|------|
| `/system/etc/altura-dfe/` | `system_file` | directory |
| `/system/etc/altura-dfe/fstab.kirin710` | `vendor_configs_file` (the stock file's label) | the stock fstab with exactly `,fileencryption=aes-256-xts:aes-256-cts` removed from the `/data` line; everything else byte-identical |
| `/system/etc/init/altura-dfe.rc` | `system_file` | one action, below |

```
on init && property:ro.hardware=kirin710 && property:ro.vendor.build.fingerprint=kirin710/kirin710/kirin710:9/PPR1.180610.011/root202112101011:user/release-keys
    mount none /system/etc/altura-dfe/fstab.kirin710 /vendor/etc/fstab.kirin710 bind
```

Why this shape:

- `on init` runs before `early-fs` (vold reads the fstab when it starts) and before `fs` (the
  vendor's `mount_all`), and also in charger mode. `/vendor` is already mounted by first-stage
  init. The mount is made after init sets up its shared mount namespaces, so it is visible to
  vold too (AOSP 14 `init/mount_namespace.cpp`: `/` is made `MS_SHARED | MS_REC` first).
- It is a bind mount of a file over a file; nothing on vendor is written, and the AVB hashtree is
  untouched.
- The guard makes it do nothing unless the vendor is exactly the 9.1.0.373 vendor the copy was
  made from. On any other vendor, or if the mount fails, init uses the stock fstab and `/data`
  stays encrypted: it fails safe.
- The copy keeps the stock label, so every vendor process that read the stock file still can.
  init only needs `mounton` on the target, which TrebleDroid allows (E7). (The JKM PixelOS 14
  kernel is a permissive build anyway.)
- Removing the flag (instead of writing `encryptable=footer`) gives plain no encryption on AOSP and
  on TrebleDroid alike (E5, E6).

### If a DFE build is wanted (integrator steps; nothing of this is done)

1. In `jkm-lx2-personal-pixelos14.yml`, a separate release family (like `su`), e.g. input
   `dfe: true`, tag `jkm-lx2-personal-pixelos14-dfe`, its own asset name and manifest version. It
   must never be offered as an update to a phone running the normal build, because switching
   between the two needs a Format Data each time.
2. Before the build: `python3 -I scripts/y9-dfe/dfe.py check-base "$WORK/base"` and
   `sh scripts/y9-dfe/check-dfe.sh`.
3. Build and compare with `--add-manifest mobile/y9-dfe/system-overlay/manifest.json` (both
   `make-erofs-system.py build` and `compare`), exactly as the su variant passes its manifest.
4. Its installer must, before writing anything, mount vendor read-only and run
   `mobile/y9-dfe/dfe-precheck.sh` (exit 0 = the 9.1.0.373 vendor; 1 = refuse), and must end with
   the Format Data instruction below. It must not format anything itself.

### Using such a build (owner steps)

1. **Back up first.** Everything on the phone's internal storage is erased in step 3: photos,
   apps, accounts, the `/data/altura` store and its kernel backups. Copy them to a PC or the
   microSD card.
2. Install the DFE build zip in TWRP.
3. Still in TWRP: Wipe > Format Data > type `yes`. This erases the data partition, and the next
   Android start creates it again without encryption.
4. Start Android and set it up. Altura OS Mobile can then read Android's files in `/data/media/0`
   (the internal storage).

Undo: install the normal (encrypted) build, then Format Data again in TWRP (this erases
everything again); the next start encrypts the new data partition.

Security: without encryption, **anyone holding the phone** can read every file on it with TWRP,
fastboot-booted tools or Altura OS Mobile, even when the phone is locked with a PIN. Lost phone =
readable data.

Risks that remain (unverified, untested): the bind mount, vold and Android 14 on an unencrypted
f2fs `/data` on this exact phone; Huawei vendor services that might expect encryption; TWRP's
FBE handling of an unencrypted `/data` (it should simply mount it). If Android starts with the old
encrypted data still in place (no Format Data), it fails to start; Format Data in TWRP fixes that.

## 4. What to do instead (works today)

- **microSD card (recommended).** Altura OS Mobile's kernel reads exFAT, ext4 and vfat cards. In
  Android, keep photos and documents on the card, or copy them there with the Files app before
  switching. Nothing on the phone has to change.
- From Android, copy files to a PC over USB (MTP) and back to the card.
- Altura OS Mobile's own files live in `/data/altura` (a plain folder at the top of the data
  partition, which is not encrypted); Android's encrypted folders stay unreadable from Linux and
  must not be written from Linux.

## 5. Files

- `mobile/y9-dfe/README.txt`: the plain-English summary for the owner.
- `mobile/y9-dfe/system-overlay/`: `manifest.json` (make-erofs-system.py format) and the two
  payload files.
- `mobile/y9-dfe/dfe-precheck.sh`: read-only vendor check for a future DFE installer.
- `scripts/y9-dfe/dfe.py`: `verify`, `derive STOCK OUT`, `manifest`, `check-base DIR`.
- `scripts/y9-dfe/check-dfe.sh`: static checks (no device access, writes nothing).
- `tests/y9dfe/test_dfe.py`: `python3 -m unittest discover -s tests/y9dfe -v`.
