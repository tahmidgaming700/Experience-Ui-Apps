# Huawei Y9 2019: converting to the Chinese firmware (JKM-AL20, all/cn)

This kit helps you install Huawei's official Chinese firmware **JKM-LGRP1-CHN 9.1.0.231** (model
JKM-AL20, vendor/country `all/cn`, EMUI 9.1, March 2021 security patch) on a Huawei Y9 2019 whose
oeminfo you have already changed to the JKM-AL20 with `all/cn`.

**It is not tested on a phone.** Nobody working on this repository has done this conversion on a
Y9 2019. The kit itself only downloads files and reads your phone; the flashing is done by Huawei's
own signed updater, started by HuRUpdater, a third-party tool (as reported; its internals are not
documented). HuRUpdater is not known to have been tested on EMUI 9.1 or on a Kirin 710 phone.

The kit:

| File | What it does |
|---|---|
| `mobile/y9-cn-convert/y9-cn-backup.sh` | Read-only. With the phone in TWRP: checks that oeminfo names JKM-AL20 with `all/cn` and that the battery is at least 50%, and copies to your PC the firmware partitions the conversion overwrites (bootloaders, kernel, dts/dto, vbmeta, TWRP, eRecovery, TEE, modem and sensor firmware), plus the modem NV and oeminfo, with sha256 checks. It does not copy system, vendor, odm, product, cust, cache or userdata, so it is not a full image of the phone. |
| `mobile/y9-cn-convert/get-cn-firmware.sh` | Downloads the three official packages from Huawei's update server (`update.dbankcdn.com`), checks Huawei's own file lists, the sizes and the MD5s, and saves them under the names HuRUpdater expects. |
| `mobile/y9-cn-convert/firmware.lock` | The three packages: file list URL, file name, MD5 and size. |

The firmware itself is not in this repository; it is Huawei's and is downloaded from Huawei.

## What the conversion overwrites

The full package (`update_full_base.zip`, 2.9 GB) contains `PTABLE.APP`, `USERDATA.APP` and an
`UPDATE.APP` with these images (read from the package itself):

- **the partition table** (`HISIUFS_GPT`). Any partition size you changed (for example a larger
  `system`) goes back to Huawei's layout;
- **the bootloaders**: `xloader`, `fastboot`, plus `hhee`, `trustfirmware`, `fw_lpm3`, `teeos`;
- `dts`, `dto`, `vbmeta`, `kernel`;
- **TWRP** (`recovery_ramdisk`, `recovery_vendor`, `recovery_vbmeta`);
- **eRecovery**, so **Internet Recovery is replaced** by Huawei's stock eRecovery
  (`erecovery_kernel`, `erecovery_ramdisk`, `erecovery_vendor`, `erecovery_vbmeta`);
- **the modem**: `modem_fw`, `modemnvm_update`, `modemnvm_cust` (Chinese radio settings);
- `isp_firmware`, `vector`, `sensorhub`, `fw_hifi`, `hisee_img`, `hisee_fs`, `eng_vendor`,
  `eng_system`, `cache`, `system`, `cust`, `vendor`, `odm`, `product`, `patch`;
- **userdata** (`USERDATA.APP` is in the package; whether HuRUpdater writes it is not confirmed, so
  step 6 makes sure the data is reset).

**This erases everything on the phone's internal storage**: your GSI, Altura OS and `/data/altura`,
the Altura kernel, apps, photos and files. Files on the microSD card stay, unless the card is set up
as internal (adopted) storage: its key is on the internal storage, so it becomes unreadable. Use a
card formatted as portable storage.

## Risks you take

- **No mobile signal, or fewer 4G bands.** The JKM-AL20 firmware is made for Chinese networks; the
  Y9 2019 global models (JKM-LX1/LX2/LX3) are built for other bands. Calls and mobile data on your SIM
  may stop working, partly or completely, and you may be left with no mobile signal.
- **A bad bootloader write cannot be fixed without opening the phone.** If writing `xloader` or
  `fastboot` fails (power loss, a flat battery, a corrupt file), the phone no longer starts and only
  the test point inside the phone can bring it back.
- **HuRUpdater on EMUI 9.1 is untested.** Reports for EMUI 9 phones are mixed. If it refuses, stop:
  do not force it.
- **IMEI.** The conversion writes `modemnvm_update` and `modemnvm_cust`, not `nvme`. If the IMEI is
  lost anyway, repairing it on a Kirin 710 needs paid service tools. The backup keeps your NV.
- **Going back to your current region needs your ORIGINAL oeminfo.** `y9-cn-backup.sh` copies
  oeminfo as it is now (already changed to JKM-AL20). Keep the copy of your original JKM-LX2 oeminfo
  that you made before changing it; without it, going back to the JKM-LX2 firmware is much harder.

