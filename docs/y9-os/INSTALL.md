# Install Altura OS Mobile 1.0 on the Huawei Y9 2019 (JKM)

> **Not tested on any phone.** Built and tested only in QEMU virtual machines on GitHub Actions;
> nobody has booted it on a Huawei Y9 2019. It is an experimental pre-release. Read this page to
> the end before you change anything.

Altura OS Mobile replaces only the phone's `kernel` partition (with a verified full backup first)
and adds files in `/data/altura/`. It does not wipe, format or repartition anything. Your
Android system (for example an Experience UI GSI) stays installed and comes back when you put
the Android kernel back.

**Read this sentence twice:** Linux mounts the data partition read-write at each Altura boot, so
filesystem metadata is written. Android's own files are not opened. These layers guard against
accidents and bugs. The Android container is privileged, so they are not a barrier against a
determined attacker running as root.

Contents:

1. [What you need](#what-you-need)
2. [Never do this](#never-do-this)
3. [Step 0: facts](#step-0-facts)
4. [Internet Recovery first](#internet-recovery-first)
5. [Back up the kernel and copy the backup to your PC](#back-up-the-kernel-and-copy-the-backup-to-your-pc)
6. [Known-good kernels](#known-good-kernels)
7. [Check the download](#check-the-download)
8. [Staged first use](#staged-first-use) (do the steps in this order)
9. [Install with the zip (step 2)](#install-with-the-zip-step-2)
10. [After the first boot](#after-the-first-boot)
11. [A pending recovery wipe](#a-pending-recovery-wipe)
12. [How to go back to Android](#how-to-go-back-to-android)

## What you need

- A Huawei Y9 2019 (JKM, for example JKM-LX2) on EMUI 9.1 firmware (vendor), with an
  unlocked bootloader. Android 13/14 GSIs (for example our Experience UI builds) are fine:
  Altura does not touch the system partition, whatever size it has.
- ExperienceTWRP (release `twrp-jkm-lx2`) in `recovery_ramdisk`, or another TWRP.
- **Internet Recovery in eRecovery** (release `jkm-lx2-internet-recovery`). The installer
  refuses without it; see [Internet Recovery first](#internet-recovery-first).
- Battery at **50 % or more**. The installer refuses below 50 %.
- Free space on `/data`: 6 GiB for the system image, 2 GiB for the home image (only when there
  is none yet) and 4 GiB spare.
- A PC with `adb` and `fastboot` (Android platform-tools). It is needed for the mandatory copy of
  the kernel backup and for the staged step 1.
- A microSD card (any of exFAT, FAT32, ext4) for the staged step 1.

## Never do this

- Never flash, erase or write these partitions: xloader, fastboot, dts, dto, oeminfo, nvme,
  modemnvm* (any partition starting with modemnvm), modem* (any partition starting with modem), secure_storage, vbmeta*, system,
  vendor, odm, product, cust, cache, recovery_ramdisk, recovery_vendor, erecovery_* (except
  the one Internet Recovery step below, which is that project's own instruction), and never
  write userdata as a block device. They can brick the phone, lose your IMEI or wipe your data.
- Never use `fastboot erase`, `fastboot format`, `fastboot oem` or `fastboot flashing`.
- Never repartition or resize `kernel`. The image fits as it is (it is at most
  25,165,824 bytes, the size of the `kernel` partition).
- Never choose "wipe data", "factory reset" or "download latest version" on a stock eRecovery
  screen. **If a stock eRecovery screen appears, choose nothing. Hold Power to turn the phone
  off, then hold Volume Down and plug in USB for fastboot.**
- Never enter recovery while a data wipe is pending (see
  [A pending recovery wipe](#a-pending-recovery-wipe)).

## Step 0: facts

Run the read-only `facts` command of the PC script with the phone in Android (USB debugging) or
in TWRP, connected by USB:

    bash altura-y9-pc.sh facts

It changes nothing on the phone. It writes `altura-y9-facts-<UTC>.txt` with the kernel command
line (serial numbers and similar values redacted), `uname -r`, mounts, free space, the partition
list, the sha256 of the kernel partition, the names of your recovery and eRecovery images, the
first 32 printable bytes of `misc`, and the vendor fstab. Send it as described in
[REPORTING.md](REPORTING.md).

What to do with the result:

- **eRecovery is not Internet Recovery** (for example `stock` or `unknown`): install Internet
  Recovery first (next section). Do not go on before that.
- **A pending wipe in misc** (`boot-recovery` with `--wipe_data`): **stop.** Do not enter
  recovery and do not install. Report it; see [A pending recovery wipe](#a-pending-recovery-wipe).
- **The kernel kind is `unknown`**: your current kernel is not in the
  [known-good list](#known-good-kernels). That is allowed, but the backup is then the only way
  back, so the PC copy matters even more.

## Internet Recovery first

The installer reads the first bytes of `erecovery_ramdisk` (read only) and refuses unless they
are one of the released Internet Recovery images. Stock eRecovery offers "download latest
version" and "wipe data", and the kernel's boot-failure policies include data deletion, so
Altura needs Internet Recovery as the safety net (its TWRP can run
`/data/altura/to-android.zip`).

Every released Internet Recovery image is accepted. They are the six builds that were published
under the release tag `jkm-lx2-internet-recovery` (sha256 of the first N bytes of
`erecovery_ramdisk`, N = the image size):

| published (UTC) | N (bytes) | sha256 |
|---|---|---|
| 2026-12-16 16:34 | 24,168,448 | d3dba9e9cd88e27e360dd8b2f8560976c36722a79b305fa9fdab54e72e500647 |
| 2026-12-18 16:01 | 24,172,544 | f719868ab63a08103b3c8f74a2500758eb27519003660df7f74b6ef5c4df2551 |
| 2026-12-18 16:48 | 24,393,728 | 07b7c660f3d72003383c77b148e226ab6c542c299afd4418d86fedab415040ad |
| 2026-12-18 19:15 | 24,399,872 | 4c83d6348983b3da95a9da76f3fc840f9c4e66bfe2c92d28b63630f0f6cb43e6 |
| 2026-12-18 20:37 | 24,408,064 | 89342ac79736bc846eeb524b6a99f52b203b440e40a91787afacd691446342f9 |
| 2026-12-20 19:37 | 24,436,736 | c57b8214ece1094e881b149a37edbc201c962429ca50be34999348188e5567b2 (the current download) |

An image you re-made yourself (for example with a different logo) has another sha256 and is not
recognised: flash the released image instead.

**How to install Internet Recovery** (from its own release notes,
[docs/releases/jkm-lx2-internet-recovery.md](../releases/jkm-lx2-internet-recovery.md),
sections 1 and 2; read them first):

1. Download `InternetRecovery-jkm-lx2.img` and `SHA256SUMS` from the pre-release
   `jkm-lx2-internet-recovery` of this repository. Check them on the PC:
   `sha256sum -c SHA256SUMS` (the image line must say OK).
2. Back up your current `erecovery_ramdisk` (in ExperienceTWRP: Backup > Micro SD card > tick
   eRecovery Ramdisk > swipe) and copy the backup to your PC.
3. Start fastboot mode: power off, hold Volume Down and plug in USB (or `adb reboot bootloader`).
4. Flash only that partition, only with that file:

       fastboot flash erecovery_ramdisk InternetRecovery-jkm-lx2.img

5. `fastboot reboot`. Then run `facts` again: it must name eRecovery `internet-recovery`.

## Back up the kernel and copy the backup to your PC

The installer makes full 25,165,824-byte backups of the `kernel` partition itself (in
`/data/altura/backup/`, as `/data/altura/kernels/android.img`, and on the microSD card in
`Download/ExperienceUpdates/` when one is mounted). It never overwrites a backup.

**Mandatory before the first Altura boot: copy the kernel backup to your PC.** If the data
partition ever becomes unreadable, a backup that lives only on the phone is lost with it.

- With the PC script (TWRP running, phone on USB): the backup is pulled to the PC by
  `altura-y9-pc.sh install`; for the staged step 1 use `adb pull` as below.
- From the TWRP terminal (or `adb shell` in TWRP), reading only:

      dd if=/dev/block/bootdevice/by-name/kernel of=/external_sd/kernel-backup.img
      sha256sum /external_sd/kernel-backup.img

  (the by-name link may be `kernel_a`; the microSD card may be mounted as `/external_sd` or
  `/sdcard1` in TWRP). Then on the PC: `adb pull /external_sd/kernel-backup.img` and compare
  the sha256. The file is exactly 25,165,824 bytes.
- After an install: `adb pull /data/altura/kernels/android.img` and
  `adb pull /data/altura/kernels/android.img.sha256`.

## Known-good kernels

The installer and `bootctl` recognise these kernels by the sha256 of the first N bytes of the
`kernel` partition. For every kind except `stock`, N is the boot-image length from its own
header. Whatever the kind, the backup is always the full partition and is restored whole.

| kind | sha256 | bytes hashed |
|---|---|---|
| stock (EMUI 9.1 JKM-LX2) | 67af454fe8402a9bed93adde38a8e60cdfda3020170cb2121655e8449f55bac7 | 25,165,824 (whole partition) |
| iceows-pm (Iceows Kirin 710, permissive) | 9179d72694d314530bfe73adeac4cfecfe0f578d90fa73fb931d1369ef1feccb | header length |
| iceows (Iceows Kirin 710, enforcing) | 06b102be7b3a0fa9458e566d0239e1368f53acdaaa94747ea3338503374b9238 | header length |
| altura-1.0 (Altura Kernel for Huawei Y9 2019 1.0, the released file) | 3dca29b2d7c08d68c70c5943b52afd80613dec4fd09c598128f55188e1924a56 | header length (13,094,912) |
| altura-os (this release) | see `SHA256SUMS` of the release and `/data/altura/kernels/altura.img.sha256` | header length |

Any of the first four lets Android boot again (with the GSI you used it with). Your own backup
is always the best choice.

How to recognise the running kernel: `uname -r` prints `4.9.148-altura-os` for Altura OS
Mobile (in Altura over ssh, or in the rescue shell). Android with Altura Kernel 1.0 prints
`4.9.148-altura`.

## Check the download

Put every file of the release in one folder on the PC and run:

    sha256sum -c SHA256SUMS

Every line must say OK. Copy to the microSD card (or the phone's internal storage) the install
zip and **all** `AlturaOS-Mobile-Y9-1.0-rootfs-partK.zip` files, in the same folder.

## Staged first use

Do these steps in order. You decide after each step whether to go on. Report each step
([REPORTING.md](REPORTING.md)).

0. **Facts.** Run `altura-y9-pc.sh facts` from Android or TWRP and send the redacted file. If it
   shows stock eRecovery, install Internet Recovery first. If it shows a pending wipe in misc,
   stop and report.
1. **Kernel-only test, no install, userdata untouched.**
   - Create a folder `altura` on the microSD card (any of exFAT, FAT32, ext4). Leave it empty.
   - Back up the kernel partition and copy the backup to the PC (see above).
   - `fastboot flash kernel AlturaOS-Mobile-Y9-1.0-kernel.img`, then `fastboot reboot`.
   - Expected: after about 1 minute, rescue mode. A PC sees a USB network (usb0) with the phone
     at 172.16.42.1, and `<sd>/altura/logs/boot-0001/` exists. userdata is never mounted in
     this step.
   - After 15 minutes (or `reboot bootloader` typed in the telnet shell:
     `telnet 172.16.42.1`) the phone is in fastboot mode. Restore your kernel:
     `fastboot flash kernel kernel-backup.img`, then `fastboot reboot`.
   - If nothing appears at all, hold Power until the phone is off, then hold Volume Down and
     plug in USB for fastboot, and restore the kernel the same way.
2. **Full install with the zip; boot.** First rename `<sd>/altura` (for example to
   `altura-test1`): while a microSD card has an `altura` folder, the phone uses it and never
   looks at the data partition. (Zero-risk variant: put the system on the microSD card
   instead, see [Install on the microSD card](#install-on-the-microsd-card-manual).)
   Milestones to report: logs written → USB ssh → screen output → touch.
3. **Switch to Android and back** ([SWITCH.md](SWITCH.md)).
4. **Remove** ([REMOVE.md](REMOVE.md)).

## Install with the zip (step 2)

1. Boot TWRP (Power + Volume Up without USB; or `adb reboot recovery` from Android).
2. TWRP > Install > select `AlturaOS-Mobile-Y9-1.0-install.zip` (the part zips must be in the
   same folder) > swipe.
3. The installer checks, before it writes anything: the device (JKM, VNDK 28), the `kernel`
   partition (named exactly `kernel` or `kernel_a`, exactly 25,165,824 bytes), Internet Recovery
   in eRecovery, battery ≥ 50 %, `/data` mounted (f2fs or ext4) with enough free space, and
   the current kernel. Any failure stops it with nothing written.
4. It backs up the kernel partition (verified), copies the system and home images piece by
   piece into `/data/altura/` (each piece and the whole file checked by sha256), writes the
   restore kit, and writes the `kernel` partition last (read back and compared; on a mismatch it
   writes once more, then restores your backup and stops).
5. **Write down the initial password.** The installer shows a random 10-character password for
   the user `altura` and stores it in `/data/altura/config/initial-password` (only root can read
   it; after first use it is renamed `initial-password.applied`, so you can still read it from
   TWRP). The image itself ships with a locked password.
6. **Copy the kernel backup to your PC now** (`adb pull /data/altura/kernels/android.img` and its
   `.sha256`). This is mandatory before the first boot.
7. TWRP > Reboot > System. The first boot can take several minutes.

The installer never reboots by itself, never formats or wipes anything, and writes only the
`kernel` partition and files in `/data/altura/` (plus backup files in
`<sd>/Download/ExperienceUpdates/`).

### PC route

Instead of the zip, with TWRP running and the phone on USB:

    bash altura-y9-pc.sh install <folder-with-the-zips> [--ssh-key ~/.ssh/id_ed25519.pub]

It does the same checks, pulls the kernel backup to the PC, stores it on the phone, pushes and
verifies the pieces, optionally installs your ssh public key, and writes the kernel last.

### Install on the microSD card (manual)

A microSD card with an `altura/` folder that holds `rootfs.img` (exFAT or ext4; FAT32 cannot
hold the 6 GiB file) is a full store: the data partition is then never mounted. Unzip the
pieces `altura/rootfs.img.000 ...` from the part zips and join them in order into
`<sd>/altura/rootfs.img` (`cat rootfs.img.0* > rootfs.img` on a PC), and copy `home.img` from
the install zip pieces the same way. Then flash the kernel with fastboot as in step 1. Check the
joined file against `altura/build.json` in the install zip.

## After the first boot

- The screen shows Altura's phone layout (on the phone's own display stack this is untested;
  phosh starts instead after three crashes). There is no lock screen in 1.0.
- USB network: the phone is 172.16.42.1. `ssh altura@172.16.42.1` with the initial password
  (or your ssh key). ssh listens only on the USB network; root login is off.
- **Rescue mode** has an unauthenticated root telnet shell on the USB network only
  (`telnet 172.16.42.1`). It is a rescue-only feature; nothing else listens there. Rescue mode
  ends in fastboot mode after 15 minutes without a telnet session.
- Logs: `/data/altura/logs/boot-NNNN/` (at most 10 boots and 64 MiB; none when less than 2 GiB
  is free). From TWRP: `bash altura-y9-pc.sh logs`.
- Restart into Android: the power menu → "Restart into Android".
- A boot counts as good once the session has stayed up for 90 s (in safe mode: once the system
  is up). After one failed boot the next boot is a safe boot (no session, no container); after
  three failed boots in a row the phone goes to rescue mode. Rescue mode does not reset the
  counter, so every later boot is rescue mode too until you set it back to 0: in TWRP,
  `adb shell "echo 0 > /data/altura/state/boot-count"` (or edit that file in TWRP's File
  Manager), or in the rescue telnet shell, `echo 0 > <store>/altura/state/boot-count` (the
  telnet greeting shows where the store is mounted).
- Settings for the next boot, as files in `/data/altura/config/` (from TWRP or ssh): `mode`
  (`normal`, `safe` or `rescue`), `session` (`altura` or `phosh`), `usb` (`ncm`, `rndis` or
  `off`), `rescue-timeout` (seconds, 60 to 86400).

## Android's files stay encrypted

Android encrypts its files on the data partition, and 1.0 does not change that. Altura OS Mobile
uses only its own `/data/altura` folder and cannot read Android's photos or downloads. To move
files between the two systems, copy them to the microSD card in Android; Altura reads the card.

There is **no zip that turns off Android's encryption** in this release, on purpose: on this
phone the setting is in a read-only, verified vendor file, and our Android system images are
read-only, so a TWRP zip cannot change it ([docs/y9-dfe/README.md](../y9-dfe/README.md) has the
details and a prepared, unused overlay for a possible future build). Such a build would need
**Format Data in TWRP, which erases everything on the internal storage** (back up first,
including `/data/altura` and your kernel backups), and going back would need Format Data again.
Without encryption anyone holding the phone can read its files, and TWRP would carry out a
pending recovery wipe (next section). Nothing in this release does any of this.

## A pending recovery wipe

Android (or anything else) can leave a command in the `misc` partition that tells the recovery
to wipe the data partition at its next start (`boot-recovery` with `--wipe_data`). TWRP obeys
it when your data is not encrypted. Internet Recovery does not clear it.

- Altura reads `misc` at every boot (read only). When a wipe is pending, the rescue message and
  a banner in Altura say so, and Altura refuses to restart into recovery.
- **Never enter recovery while a wipe is pending.** Do not press Power + Volume Up.
- To clear it, in Altura (ssh as `altura`, then root):

      sudo /usr/libexec/altura-y9/clear-bcb --yes

  It acts only when the first 32 bytes of `misc` are `boot-recovery` and a wipe command
  follows; it zeroes the command, status and recovery fields (the first 832 bytes) and reads them
  back. Anything else is refused and nothing is written. It never runs automatically.
- Report it either way: it means something asked for a wipe.

## How to go back to Android

All of these restore the Android kernel; your Android data and system were never touched.

- **In Altura:** power menu → "Restart into Android" (`bootctl android`: verifies the
  backup, writes it, reads it back, restarts).
- **TWRP without a PC or microSD card:** TWRP > Install > `/data/altura/to-android.zip` >
  swipe > Reboot. The restore kit (`to-android.zip`, `RESTORE.txt`, the kernel backups) is
  kept in `/data/altura/`.
- **PC with fastboot:** `fastboot flash kernel kernel-backup.img` (your PC copy), then
  `fastboot reboot`.
- **Internet Recovery:** start it (Power + Volume Up with USB connected, unverified on this
  phone) and use its TWRP to install `/data/altura/to-android.zip`. Its Repair kernel writes the
  stock EMUI 9.1 kernel, which may not be the kernel your GSI needs; prefer to-android.zip.

More: [SWITCH.md](SWITCH.md) (switching both ways), [REMOVE.md](REMOVE.md) (removal).
