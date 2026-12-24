# Altura OS installer (our own; replaces Calamares since Altura OS 1.1)

Two halves, one Python package (`src/altura_installer/`, installed to `/usr/lib/altura-installer`):

| Program | Runs as | What it does |
|---|---|---|
| `/usr/bin/altura-installer` | the live user | the "Install Altura OS" window (GTK 4 + libadwaita, `altura_installer.ui`) |
| `/usr/libexec/altura/altura-install-helper` | root, through `pkexec` | `--probe` (disks as JSON), `--install PLANFILE` (does the work) |
| `/usr/sbin/altura-autoinstall` | root | non-interactive install (`--plan FILE --yes`), and the automated test install (`--from-cmdline`) |

Other files: polkit action `org.altura.installer.install` (`/usr/share/polkit-1/actions/org.altura.installer.policy`,
`allow_active=yes` so the live user is not asked for a password), desktop entry
`/usr/share/applications/altura-installer.desktop` ("Install Altura OS"),
`altura-autoinstall.service` (inert unless the kernel command line has `altura.autoinstall=1`).
All of them are deleted from the installed system by the installer itself.

`make install DESTDIR=<root>` installs everything; `make check` runs the unit tests
(`tests/altura/test_installer*.py`, no root, no disks). Runtime packages: `deps.txt`.

## Interface between the window and the helper

`plan.py` and `probe.py` use the standard library only, so both halves import them.

**Probe** – `altura-install-helper --probe` prints one JSON object:

```json
{"firmware": "uefi", "secure_boot": false, "live_device": "/dev/sdb", "ram_bytes": 8268701696,
 "min_disk_bytes": 31138512896,
 "disks": [{"path": "/dev/sda", "model": "Example SSD 256", "size_bytes": 256060514304,
   "removable": false, "is_live_medium": false, "partition_table": "gpt", "transport": "sata",
   "whole_disk_fstype": null, "mountpoints": [],
   "partitions": [{"path": "/dev/sda1", "number": 1, "start_bytes": 1048576, "size_bytes": 104857600,
     "fstype": "vfat", "label": "SYSTEM", "parttype": "c12a7328-...", "is_esp": true,
     "os": "Windows Boot Manager", "mountpoints": []}],
   "free_regions": [{"start_bytes": 193271431168, "size_bytes": 64425558016}]}]}
```

