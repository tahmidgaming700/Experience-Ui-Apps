# device/huawei/jkm — TWRP device tree for the Huawei Y9 2019 (JKM-LX1/LX2/LX3)

Unofficial tree used to build **ExperienceTWRP for JKM-LX2**, a vanilla TWRP 3.7.0_11 image
for the `recovery_ramdisk` partition. It is not an official TWRP (TeamWin) or Huawei product.
Nothing in it has been tested on a phone by the people who made it.

## Origin and licences

Ported from public trees by **Iceows (Raphael Mounier)**, whose Kirin 710 / EMUI 9.1 recovery
for the P Smart 2019 has been reported (by third parties) to boot on JKM phones:

| Upstream | Branch | Commit | Used for |
|---|---|---|---|
| https://github.com/Iceows/shrp_android_device_huawei_potter | android-11 | 9731b8e51df3b1ec9f2f55fe991063e9fe718397 | makefiles, init rc, ueventd, fstab/flags, fixlinks.sh, sepolicy |
| https://github.com/Iceows/android_device_huawei_twrp-common | android-11 | 1d2887750c38f018ff6071f4dd09c918eebfbe2f | BoardConfigCommon (merged into BoardConfig.mk), `logging/` stubs, f2fs patch |

The upstream trees carry no LICENSE file; their makefiles carry Apache-2.0 headers
(BoardConfigCommon.mk: "Copyright (C) 2022 Team Win Recovery Project, SPDX Apache-2.0").
Those headers are kept, and our changes are offered under the same Apache-2.0 terms. The
f2fs-tools patch (`patches/`) modifies GPL-2.0 code from AOSP `external/f2fs-tools` and is
GPL-2.0 like the code it patches. TWRP itself (bootable/recovery) is GPL-3.0; AOSP parts are
Apache-2.0.

## What was changed for JKM

- device name `jkm`, `twrp_jkm` product, model "Y9 2019 (JKM)".
- vanilla TWRP: all SHRP_* settings removed.
- **no FBE decryption**: Huawei TEE / keymaster / gatekeeper blobs and the keymaster relink
  list are not used, `TW_INCLUDE_CRYPTO` is unset. `sepolicy/` is kept unchanged from potter
  (it still labels the TEE binaries, which are simply absent here).
- **no Huawei blobs committed**: the upstream trees bundle Huawei touch libraries, touch
  firmware and TEE binaries, plus prebuilt `parted`/`mkfs.ext4`. None of those are copied.
  The touch daemon and its libraries (`aptouch_daemon`, `libthp`, `libtsa`, `libafehalJACK*`,
  touch firmware) are already on every JKM phone in its stock `recovery_vendor` partition,
  which the bootloader loads together with `recovery_ramdisk`. The single Huawei library the
  ramdisk adds, `vendor/lib64/libc_secshared.so` (needed by that daemon), is copied by CI
  unmodified from the official JKM 9.1.0.373 firmware, sha256-checked (`scripts/twrp/jkm_stock.py`).
- `twrp.flags` / `recovery.fstab` checked against the GPT of the JKM firmware (`/ramdisk`,
  `/boot`, `/recovery` removed; they do not exist on JKM).
- header layout (base 0x10000000, page 2048, offsets) checked against the stock JKM
  `RECOVERY_RAMDISK`; the image is gzip like stock.

## Build

See `.github/workflows/twrp-jkm-lx2.yml` and `scripts/twrp/build-jkm.sh`: minimal manifest
`platform_manifest_twrp_aosp` branch `twrp-11`, this tree at `device/huawei/jkm`, the f2fs
patch applied to `external/f2fs-tools`, then `lunch twrp_jkm-eng && mka recoveryimage`.
