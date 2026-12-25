# Reporting results of Altura OS Mobile 1.0

Nobody has run this build on a phone, so every report helps, including "nothing happened".
Fill in [REPORT-TEMPLATE.txt](REPORT-TEMPLATE.txt) and open an issue in this repository with
it (title: `Altura OS Mobile Y9 1.0: step N`). Attach the files listed below.

## What to send, by step

| step | send |
|---|---|
| 0 facts | `altura-y9-facts-<UTC>.txt` from `bash altura-y9-pc.sh facts` |
| 1 kernel-only test | what the screen showed and for how long; whether a USB network appeared on the PC; the folder `<sd>/altura/logs/` from the microSD card; if nothing was written there, the pstore files (below) |
| 2 install and first boot | the installer's messages in TWRP (TWRP > Advanced > Copy Log, then `/sdcard/recovery.log`; remove the initial-password line first if it is in it); how far it got: logs written → USB ssh → screen output → touch; the logs tarball (`bash altura-y9-pc.sh logs` from TWRP) or, if ssh works, the report tarball (`sudo /usr/libexec/altura-y9/report`) |
| 3 switch | which way, which method (bootctl, zip, fastboot), what happened |
| 4 remove | the zip's messages, what is left in `/data/altura` |

If the phone shows a screen you do not expect (a stock eRecovery menu, an error), take a photo
first. On a stock eRecovery screen choose nothing: hold Power to turn the phone off, then hold
Volume Down and plug in USB for fastboot.

## Where the logs are

- `/data/altura/logs/boot-NNNN/` (or `<sd>/altura/logs/boot-NNNN/` with a microSD store):
  `initramfs.log`, `cmdline.txt`, `blockdevs.txt`, `mounts.txt`, `ro.txt`, `misc-bcb.txt`,
  `summary.txt`, `pstore-prev/`, and from Linux `journal.txt` and `dmesg.txt`. NNNN counts boots.
- In rescue mode: `telnet 172.16.42.1`, then `cat /altura/run/init.log`.
- Kernel log of a boot that crashed (pstore): in TWRP run
  `mount -t pstore pstore /sys/fs/pstore` and copy the `console-ramoops*` files.

## Redact before you send

The startup code and the `facts` command already replace the values of command-line keys that
look like serial numbers, IMEI, MAC addresses, board IDs or NV data with `<redacted>`. Still check
every file before you post it:

- search for your phone's serial number (Settings > About phone, or `adb devices`), IMEI and
  MAC addresses and replace them with `<redacted>`;
- remove the initial password (`config/initial-password*` is never in the logs, but check
  anything you copied by hand);
- remove Wi-Fi network names and IP addresses you do not want to share;
- never post `oeminfo`, `nvme` or modem partition dumps (Altura never reads them for reports).

Photos of the screen are welcome; crop out anything personal.