## Steps

### 1. Read-only backup and check (phone in TWRP, USB)

    bash mobile/y9-cn-convert/y9-cn-backup.sh <new empty folder on the PC>

Continue only if it ends with exit code 0 and says
`oeminfo names JKM-AL20 with all/cn: ready for the conversion`. Exit code 3 means the backup is
complete but something is not ready (it lists the items marked `!!`). Keep the backup folder.

### 2. Download the firmware (PC, about 3.7 GB)

    bash mobile/y9-cn-convert/get-cn-firmware.sh <download folder>

It ends with the three files, all checked:

| HuRUpdater name | Official file |
|---|---|
| `update.zip` | `update_full_base.zip` |
| `update_all_hw.zip` | `update_full_cust_JKM-AL20_all_cn.zip` |
| `update_data_public.zip` | `update_full_preload_JKM-AL20_all_cn_R2.zip` |

This mapping is the one users reported for EMUI 9 three-part packages; HuRUpdater's own post only
describes EMUI 8 names. If the download stops, run the same command again: it resumes.

### 3. Get HuRUpdater 0.4

Download `HuRUpdater_0.4.zip` from its author's thread on XDA ("[Tool] [HuRUpdater] [0.4] [Flash
official firmware in recovery]", thread 3769279). It is not part of this kit.

### 4. Put the files on the microSD card

Copy `update.zip`, `update_all_hw.zip`, `update_data_public.zip` and `HuRUpdater_0.4.zip` into **one
folder on the microSD card** (internal storage is erased by the conversion, and TWRP may not be able
to read an Android 13/14 encrypted internal storage). Use an exFAT card with at least 8 GB free:
whether HuRUpdater unpacks the 2.9 GB package onto the card is not known.
Check the names: Windows can hide `.zip`, so `update.zip.zip` is a common mistake.
**Do not add a `recovery.img`** (users report that it breaks EMUI 9 updates).

### 5. Flash

1. Charge the battery to at least 50%, better full. Keep the phone on the charger.
2. In TWRP: Install, choose the microSD card, the folder, and `HuRUpdater_0.4.zip`. Flash only this
   zip; HuRUpdater finds the other three.
3. Do not touch the phone or unplug it until HuRUpdater says it is finished. It can take 15 to 30
   minutes.
4. If HuRUpdater says the firmware needs a factory reset, it is reported to put Huawei's stock
   recovery in place and start it: confirm the reset there.
5. If it stops with an error, **do not reboot or power off yet**. Save the log first (TWRP:
   Advanced > Copy Log, to the microSD card) and read it. If it had already started writing the
   partition table or the bootloaders, a reboot may leave the phone unable to start; if it stopped
   while checking the files, nothing was written and you can fix the problem and try again.

### 6. First start

- If the phone did not reset in step 5: start Huawei's stock recovery (unplug the USB cable, power
  off, then hold Volume Up + Power; with a cable connected the phone opens eRecovery instead) and
  choose **Wipe data / factory reset**. Data from Android 13/14 cannot be used by EMUI 9.1
  and the phone will not finish starting without this.
- The first start takes 10 to 15 minutes.
- Check Settings > About phone: the model and build `JKM-AL20 9.1.0.231(C00...)`, then the IMEI
  (`*#06#`) and mobile signal.

### 7. Afterwards

- TWRP is gone (stock recovery is back). The bootloader stays unlocked in the reports found. To put
  TWRP back, start fastboot (power off, hold Volume Down and connect the USB cable to the PC), then
  `fastboot flash recovery_ramdisk <backup folder>/recovery_ramdisk.img`. If fastboot answers
  "Command not allowed" and the screen shows FRP Lock, start the phone and turn on Developer
  options > OEM unlocking first.
- The NV and oeminfo copies are for repair tools or TWRP; fastboot generally cannot write those
  partitions.
- Internet Recovery is gone (stock eRecovery is back). Re-install it the way you installed it before.
- Huawei is reported to offer newer builds for this model (9.1.0.240, then HarmonyOS 2). This kit
  does not cover them; an official update replaces TWRP and eRecovery again.

## If something goes wrong

- **Stuck on the boot logo:** stock recovery > Wipe data / factory reset. If that does not help,
  eRecovery (Volume Up + Power with the USB cable connected) may be able to download firmware for
  your oeminfo from Huawei's server over Wi-Fi. It may install the newest build for this model
  (possibly HarmonyOS 2), or fail; it erases the phone. If the update stopped before the eRecovery
  images were written, eRecovery is still your Internet Recovery.
- **No mobile signal:** the radio firmware does not support your network. The only way back is your
  original oeminfo plus your region's firmware.
- **No fastboot, no logo, nothing:** the bootloader write failed. Only the test-point method with a
  board firmware can help; it needs opening the phone.