`secure_boot` is `true`/`false`/`null` (unknown) from the `SecureBoot-*` EFI variable; the window
must tell the user to switch it off (our kernel is not signed). Free regions are 1 MiB aligned and at
least 16 MiB; a region inside an msdos extended partition has `"logical": true`. Helpers for the
window: `usable_disks()`, `usable_free_regions()`, `usable_partitions()`, `human_size()`.
Sources: `lsblk -J -b`, `sfdisk --json` (free space is computed from it), `blkid -p` (when udev has no
data), `os-prober`, `findmnt /run/live/medium` (the live medium's whole disk is never offered),
`/sys/firmware/efi`, `/proc/meminfo`.

**Plan** – written by the window with `write_plan_file(plan)` (mode 0600; it holds the password):

```json
{"version": 1, "mode": "erase", "disk": "/dev/sda", "locale": "en_US.UTF-8",
 "keyboard": {"layout": "us", "variant": ""}, "timezone": "Asia/Dhaka",
 "user": {"full_name": "...", "username": "...", "password": "...", "autologin": false},
 "hostname": "altura-pc", "swap": "file"}
```

plus `"partition": "/dev/sda5"` (mode `partition`) or `"free_region_start_bytes": N` (mode
`free_space`). `validate_plan()` returns a list of problems (empty = fine); `validate_username()`,
`validate_hostname()`, `validate_password()` … give one sentence per field for the form. Reserved
user names: `root`, `altura` (the live user) and Debian's system accounts.

**Install** – `pkexec /usr/libexec/altura/altura-install-helper --install PLANFILE [--confirm-stdin]`
reads the plan file and then deletes it. The file must be a regular file (not a symbolic link or a
FIFO) that only its owner can read. Through pkexec it must also belong to the user who ran pkexec
(`PKEXEC_UID`) and sit directly in `/tmp` or `/run/user/<uid>`. A file that fails these checks is
refused and NOT deleted. Through pkexec the test-only options listed at the end are refused (exit
status 2), so a made-up `--probe-file` cannot skip the disk checks. With `--confirm-stdin`, after
the fresh disk check and before anything on the disk changes, the helper prints
`{"step": "confirm", ...}` and waits for one line on stdin. `go` goes on. `cancel`, anything else
or end of input stops with the error "The installation was cancelled. Nothing on your disks was
changed." This is how the window's Cancel button works: the window runs as the live user and
cannot signal the root helper. If the progress reader goes away (the window crashed), the helper
logs it and finishes the installation, because stopping mid-copy would leave a half-written disk.
It prints one JSON line per progress update:
`{"step": "partition"|"format"|"copy"|"configure"|"bootloader"|"cleanup"|"done", "fraction": 0.0-1.0, "message": "..."}`
(`fraction` is the progress of the whole installation, it only grows), or on failure
`{"step": "error", "message": "...", "log": "/var/log/altura-installer.log"}`. Exit status 0 only on
success. `--dry-run` prints the command list instead and changes nothing.

## What the installation does

1. **Checks** (against a fresh probe): valid plan; the disk is a whole disk that exists; it is not the
   live medium; none of its partitions is mounted (except our target) or used as swap; the region /
   partition is at least 29 GiB.
2. **partition** – `erase`: `wipefs -a`, then `sfdisk`: UEFI → new GPT, ESP 512 MiB (FAT32 "EFI") +
   root ext4 (rest); BIOS → new msdos (MBR) table with one primary root partition marked active,
   as Debian's installer and Altura OS 1.0 do (some legacy BIOS/CSM firmware does not start GPT
   disks); only BIOS disks of 2 TiB or more get GPT with a 1 MiB "BIOS boot" partition. `free_space`: `sfdisk --append` inside
   the chosen region, 1 MiB aligned: an ESP only if UEFI and the disk has none (an existing ESP, e.g.
   Windows', is reused and not formatted), a 1 MiB BIOS boot partition if BIOS on GPT without one,
   then root; on msdos a primary (or logical) partition. `partition`: only the chosen partition's
   type code changes and it is reformatted (refused for the ESP, extended or too small partitions;
   UEFI needs an ESP on that disk, BIOS+GPT a BIOS boot partition). Other partitions are never
   touched. Then `udevadm settle`, `partx -u/-a`; the new partitions are found again by their start
   offset in `sfdisk --json`.
3. **format** – `mkfs.ext4 -F -L altura`, `mkfs.vfat -F 32 -n EFI` (new ESP only).
4. **copy** – mounts root at `/mnt/altura-target` (ESP at `boot/efi`) and unpacks the live system
   image `/run/live/medium/live/filesystem.squashfs` with `unsquashfs -percentage` (progress from its
   percentage); without that file, `rsync -aHAXx` from `/run/live/rootfs/filesystem.squashfs/`.
5. **configure** (chroot with `/dev /dev/pts /proc /sys /run` and efivars bound, `policy-rc.d` so no
   service starts): `fstab` by UUID (root `errors=remount-ro`, ESP `umask=0077`), swap file
   (min(RAM, 4 GiB)) when chosen, host name + `/etc/hosts`, `locale-gen` + `/etc/default/locale`,
   `/etc/default/keyboard` + `setupcon --save-only` + `XKB_DEFAULT_LAYOUT` for labwc, time zone,
   removes the live user `altura`, creates the user (`useradd`, groups that exist out of sudo, netdev,
   audio, video, render, input, plugdev, bluetooth, lpadmin, users; password through `chpasswd` on
   stdin, never logged), locks root, greetd login screen (automatic login of the user only if
   chosen), purges live-boot / live-tools, deletes the live-only files (password-less
   sudo and polkit rule, live greetd config, the installer itself), new machine-id, new SSH host keys
   (if sshd is installed), `update-initramfs -c` for every kernel (the image has no initrd).
6. **bootloader** – installs `grub-efi-amd64` or `grub-pc` offline from
   `/usr/share/altura/installer/debs`, writes the boot menu settings (below), `grub-install
   --target=x86_64-efi --efi-directory=/boot/efi --bootloader-id=altura` (+ a copy to
   `EFI/BOOT/BOOTX64.EFI` only if that file does not exist yet, so Windows' copy is never replaced) or
   `grub-install --target=i386-pc <disk>`, then `update-grub` (os-prober on: Windows is listed). The
   generated `grub.cfg` is checked: 5-second visible menu, and `root=UUID=` in this system's own
   entries (the `10_linux` block). Entries that os-prober adds for another Linux are not checked:
   they may use `root=/dev/sdXN` or an LVM path.
7. **cleanup** – log copied to `/var/log/altura-installer.log` in the new system, `sync`,
   `umount -R` (lazy as a fallback). On any error: the same unmounting, then the error line.

## Boot menu (user report: "the GRUB menu does not appear")

The installed system gets `/etc/default/grub.d/zz-altura-installer.cfg`, which grub-mkconfig sources
after `/etc/default/grub` and every other drop-in (glob order), so nothing can override it:
`GRUB_TIMEOUT=5`, `GRUB_TIMEOUT_STYLE=menu`, `GRUB_RECORDFAIL_TIMEOUT=5`,
`GRUB_DISABLE_OS_PROBER=false`, `GRUB_DISTRIBUTOR="Altura OS"`,
`GRUB_CMDLINE_LINUX_DEFAULT="quiet splash"`, `GRUB_THEME=/usr/share/grub/themes/altura/theme.txt`,
`GRUB_GFXMODE=auto,1024x768,800x600` (the same values as the image's
`/etc/default/grub.d/altura.cfg`), `GRUB_GFXPAYLOAD_LINUX=keep`, and `unset GRUB_HIDDEN_TIMEOUT
GRUB_HIDDEN_TIMEOUT_QUIET GRUB_FORCE_HIDDEN_MENU`. Settings in other files that would hide the menu
are logged.

What we found about 1.0: the image's own drop-in (`altura.cfg`) and Debian's `00_header` (trixie
grub 2.12, `quick_boot=0`) give a visible 5-second menu, and no 1.0 file sets a hidden style. The 1.0
installer (Calamares grubcfg/bootloader modules) was never run end to end, so we could not see what
it actually wrote; Debian's `/etc/default/grub` also set `GRUB_DISABLE_OS_PROBER=true` (so Windows
was not listed). 1.1 sets every value itself and checks the generated `grub.cfg`; the automated test
takes screenshots of the menu.

## Tests

- `tests/altura/test_installer_backend.py`: plan validation, probe parsing (a Windows PC with ESP,
  MSR, NTFS, recovery and 60 GiB free), layouts for each mode × firmware, safety refusals, fstab /
  GRUB / greetd / keyboard files, dry-run command lists, automated-test helpers, `make install`.
- `scripts/altura/installtest.py`: QEMU install of a real ISO onto a blank 40 GB disk
  (`altura.autoinstall=1`), then boots the installed disk alone, screenshots the boot menu every
  0.5 s and waits for the installed system's boot test markers. `--payload altura/installer` injects
  this package into ISOs that do not have it yet (1.0). Runs: `uefi`, `bios` (erase), `uefi-dual`,
  `bios-dual` (the disk first gets a Windows-like layout with 34 GiB free; mode `free_space`; checks
  that the other partitions and the existing `EFI/BOOT/BOOTX64.EFI` are untouched). Kernel arguments
  of the automated install: `altura.autoinstall=1`, optional `altura.autoinstall.mode=erase|free_space`
  and `altura.autoinstall.disk=/dev/...`, `altura.autoinstall.nopoweroff`. BIOS runs use QEMU's
  standard VGA: with virtio-vga, GRUB for BIOS froze right after the countdown (QEMU only).
- Loop-device test (manual, as root): `altura-install-helper --install plan.json --include-loop
  --firmware bios --source-squashfs live/filesystem.squashfs --target DIR` on a `losetup -P` image.
  `--esp-mode mtools` (copies the ESP with mtools instead of mounting it) exists for hosts without
  a FAT driver, but grub-install refuses an unmounted ESP, so UEFI installs are tested in QEMU.

Test-only options of both programs: `--probe-file`, `--source-squashfs`, `--source-dir`,
`--firmware`, `--include-loop`, `--esp-mode`, `--efivars`, `--target`, `--log`, `--test-mode` (adds
`altura.boottest=1 console=ttyS0,115200 console=tty0` to the installed kernel command line and
creates `/etc/altura/boottest`), `--keep-plan`.

**Not verified:** no installation has been run on a real PC. See the 1.1 release notes for what
was run in QEMU and on loop devices.
