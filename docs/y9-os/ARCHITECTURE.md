# Altura OS Mobile 1.0 (Huawei Y9 2019): architecture

> **Not tested on any phone.** This is the design the 1.0 build implements. Everything marked
> UNVERIFIED is unknown until someone runs it on a phone. Built and tested only in QEMU.

This page is sections 2 (architecture decisions) and 4 (interfaces and contracts) of the 1.0
design. `F<n>` refers to the facts below; `L<n>` to the safety layers in D10; `S<n>` to the QEMU
startup-code scenarios; `P<n>` to the 4.9 QEMU kernel proofs. Owners in the design (K kernel,
I startup code, R root file system, S shell, N installer, V verification) name the part of the
build, not people.

## 1. Facts this design relies on

| # | Fact |
|---|---|
| F1 | Normal boot loads only the `kernel` partition. There is no boot or ramdisk partition. The system is system-as-root. The bootloader appends `skip_initramfs root=PARTUUID=... init=/init` (seen on the P30 Lite, Kirin 710; JKM UNVERIFIED). eRecovery boots carry `enter_recovery=1 enter_erecovery=1`. |
| F2 | In the pinned tree, `skip_initramfs` discards the built-in initramfs too. Without `skip_initramfs` the built-in cpio is unpacked AND an external initrd on top. |
| F3 | Recovery mode = `kernel` partition kernel + `recovery_ramdisk` (+ recovery_vendor) with NO skip_initramfs. Otherwise the stock kernel could not boot the stock recovery. |
| F4 | eRecovery = `erecovery_kernel` + `erecovery_ramdisk`. That is separate and must stay untouched. It holds Internet Recovery (ExperienceTWRP + inetrec) only if the owner flashed it; stock eRecovery offers "download latest version" and "wipe data". |
| F5 | `kernel_a` is 25,165,824 B. Kernel 1.0 (released) is 13,094,912 B, sha256 3dca29b2d7c08d68c70c5943b52afd80613dec4fd09c598128f55188e1924a56 (3402f13a... in the 1.0 notes is a LOCAL build, not the released file). The Halium-option build is Image.gz 13,458,484 B. |
| F6 | Three Halium options break this tree: CGROUP_PIDS, NETLABEL, NETFILTER_XT_MATCH_OWNER. Schedtune stays on. |
| F7 | userdata is f2fs with FBE v1 (`fileencryption=aes-256-xts:aes-256-cts`, `reservedsize=20M`). The top level of /data has no policy, so a plain `/data/altura` folder works. |
| F8 | `/dev/console` cannot be opened (the bootloader says `console=ttyS0`, which does not exist). PID 1 must not open it. |
| F9 | BFM boot timeout fires only if `/eng` exists; otherwise BFM sets boot success after its 10-minute timer. Android itself signals success earlier through `/dev/hw_bfm` (ioctl BFMR_SET_BOOT_STAGE 0x40044207, value 0x7FFFFFFF). |
| F10 | pstore/ramoops is at 0x2e200000 (1 MiB) in the DT; PSTORE_RAM and CONSOLE are on. |
| F11 | The USB device controller is `ff100000.dwc3`. configfs NCM and RNDIS are built in. |
| F12 | Droidian snapshot 101.20261023 (http://releases.droidian.org/snapshots/101.20261023, suite rolling, main contrib non-free) is a full distribution signed by F5E431F127AFEA50AB6C37037AC7CFDDA43098E0 (expires 2029-04-07, no Valid-Until). It contains android-system-gsi-28 9.0.0+r47.20240114.droidian.8+git20240115014119.f22370a.trixie.production, sha256 94b24129076b4e133104517b9d9abb2b2fb28d0307bdcef81590d9c8b9fe00a0, 132,387,340 B (only var/lib/lxc/android/android-rootfs.img, 573,259,776 B). Its InRelease lists NO source indices (no deb-src). HTTPS to releases.droidian.org was unreliable during the research; HTTP works and Debian-origin packages are served by a 302 to `releases.droidian.org/file/<hash>/...`. |
| F13 | Other snapshot-101 pins (arm64): phoc 0.47.0-1~git20250520212245.98211ea.next.phosh.0.47 (26355d59...), phosh 0.49.0+git20250824213429.cf38ab5.next.phosh.0.49 (f4855055...), libhybris 0.0.5.53-1+droidian1+git20251214160434.9cfe3f5.next.libhybris.101 (c4663afe...), systemd 257.7-1~git20250817224341.71c3e2c.next.upgrade.257 (2a9fd1c4...), adaptation-hybris-api28 30+git20231209180948.637bdeb.next.production (d2f27119...), libgtk4-layer-shell0 1.0.4-2, python3-pywayland 0.4.18-4, libadwaita-1-0 1.7.6-1, squeekboard 1.43.1-1, busybox-static 1:1.37.0-6+b3, libc6 2.43-7, base-files 13.8, gnome-console 48.0.1-2+b1, foot 1.21.0-2. There is no `kgx` and no `policykit-1` package. |
| F14 | systemd 257 refuses cgroup v1 unless `SYSTEMD_CGROUP_ENABLE_LEGACY_FORCE=1` is on the kernel command line. Kernel 4.9 has no usable cgroup v2. Whether Droidian's 257.7 patches this is UNVERIFIED. |
| F15 | Droidian's stock initramfs runs `e2fsck -y` and `resize2fs -f` on userdata, and creates `/userdata/android-data`. We must not reuse it. |
| F16 | Debian's busybox `blkid` prints no TYPE for f2fs; Debian busybox-static 1.37 has NO `blkid` and NO `mountpoint` applet at all. Read magics instead and parse /proc/mounts. |
| F17 | Public-repo arm64 runners exist: `ubuntu-24.04-arm`, 4 vCPU, 16 GB, 14 GB SSD. KVM there is UNVERIFIED (assume TCG). |
| F18 | The maker-name and AI-name rule scope is altura, scripts/altura, docs/altura, tests/altura, plus altura-os.yml and the altura-os notes. altura/VERSION must stay 1.1. |
| F19 | The halium config has `CONFIG_HISI_SELINUX_PROT=y` (selects HISI_RO_LSM_HOOKS, HISI_SELINUX_EBITMAP_RO, HISI_PMALLOC) and `CONFIG_HISI_RO_LSM_HOOKS=y`. These make `security_hook_heads` and `selinux_hooks[]` `__ro_after_init`; `selinux_disable()` then does `list_del_rcu` on read-only memory, which faults in PID 1. |
| F20 | usr/Kconfig at the pin has only INITRAMFS_SOURCE, ROOT_UID, ROOT_GID and RD_*. There is NO `INITRAMFS_COMPRESSION_*` choice; usr/Makefile tests the RD_* options in the order bzip2, lzma, xz, lzo, lz4, gzip and the last enabled one wins, so with RD_GZIP=y and RD_LZ4=y the embedded archive is **gzip** (confirmed by the os-profile builds; kernel-build.json records `initramfs_compression: gz`). |
| F21 | The stock JKM DT fstab mounts `vendor`, `odm` and `preavs` as **EROFS** (first-stage). EROFS magic is 0xE0F5E1E2 at byte 1024 (bytes e2 e1 f5 e0). The recovery.fstab says ext4 for vendor, so detect by magic. |
| F22 | lxc-android: `android-mount.service` (RequiredBy=local-fs.target, Before=lxc@android) runs `/usr/lib/lxc-android/mount-android` → `/usr/sbin/mount-android.sh` on the HOST; the container's `pre-start.sh` runs the same script again with `BIND_MOUNT_PATH=/var/lib/lxc/android/rootfs`. The script mounts every entry of the FIRST `/vendor/etc/fstab*` except /system,/data,/,/vendor,/misc,/system_ext,/product and emmc/swap/mtd types, with the entry's own options, then bind-mounts them into the container. It binds /vendor into the container NON-recursively. The container config has no device rules and drops only `mac_admin mac_override`. |
| F23 | The kernel itself writes the nvme partition (drivers/mtd/hisi_nve.c nve_write: sys_open O_RDWR + sys_write + sys_fsync), called by coul_core, asw_protect, soh_core, rtc-hisi-pmic-spmi, hisi_ini, tp_color, tpkit. `CONFIG_RTC_SYSTOHC=y` turns NTP-synced time into RTC (= NV) writes every 11 minutes. kara-kutu's patch 0003 (GPL-2.0, sha256 eb4c8f31d16e437ecb82a35c94f53638849551067f51db0c2c931b91ef1edf91) refuses all NV writes; it applies to our pinned hisi_nve.c with offsets -6/-17 (checked with git apply --check). |
| F24 | AOSP 9 init (which the Halium 9 container runs) writes `--wipe_data` to the misc BCB and reboots to recovery on FS_MGR_MNTALL_DEV_NEEDS_RECOVERY, and `--prompt_and_wipe_data` on policy failures. TWRP turns a `--wipe_data` boot argument into a data wipe; ExperienceTWRP patch 0002 refuses only when it sees FBE key material, so an unencrypted /data would be wiped. |
| F25 | The kernel BFR policy table includes "go to eRecovery and delete files in /data", FACTORY_RESET, FORMAT_DATA_PART and LOWLEVEL_FORMAT_DATA; which ones the JKM bootloader applies is UNVERIFIED. |
| F26 | MMC_IOC_CMD on the whole-disk node needs only CAP_SYS_ADMIN or CAP_SYS_RAWIO and no write open, so a read-only open of mmcblk0 can still send raw eMMC writes. A block device marked read-only refuses write opens (EACCES) and writes (EPERM), including the in-kernel NVE sys_write. |
| F27 | f2fs refuses to mount (EROFS) when the block device is read-only and the last checkpoint is not a clean unmount (roll-forward recovery would need writes). An rw mount runs roll-forward recovery, as Android's own kernel (same f2fs code) would. |
| F28 | Debian snapshot 20261222T000000Z (trixie, arm64) has busybox-static 1:1.37.0-6+b9, e2fsprogs/libext2fs2t64 1.47.2-3+b12, libc6 2.41-12+deb13u5, linux-image-6.12.117+deb13-arm64, erofs-utils 1.8.6-1, f2fs-tools 1.16.0-1.1+b1. |
| F29 | Known recovery images (sha256 of the first N bytes of the partition): Internet Recovery `InternetRecovery-jkm-lx2.img` N=24,436,736 c57b8214ece1094e881b149a37edbc201c962429ca50be34999348188e5567b2; ExperienceTWRP `ExperienceTWRP-jkm-lx2.img` N=16,238,592 d5784d562e001e79dd484a0a3d5f783d1ecbdd940d2eb0839fd2e38538d7967b; ExperienceRecovery pe12.1 N=16,392,192 5d80ae6bceb7fd70f58436d5d641387772a5b404446c9f260e568c9af0de883c; stock (e)recovery_ramdisk N=33,554,432 0d50aafaab5272b9970fcd6458a5459e03528e479905d8a179cdbec97fd92cc9; stock recovery_vendor N=16,777,216 90026949fc7bef8ef661888ce0513071b891c8fbcf1d91836e457ad55d501733. Every Internet Recovery image ever published under the tag jkm-lx2-internet-recovery (six builds, 2026-12-16 to 2026-12-20; table in INSTALL.md) is accepted, not only the current one. |
| F30 | inetrec clears misc only when its first 32 bytes are exactly `boot-erecovery`; it never clears a `boot-recovery --wipe_data` command. |
| F31 | CONFIG_BLK_DEV_RAM is SET (config-4.9.148-altura:1377, halium:1400). If an external initrd fails to unpack, the kernel re-unpacks only the built-in cpio, so our /init can run in a recovery boot. |
| F32 | CONFIG_IKCONFIG_PROC=y, so the initramfs can read /proc/config.gz. VFAT, EXFAT, NLS_UTF8/437/ISO8859_1 are built in. |

## 2. Architecture decisions

### D1. Boot path: built-in initramfs in the `kernel` partition, plus an init patch (primary)

- **Choice.** Embed our initramfs with CONFIG_INITRAMFS_SOURCE. Add the patch
  `0001-init-run-built-in-initramfs-despite-skip_initramfs.patch`. It is a new patch written for this build. It adds CONFIG_EMBEDDED_INITRAMFS_OVERRIDES_SKIP (default n).
  It applies cleanly to Iceows 259fed3e and to android-4.9-q f9b8314c (checked with git apply
  --check).
- **What the patch does when `skip_initramfs` is given:**
  - it still drops an external initrd;
  - it always unpacks the built-in initramfs;
  - if `/init` exists there, `/init` runs;
  - if not, the kernel mounts `root=` exactly as stock does (our cpio carries `/root` and
    `/dev/console` so this fallback has what prepare_namespace needs).
- **Without `skip_initramfs`** (recovery mode) the upstream path is unchanged: the built-in cpio is
  unpacked first, then the external recovery ramdisk on top, and its `/init` replaces ours, so
  TWRP is expected to keep working with our kernel (F3; untested on a phone). If the recovery ramdisk fails to unpack (F31), our
  /init runs; its recovery guard (5.2 step 2) sees `enter_recovery=1` / `enter_erecovery=1` /
  `/initrd.image` and reboots to fastboot mode instead of starting Linux.
- **Why.** It is the only path that needs no key combo, keeps the recovery and does not touch
  system. A similar patch was used on a P30 Lite (Kirin 710) from the `erecovery_kernel` slot
  (kara-kutu patch 0011, which always drops the external initrd); ours keeps the external initrd
  path for recovery.
- **What happens if the bootloader does not behave as expected (expected, untested).** Our init
  runs in every case where the built-in cpio is unpacked, with or without `skip_initramfs`, so
  Android does NOT boot on this kernel. The outcomes are: Altura starts, or rescue mode, or
  fastboot mode (recovery guard), or no boot at all (R2/R3). The only way back to Android is to
  restore the Android kernel (zip, fastboot, or Internet Recovery's TWRP).
- **Plan B (workflow artifact only, NOT a release asset).** The same cpio as a header-v0 image for
  `recovery_ramdisk` (base 0x10000000, page 2048, kernel_size 0, gzip ramdisk, cmdline
  `buildvariant=user`). It replaces TWRP and is offered only after a failed report, by hand.
  With it, the recovery guard must be off; the artifact build sets a cpio file
  `/altura/etc/planb` that the init reads to skip the `enter_recovery` check (never set in the
  kernel-embedded cpio; a test enforces this).
- **Plan C (documented only, not built).** Rootfs on the system partition with the kernel mounting
  `root=` itself. It replaces the Android GSI, which the user did not ask for.

### D2. Dual boot: kernel swap , not "Altura in the recovery slot"

- Option B needs Android 13/14 to run on our Halium-option kernel. We cannot test that, and it
  would forbid Linux-only config changes (PARANOID_NETWORK off, SELinux disable, NV read-only),
  so it is out.
- In 1.0 the `kernel` partition decides what boots:
  - **Altura OS kernel** → Altura OS Mobile. TWRP is expected to still start via Power + Volume
    Up (F3, D1): expected from the boot design, untested on a phone. The fastboot route does not
    depend on it.
  - **The user's previous kernel** (backed up as a full 25,165,824-byte partition dump,
    `/data/altura/kernels/android.img`) → Android, unchanged.
- **Ways to switch:**
  - In Altura: the power menu → "Restart into Android" (bootctl through pkexec; a polkit rule
    lets the phone-screen user run exactly `bootctl android` after the shell's confirmation,
    because the phone session has no polkit agent).
  - From TWRP: the to-android or to-altura zip (also kept in `/data/altura/`, so no microSD is
    needed).
  - From a PC: `fastboot flash kernel <file>`.
- **eRecovery is a safety net only if it is Internet Recovery.** We never write it. The
  installer and `facts` read the first bytes of `erecovery_ramdisk`, `recovery_ramdisk` and
  `recovery_vendor` (read-only) and name them with the F29 table. The installer refuses when
  eRecovery is not Internet Recovery (docs: install Internet Recovery first, using its own
  release notes), because stock eRecovery offers download-and-reflash and wipe choices and the
  kernel's BFR policies include data deletion (F25). The docs say: "If a stock eRecovery screen
  appears, choose nothing. Hold Power to turn the phone off, then hold Volume Down and plug in
  USB for fastboot."

### D3. Kernel changes ("os" profile of scripts/y9-kernel/build.sh)

- **Profile mechanism.** A new `Y9_PROFILE` environment variable selects
  `mobile/y9-kernel/profiles/<name>.conf`.
  - The default profile is `android`. It is the exact 1.0 behaviour and must keep building the 1.0
    image with identical config and header.
  - The `os` profile adds the items below.
- **Fragments:** `config/altura.fragment`, `config/os.fragment`, then a generated
  `initramfs.fragment` (built from `INITRAMFS_CPIO`).
- **os.fragment contents:**
  - all option lines (set and "is not set") of the researched Halium option fragment;
    they are copied into os.fragment with a comment block naming their origin;
  - `CONFIG_LOCALVERSION="-altura-os"` (overrides altura.fragment);
  - `CONFIG_SECURITY_SELINUX_DISABLE=y` (D6);
  - `# CONFIG_HISI_SELINUX_PROT is not set`, `# CONFIG_HISI_RO_LSM_HOOKS is not set`,
    `# CONFIG_HISI_SELINUX_EBITMAP_RO is not set` (F19). If HISI_PMALLOC then becomes unset,
    name `# CONFIG_HISI_PMALLOC is not set` too; if another option still selects it, leave it and
    say which. Name every other option that changes as a side effect;
  - `# CONFIG_RTC_SYSTOHC is not set` (F23);
  - `CONFIG_EMBEDDED_INITRAMFS_OVERRIDES_SKIP=y`;
  - `CONFIG_LOG_BUF_SHIFT=20`;
  - `CONFIG_CMDLINE="console=tty0 printk.devkmsg=on systemd.unified_cgroup_hierarchy=0 SYSTEMD_CGROUP_ENABLE_LEGACY_FORCE=1"`
    with `CONFIG_CMDLINE_EXTEND=y`, and the choice side effects named explicitly:
    `# CONFIG_CMDLINE_FROM_BOOTLOADER is not set`, `# CONFIG_CMDLINE_FORCE is not set`.
    - With EXTEND, fdt.c:1104-1124 puts CONFIG_CMDLINE first and appends the bootloader's args
      (COMMAND_LINE_SIZE 2048), so keep it this short; the initramfs logs the /proc/cmdline
      length.
    - `console=tty0` gives systemd an openable /dev/console through the VT dummy console (F8).
    - The cgroup arguments are needed by systemd 257 (F14). The initramfs also adds them through
      a /proc/cmdline overlay (5.2 step 18), so they work even if EXTEND misbehaves.
    - They are harmless in TWRP.
  - NO `INITRAMFS_COMPRESSION_*` line (that option does not exist here, F20). RD_GZIP and RD_LZ4
    stay on (a TWRP ramdisk may need either). With both on, this tree's usr/Makefile picks gzip
    (F20), so the embedded archive is gzip; build.sh derives the expected compressor from .config,
    checks the magic and records it in kernel-build.json (`gz`). The lz4 tool is needed only if
    RD_GZIP were off.
  - AppArmor stays built in (it compiled), but SELinux stays the boot-time default LSM, so
    recovery and TWRP keep SELinux. No `security=` or `selinux=0` argument is added anywhere.
- **Generated initramfs.fragment:** `CONFIG_INITRAMFS_SOURCE="altura-initramfs.cpio"`,
  `CONFIG_INITRAMFS_ROOT_UID=0`, `CONFIG_INITRAMFS_ROOT_GID=0` (the two UID/GID lines appear as
  side effects once SOURCE is set; naming them keeps build.sh's "every difference is named" rule).
- **Patches (`patches/os.series`):**
  1. `0001-init-run-built-in-initramfs-despite-skip_initramfs.patch` (D1);
  2. `0002-mtd-hisi_nve-refuse-all-NV-writes.patch`: kara-kutu's patch 0003, vendored unchanged
     in content (GPL-2.0-only; its From/author lines kept), with a header paragraph naming the
     source URL
     https://raw.githubusercontent.com/if-kurt/kara-kutu/dd07fb416bd41fad5562e24c78d547ebd64843a0/kernel-4.9/patches/0003-mtd-hisi_nve-refuse-all-NV-writes-read-only-NV-for-K.patch
     and its sha256 (F23). If quilt/`git apply` needs context refresh, refresh only context and
     say so. Callers are expected to log errors and continue (verified by kara-kutu on the P30
     Lite only; UNVERIFIED on JKM).
- **Header (`bootimg-os.json`):** the same addresses, header v1 and os_version/patch 9.0.0/2019-05
  as 1.0 (not higher than the stock 2020-10, so the TEE is not pushed to a newer patch level).
  The cmdline is the stock one plus `ignore_loglevel log_buf_len=4M printk.devkmsg=on`.
  `androidboot.selinux=enforcing` stays, so the recovery behaves as with 1.0.
- **Size gates (in check.py, os profile):**
  - image ≤ 25,165,824 B (hard; the docs say never to resize or repartition `kernel`);
  - warn above 20,971,520 B;
  - decompressed Image ≤ 104,857,600 B (tags sit at 0x7a00000).
- **Build-time checks:**
  - every effective fragment line is in .config; for a key set by several fragments, the last one
    wins;
  - every option that differs from the defconfig is named in some fragment (as build.sh does
    today, build.sh:156-161);
  - `CONFIG_INITRAMFS_SOURCE` holds no absolute host path (IKCONFIG embeds it): use a path relative
    to the object tree (`altura-initramfs.cpio` copied into $OBJ), and verify;
  - the embedded archive: build.sh finds `$OBJ/usr/initramfs_data.cpio.*`, detects its format by
    magic (lz4 legacy `02 21 4c 18`, gzip `1f 8b`; anything else fails), decompresses it and
    compares it byte-for-byte with the input cpio, and copies it to the output as
    `embedded-initramfs.<lz4|gz>` (artifact only). check.py `--profile os` then checks that these
    exact bytes occur inside the decompressed kernel Image of the packed boot image.
- **Halium check.** Run the pinned Halium check-kernel-config (halium-9.0 @
  8656205f5fe4cd5a34cc12b9c1bf0d02945586e4). It always exits 0, so parse its output. Fail on any
  "error" not in `mobile/y9-kernel/halium-check-allow.txt`, which gives one reason per line
  (58 explained items, plus RTC_SYSTOHC if the checker wants it).
- **Optional patch, not in the series:** the schedtune stubs patch, plan B if cgroup trouble
  appears.

### D4. Initramfs: our own (busybox, POSIX sh), not Droidian's

- **Why our own:** Droidian's initramfs runs fsck and resize on userdata and is 11.7-16.9 MB (F15).
- **Contents (target ≤ 8 MiB raw):**
  - `/init`: POSIX sh, `#!/altura/bin/sh`.
  - `/altura/bin/busybox` (Debian trixie busybox-static arm64, pinned), with applet symlinks in
    /altura/bin. Required applets (I checks the list with qemu-aarch64-static before relying on
    it): sh, mount, umount, losetup, switch_root, telnetd, udhcpd, ifconfig, od, dd, sha256sum,
    zcat, sleep, cat, grep, sed, tr, cut, head, tail, ls, mkdir, rm, cp, mv, ln, df, sync, kill,
    ps, date, wc, printf, test. NOT available and never used: `blkid`, `mountpoint` (F16). If
    `blockdev` (BLKROSET/BLKROGET) is not an applet, ship util-linux `blockdev` with its
    libraries and run it through the loader like e2fsck.
  - `/altura/sbin/e2fsck` plus its shared libraries and loader in `/altura/lib`. It is run as
    `/altura/lib/ld-linux-aarch64.so.1 --library-path /altura/lib /altura/sbin/e2fsck`, and only
    on our own rootfs.img and home.img, never on a partition.
  - `/altura/bin/altura-reboot`: a tiny C helper built `-nostdlib -static -Os` with a raw
    `reboot` syscall (no libc linked, so no glibc source obligation). Verbs: `restart [arg]`
    (LINUX_REBOOT_CMD_RESTART2 with `bootloader` etc.), `poweroff`.
  - `/altura/lib/*.sh`: the init library. `usbnet.sh` is also installed into the rootfs.
  - `/altura/shutdown`: the exitrd script.
  - `/root` (dir 0700) and `/dev/console` (char 5:1, mode 0600) as cpio entries: TWRP, unpacked
    on top in recovery mode, expects /dev/console, and the kernel's no-/init fallback needs /root PID 1 still never opens /dev/console.
  - Empty mount-point dirs: `/proc /sys /run /altura/mnt/* /altura/newroot`.
  - Top-level paths allowed in the cpio: `/init /dev /proc /sys /run /root /altura` only. Then the
    recovery ramdisk unpacked on top never clashes (no /etc, /bin, /sbin, /lib, /system).
  - NO `/eng` (F9). NO kernel modules (`*.ko`) in the release cpio.
- **Test-only module cpio (`tests-modules.cpio`, never embedded, never released):** the .ko files
  (decompressed) that the pinned Debian 6.12 test kernel needs (virtio_blk, virtio_pci,
  virtio_mmio if modular, virtio_gpu and its DRM deps, virtio_input, virtio_net, loop, f2fs,
  ext4/jbd2/mbcache, crc32c, exfat, vfat/fat, erofs, usb-storage/xhci for SD tests if used),
  `modules.list` (load order), and a depmod'ed `/altura/test/lib/modules/<kver>/` tree. QEMU
  passes `-initrd` = our cpio concatenated with this cpio. The init loads them only when
  `altura.boottest=1` AND `/altura/test/modules.list` exists.
- **Sources:** .deb files from snapshot.debian.org trixie `20261222T000000Z` (the timestamp of
  altura/rootfs/snapshot.txt), pinned by URL and sha256 in `mobile/y9-os/initramfs/pins.txt`.
- **Reproducible cpio:** `scripts/y9-os/mkcpio.py` writes newc format with sorted entries, mtime
  from SOURCE_DATE_EPOCH, uid/gid 0, fixed inode numbers, and supports device-node entries. Same
  inputs give the same bytes.

### D5. Where the Linux system lives: image files, microSD first, then userdata

- **Default (the zip installer):** `/data/altura/rootfs.img` (6 GiB ext4) and
  `/data/altura/home.img` (2 GiB ext4) on the f2fs userdata, fully allocated (not sparse).
- **microSD store (manual, docs):** `<microSD exFAT, ext4 or vfat>/altura/`.
  - With `altura/rootfs.img` (exFAT or ext4; FAT32 cannot hold 6 GiB): a full store. userdata is
    never mounted.
  - Without rootfs.img: a **logs-only store** used for the first kernel test (7.4 step 1). The
    initramfs writes state and logs there, goes to rescue mode, and never mounts userdata. To use a
    userdata install later, rename or remove `<sd>/altura` (documented).
- **The Android container's /data and /cache live inside rootfs.img**
  (`/var/lib/altura/android-data`, `/var/lib/altura/android-cache`), never on userdata.
- **Inside Linux,** the store mount sits at `/altura/store` (mode 0700, root only). home.img is
  mounted at `/home`.

### D6. Security model in Linux mode

- The initramfs disables SELinux before any policy is loaded by writing `1` to
  `/sys/fs/selinux/disable`, but only if `/proc/config.gz` shows
  `CONFIG_SECURITY_SELINUX_DISABLE=y` and does NOT show `CONFIG_HISI_RO_LSM_HOOKS=y` (F19, F32).
  Otherwise it records `skipped-ro-hooks` and does not write (writing would fault in PID 1).
- If disabling fails or is skipped, it is logged, `altura-y9-container-guard` refuses to start
  `lxc@android` (ExecCondition), and the boot continues (the session without the container).
- No AppArmor confinement in 1.0: the kernel's LSM is fixed at boot.
- Accounts: the image ships user `altura` with a **locked** password. The installer generates a
  random 10-character password at install time (from /dev/urandom), shows it with ui_print, and
  stores it in `config/initial-password` (0600); `altura-y9-password.service` applies it once and
  renames the file to `initial-password.applied` (kept so the owner can read it from TWRP). The PC
  route can instead install an ssh public key (`config/authorized_keys`). sshd listens only on
  172.16.42.1 (usb0), `PermitRootLogin no`.
- Rescue mode has an unauthenticated root telnet shell on the USB network only; this is
  documented as a rescue-only feature.
- The release notes say plainly that there is no mandatory access control in Altura OS Mobile 1.0.

### D7. Userspace base

- **Base.** The Droidian snapshot `101.20261023` is the whole distribution (F12). It must be the
  whole base: its libhybris and hybris wlroots are built against the glibc 2.43 it ships, so
  mixing in plain trixie would break.
- **Honest wording:** "Debian-based userland from Droidian's rolling package snapshot
  101.20261023 (mostly Debian 13 trixie packages, with some newer Debian packages such as
  glibc 2.43, base-files 13.8)".
- **APT sources in the image:**
  `deb [signed-by=/usr/share/keyrings/altura-droidian-snapshots.gpg] http://releases.droidian.org/snapshots/101.20261023 rolling main contrib non-free`.
  - The keyring file holds only key F5E431F127AFEA50AB6C37037AC7CFDDA43098E0. It is exported once,
    committed, and its sha256 is checked in the lock.
  - Plain HTTP is fine because the signed InRelease protects integrity.
  - `/etc/apt/preferences.d/altura-y9-no-bootimage`: `Package: flash-bootimage linux-bootimage-*`,
    `Pin: origin releases.droidian.org`, `Pin-Priority: -1`. It is written by a mmdebstrap
    `--setup-hook` so it is active during the build too.
- **flash-bootimage placeholder.** `adaptation-hybris-common` hard-depends on `flash-bootimage`
  (unversioned), whose real package dd's to boot/dtbo/vbmeta by partlabel from
  `/etc/kernel/bootimage_postinst.d/zz-flash-bootimage`. We build a local empty package
  `flash-bootimage` version `99:0+altura1` (only `/usr/share/doc/flash-bootimage/README.altura`)
  with `dpkg-deb --root-owner-group --build` (deterministic, SOURCE_DATE_EPOCH) and install it in
  place of the real one (mmdebstrap local .deb in `--include` if the runner's mmdebstrap supports
  it, else a `file://` flat repo with `[trusted=yes]` that is removed in hook 90).
- **Pinned package versions** go in `mobile/y9-os/rootfs/droidian.lock` (KEY=VALUE plus
  `pkg=version sha256`). The build fails if apt resolves a different version or the downloaded
  .deb hash differs.
- **Not installed (exclude.txt, tested):** droidian-base, droidian-branding,
  plymouth-theme-droidian, droidian-release, droidian-encryption-service, the real
  flash-bootimage (only our 99:0+altura1 placeholder may be installed), any linux-bootimage-*,
  f2fs-tools (so fsck.f2fs and mkfs.f2fs are absent), hybris-usb (we ship our own USB unit),
  gparted, gnome-disk-utility, plymouth (no splash in 1.0), labwc, nautilus. parted and udisks2:
  not installed if apt allows it (no nautilus/gvfs); if another hard dependency pulls them, R
  records the chain in rootfs-check.json and the polkit/udev rules in D10 apply.
- **Container.** android-system-gsi-28 (pinned) installs
  `/var/lib/lxc/android/android-rootfs.img` (Halium 9, lineage_halium_arm64-userdebug 9
  PQ3A.190801.002).
- **lxc-android partition mounter replaced (F22).** `android-mount.service` is masked;
  `/usr/sbin/mount-android.sh` is diverted (`dpkg-divert --local --rename`) and replaced by a stub
  that execs `/usr/libexec/altura-y9/mount-android` (section 5.3). That script mounts NO vendor
  fstab entry; it only binds what the initramfs already mounted read-only into the container
  rootfs and overlays the filtered fstab copies.
- **Package audit.** check-rootfs lists every installed systemd unit, udev rule, kernel postinst
  hook and maintainer script that mentions `by-partlabel`, `by-name`, `bootdevice`, `mmcblk`,
  `/dev/sd`, `dd ` with `of=`, `mkfs`, `fsck`, `resize`, `blkdiscard`, `sgdisk`, `parted` or
  `flash`; each hit must be in `mobile/y9-os/rootfs/audit-allow.txt` with a one-line reason, else
  the build fails.

### D8. Shell on this phone

- **Default session:** **altura-shell `--layout phone`** on **phoc 0.47** (Droidian's hybris
  wlroots 0.17, which has a hwcomposer backend). labwc cannot drive this display (Debian's wlroots
  0.18 has no hwcomposer backend).
- **Fallback session:** **phosh 0.49** with Altura wallpaper and accent gsettings. It runs inside
  our own `altura-mobile-session.service` (the launcher execs phosh); Droidian's `phosh.service`
  is masked, so both can never run.
- **phosh-config-hwcomposer is neutralised.** Its drop-ins live in
  /usr/lib/systemd/system. We mask
  `/etc/systemd/system/android-service@hwcomposer.service.d/20-phosh.conf` → /dev/null (it would
  `BindsTo=phosh.service`) and the phosh.service drop-ins become irrelevant because phosh.service
  is masked. The launcher sets the same environment as its `20-wlroots-hwc-env.conf`
  (`WLR_BACKENDS=hwcomposer,libinput`, `EGL_PLATFORM=hwcomposer`, `WLR_HWC_SKIP_VERSION_CHECK=1`).
- **Session selection and automatic fallback:**
  - choice comes from `/run/altura/session` (copied from `<store>/altura/config/session`:
    `altura` | `phosh`);
  - automatic switch to phosh after 3 shell or compositor crashes within 300 s.
- **Backend mode** is decided once by the mode generator (5.3) and the launcher:
  - hwcomposer mode when `/android/vendor/build.prop` exists and `ALTURA_BOOTTEST` is not 1: the
    generator adds `Requires=` and `After=android-service@hwcomposer.service` to the session unit
    (early dir); the launcher waits for the service and uses the hwcomposer environment above.
    halium-wrappers matches the service by `ANDROID_SERVICE="(vendor.hwcomposer-.*|...)"`; the JKM
    service name is UNVERIFIED (`facts` collects it).
  - drm mode otherwise (QEMU): `WLR_BACKENDS=drm,libinput WLR_RENDERER=pixman GSK_RENDERER=cairo
    GDK_DISABLE=gl`, stated honestly.
- **Generic phone-layout code** goes in altura/shell (no maker names):
  - top status bar, a pull-down quick sheet, a full-screen home grid (4 columns), a bottom
    navigation bar (Home, Switcher, Keyboard) and an app switcher from foreign-toplevel;
  - a pactl audio backend;
  - LED-class backlight fallback;
  - boot targets read from `/usr/share/altura/boot-targets.d/*.json`.
- No lock screen in the altura session in 1.0 (phoc has no session-lock). This is documented.
- Power key: logind `HandlePowerKey=ignore` and `HandlePowerKeyLongPress=poweroff`.
- No "restart into recovery" entry anywhere in 1.0.

### D9. Install, switch and removal

- **Zips (TWRP, from microSD or internal storage).**
  - One POSIX-sh `update-binary` with a mode file in the zip: `install` | `to-android` |
    `to-altura` | `remove`.
  - It follows the update-binary-pixelos14 safety pattern (checks first, backups verified,
    boot-partition write last with read-back and rollback, no reboot, EXP_TEST_* overrides for
    sandbox tests).
  - Gates before any write: device, VNDK, `kernel` exactly 25,165,824 B, eRecovery is Internet
    Recovery (F29), battery ≥ 50 % (`/sys/class/power_supply/Battery/capacity`, the
    TW_CUSTOM_BATTERY_PATH of twrp/device/huawei/jkm/BoardConfig.mk:109), free space.
  - Writes allowed: the `kernel` partition, files under `/data/altura/`, and backup files under
    `<sd>/Download/ExperienceUpdates/` (existing naming `backup-kernel-<kind>-<UTC>.img` +
    `.sha256` + `.txt`, which Internet Recovery's Repair kernel already understands).
  - `/data/altura/.incoming` is removed (absolute path) on every failure path and on success.
- **Restore kit in `/data/altura/` (no SD or PC needed to go back):** `to-android.zip`,
  `RESTORE.txt` (plain steps: TWRP → Install → /data/altura/to-android.zip; or fastboot), and the
  kernel backups. INSTALL.md still makes "copy the kernel backup to your PC" a mandatory step
  before the first boot and lists known-good kernels with sha256 (F5, kernel.lock).
- **PC route:** `altura-y9-pc.sh` with adb in TWRP (root, no authorisation) plus fastboot.
  Subcommands: `facts | install | to-android | to-altura | remove | logs`.
- **Removal never wipes and keeps the backups:** restore the Android kernel (verified), then
  delete `rootfs.img`, `state/`, `logs/`, `kernels/altura.img`, `.incoming/`. Keep `backup/`,
  `kernels/android.img`, `to-android.zip` and `RESTORE.txt` unless a verified copy of the backup
  exists on SD (then they go too). `home.img` is copied to SD if there is room (and verified),
  otherwise kept and a warning printed; the user can delete `/data/altura` by hand.

### D10. Data and device safety (layers; enforced by static tests and QEMU checks)

Honest statement used in docs: "These layers guard against accidents and bugs. The Android
container is privileged, so they are not a barrier against a determined attacker running as root."

| layer | what | where |
|---|---|---|
| L1 kernel | NV (`nvme`) writes refused in-kernel (patch 0002); `RTC_SYSTOHC` off | D3 |
| L2 initramfs | before any mount: `blockdev --setro` on every partition and whole-disk node of the internal disk(s) except the kernel-written BFM/log partitions `bootfail_info`, `rrecord`, `dfx` (their effect is UNVERIFIED; left as stock); verify `/sys/class/block/<p>/ro` = 1; `userdata` is set back to rw only by the probe when `/altura` exists on it; the `kernel` partition is read-only too and only bootctl toggles it | 5.2 step 7 |
| L3 userdata probe | block device read-only, `mount -o ro` probe; rw only if `/altura` exists; unclean f2fs → rescue unless pstore (console or pmsg) shows the previous boot was Altura running on the userdata store (`ALTURA-INIT userdata_probe rw…`; F27) | 5.2 step 9 |
| L4 host mounts | android-mount.service masked; mount-android.sh replaced; no vendor fstab entry is ever mounted on the host; vendor/odm/preavs mounted only by the initramfs, `ro` (ext4: `ro,noload`) | D7, 5.3 |
| L5 container fstab | every `/vendor/etc/fstab*` seen inside the container is replaced (bind over the container-rootfs path) by an allow-list copy that mounts nothing (1.0) | 5.3 |
| L6 devices cgroup | `lxc.cgroup.devices.deny = b *:* w`, plus `b <maj:min> rwm` for every whole-disk node of internal storage (generated at start from /sys/block) | 5.3 |
| L7 guard | `container-guard` (ExecCondition of lxc@android) fails closed unless L2/L4/L5/L6 and SELinux-disabled are all verified | 5.3 |
| L8 no tools | no partition tools, no f2fs-tools, no flash-bootimage; polkit denies udisks2 modify/format/open/mount of non-removable devices; udev `UDISKS_IGNORE=1`; systemd-gpt-auto-generator masked | 5.3 |
| L9 writers | installer, PC script, bootctl, clear-bcb: exact partition-name and size checks, verified backups, read-back | 5.5 |
| L10 tests | `tests/y9os/test_write_allowlist.py` over every shipped script; QEMU scenarios assert sha256 and ro of the protected partitions | 5.2.4, 5.6, 5.7 |

Rules:
1. Nothing ever runs mkfs, format, fsck, resize, `fastboot erase|format|oem|flashing` or wipe on
   any phone partition. e2fsck is used only on rootfs.img and home.img.
2. The initramfs mounts partitions only with an explicit `-t`: userdata `f2fs` (or `ext4` when the
   ext4 magic is found), vendor/odm/preavs `erofs` or `ext4` by magic, SD `exfat|ext4|vfat` by
   magic. It writes only below an EXISTING `<store>/altura/` folder, and nothing at all to
   userdata when `/altura` is absent, the f2fs is unclean (and the previous boot was not Altura on userdata),
   the boot is a charger or recovery boot, or an SD store is selected.
3. Never flashed, erased or written by anything we ship: xloader, fastboot, dts, dto, oeminfo,
   nvme, modemnvm*, modem*, secure_storage, vbmeta*, system, vendor, odm, product, cust, cache,
   recovery_ramdisk, recovery_vendor, erecovery_*, userdata as a block device. `misc` is written
   only by the gated, user-invoked `altura-y9-clear-bcb` (5.5) and never automatically.
4. Linux never exposes internal partitions in the UI (L8).
5. Shutdown goes through `/run/initramfs/shutdown` (5.2.2).
6. Logs on the store are capped at 64 MiB in total and are not written at all when the store's
   free space is below 2 GiB (F7: Linux mounts without Android's 20 MiB reserve).


## 4. Interfaces and contracts

### 4.1 Store layout (userdata top level, or SD card root)

Android and TWRP see the userdata store at `/data/altura/`. Linux sees it at
`/altura/store/altura/`.

```
altura/
  VERSION                        "1.0\n"                                     (installer)
  manifest.json                  section 4.2                                 (installer)
  rootfs.img                     ext4, 6,442,450,944 B, fully allocated      (installer)
  home.img                       ext4, 2,147,483,648 B; written only if absent (installer)
  kernels/android.img(.sha256)   FULL 25,165,824-byte dump of the kernel partition Android used (installer)
  kernels/altura.img(.sha256)    the Altura OS kernel image (image bytes only) (installer)
  backup/kernel-<kind>-<UTC>.img + .sha256 + .txt   full partition dumps, never overwritten (installer)
  to-android.zip, RESTORE.txt    restore kit (installer)
  config/mode                    optional: normal|safe|rescue (persistent until the user deletes it)
  config/session                 optional: altura|phosh
  config/usb                     optional: ncm|rndis|off            (default ncm)
  config/rescue-timeout          optional: seconds 60..86400        (default 900)
  config/initial-password        installer-generated (0600); renamed .applied after first use
  config/authorized_keys         optional, from the PC script
  state/boot-count               integer, +1 by initramfs, set to 0 by altura-y9-boot-ok.service
  state/boot-seq                 integer, monotonic, +1 per boot
  state/last-boot.env            copy of boot.env (4.4)
  logs/boot-NNNN/                NNNN = boot-seq, zero-padded to 4; at most 10 dirs AND at most 64 MiB in total
     initramfs.log  cmdline.txt (redacted)  pstore-prev/<files>  blockdevs.txt  mounts.txt  ro.txt  misc-bcb.txt
     journal.txt  dmesg.txt  summary.txt     (journal/dmesg written by altura-y9-logs in Linux, 8 MiB per file)
  .incoming/                     installer temp; deleted on success and on every failure
```

On a logs-only SD store only `VERSION` (optional), `config/`, `state/` and `logs/` are used.

`<kind>` is one of: `stock`, `iceows-pm`, `iceows`, `altura-1.0`, `altura-os`, `unknown`.
A kind is recognised by the sha256 of the first N bytes of the partition. For every kind except
`stock`, N is the boot-image length computed from its own header at offset 0 (or 4096): header v0/v1
`page_size` × (1 + pages(kernel_size) + pages(ramdisk_size) + pages(second_size) +
pages(recovery_dtbo_size, v1 only)), where pages(x) = ceil(x / page_size). The installer
(sh + od) and bootctl both implement this one rule and a test compares it with
scripts/twrp/bootimg_v0.py on the released 1.0 image (N must be 13,094,912).

| kind | sha256 | N (bytes hashed) | source |
|---|---|---|---|
| stock | 67af454fe8402a9bed93adde38a8e60cdfda3020170cb2121655e8449f55bac7 | 25,165,824 (whole partition) | scripts/gsi/devices/jkm-lx2/update-binary-pixelos14:79 |
| iceows-pm | 9179d72694d314530bfe73adeac4cfecfe0f578d90fa73fb931d1369ef1feccb | header length | mobile/y9-kernel/kernel.lock:25 (REFERENCE_PERMISSIVE_IMAGE) |
| iceows | 06b102be7b3a0fa9458e566d0239e1368f53acdaaa94747ea3338503374b9238 | header length | mobile/y9-kernel/kernel.lock:23 (REFERENCE_IMAGE) |
| altura-1.0 | 3dca29b2d7c08d68c70c5943b52afd80613dec4fd09c598128f55188e1924a56 | header length (13,094,912) | release altura-y9-kernel-1.0 SHA256SUMS (F5) |
| altura-os | sha256 of kernels/altura.img | header length | this build |

Whatever the kind, the backup and `kernels/android.img` are always the full 25,165,824-byte
partition, restored whole.

### 4.2 `manifest.json` (written to the store by the installer)

```json
{"format": 1, "product": "Altura OS Mobile", "device": "jkm", "version": "1.0",
 "installed_utc": "20261225T120000Z", "installer": "zip|pc", "layout": "kernel-swap",
 "erecovery": "internet-recovery", "recovery": "experience-twrp|experience-recovery-pe12.1|stock|unknown",
 "files": {"rootfs.img": {"size": 6442450944, "sha256": "..."},
           "home.img": {"size": 2147483648, "sha256": "...", "created_by_this_install": true},
           "kernels/android.img": {"size": 25165824, "sha256": "...", "kind": "iceows-pm"},
           "kernels/altura.img": {"size": 0, "sha256": "...", "release": "4.9.148-altura-os"},
           "to-android.zip": {"size": 0, "sha256": "..."}},
 "backups": ["backup/kernel-iceows-pm-20261225T120000Z.img"]}
```

### 4.3 Zip contents (make-zips.py output; all entries deflate, fixed timestamps 2026-12-24 00:00 UTC)

```
AlturaOS-Mobile-Y9-1.0-install.zip
  META-INF/com/google/android/update-binary     installer/update-binary
  META-INF/com/google/android/updater-script    "# dummy"
  altura/mode                                   "install"
  altura/VERSION
  altura/build.json                             kernel, rootfs, home, pieces, to-android.zip (sizes, sha256)
  altura/kernel.img                             AlturaOS-Mobile-Y9-1.0-kernel.img
  altura/home.img.000 ... .015                  128 MiB pieces of home.img
  altura/to-android.zip                         the to-android zip below, copied to /data/altura/
  altura/RESTORE.txt                            installer/RESTORE.txt, copied to /data/altura/
  README.txt                                    installer/README-install.txt
AlturaOS-Mobile-Y9-1.0-rootfs-partK.zip (K = 1..N)
  altura/rootfs.img.NNN                          128 MiB pieces (NNN = 000..047); each part zip < 1900 MiB
  altura/part.json  {"part": K, "of": N, "version": "1.0", "pieces": ["rootfs.img.000", ...]}
AlturaOS-Mobile-Y9-1.0-to-android.zip     update-binary, altura/mode "to-android", README-switch.txt
AlturaOS-Mobile-Y9-1.0-to-altura.zip      update-binary, altura/mode "to-altura",  README-switch.txt
AlturaOS-Mobile-Y9-1.0-remove.zip         update-binary, altura/mode "remove",     README-remove.txt
```

- The installer looks for the part zips in the directory of the main zip (`$3` from TWRP).
- Each piece is checked against `build.json` (`unzip -p | sha256sum`) before it is written.
- After writing, the whole file's sha256 is checked.
- The to-android zip needs no other file: it reads `/data/altura/kernels/android.img` (or the
  newest matching SD backup).

### 4.4 `boot.env` (initramfs → Linux)

Location: `/run/altura/boot.env`. The initramfs mounts the new root's `/run` as tmpfs and systemd
keeps it. Format: `KEY=VALUE`, no quotes, no spaces.

```
ALTURA_INITRAMFS_VERSION=1.0
ALTURA_BOOT_SEQ=0007
ALTURA_BOOT_COUNT=1
ALTURA_BOOT_MODE=normal          # normal|safe   (rescue, charger and recovery-guard never reach Linux)
ALTURA_MODE_REASON=default       # default|config|cmdline|bootcount
ALTURA_STORE=/altura/store
ALTURA_STORE_KIND=userdata       # userdata|sdcard   (sdcard-logs never reaches Linux)
ALTURA_STORE_DEV=/dev/mmcblk0p70
ALTURA_STORE_FSTYPE=f2fs
ALTURA_USERDATA=rw               # rw|probe-no-altura|unclean|not-probed|rw-after-rollforward
ALTURA_LOGDIR=/altura/store/altura/logs/boot-0007   # empty if logs are off (low space)
ALTURA_HOME=mounted              # mounted|missing|fsck-failed
ALTURA_VENDOR_DEV=/dev/mmcblk0p61   # empty if not found
ALTURA_VENDOR_FSTYPE=erofs       # erofs|ext4|none
ALTURA_ODM_DEV=/dev/mmcblk0p64      # empty if not found
ALTURA_SELINUX=disabled          # disabled|failed|absent|skipped-ro-hooks
ALTURA_RO_PARTS=ok               # ok|partial (partial → container-guard refuses)
ALTURA_MISC_BCB=none             # none|boot-recovery|wipe-pending|other|unreadable
ALTURA_SKIP_INITRAMFS=1          # skip_initramfs seen on the cmdline
ALTURA_ANDROIDBOOT_MODE=normal   # value of androidboot.mode, or "none"
ALTURA_CMDLINE_LEN=612
ALTURA_BOOTTEST=0                # 1 only if altura.boottest=1 (QEMU)
```

### 4.5 Kernel command-line inputs read by the initramfs (QEMU tests use these; on the phone none are set)

- `altura.mode=normal|safe|rescue`
- `altura.store=sdcard|userdata`: forces the order
- `altura.userdata=<PARTNAME or /dev/path>`
- `altura.boottest=1`
- `altura.usb=ncm|rndis|off`
- `altura.rescue_timeout=<s>`
- Test-only, honoured ONLY together with `altura.boottest=1`: `altura.sdcard=<dev>` (treat that
  disk as the SD card), `altura.test_pstore_dir=<dir in the cpio>` (read "previous boot" pstore
  files from there), `altura.test_logs_min_free_kib=<KiB>` (lowers the 2 GiB free-space gate for
  logs on the small synthetic QEMU disks).
- `altura.rescue_timeout` is clamped to 60-86400 s (10 s minimum with `altura.boottest=1`).
- Also read: `skip_initramfs`, `androidboot.mode`, `enter_recovery`, `enter_erecovery`.
- `init=` from the bootloader is IGNORED. The initramfs always runs `/sbin/init` (systemd) from
  rootfs.img.

### 4.6 Kernel-log markers (initramfs) and serial markers (Linux, QEMU only)

**Initramfs markers.** Every log line is written to `/dev/kmsg` as `<5>altura-init: <text>` and
appended to `/altura/run/init.log`. Machine-readable markers look like
`altura-init: ALTURA-INIT <key> <value>`, with these keys in order:

| key | value |
|---|---|
| start | version |
| cmdline_skip | 0/1 |
| cmdline_len | bytes |
| recovery_guard | bootloader (only when it fires) |
| charger | idle / poweroff / restart (only in charger mode) |
| selinux | disabled/failed/absent/skipped-ro-hooks |
| userdata | dev or none |
| vendor | dev:fstype or none |
| odm | dev or none |
| sdcard | dev or none |
| ro_parts | ok:N or partial:list |
| misc_bcb | none/boot-recovery/wipe-pending/other/unreadable |
| userdata_probe | rw/probe-no-altura/unclean/rw-after-rollforward/not-probed |
| store | kind:dev or none |
| logs | on/off-lowspace/ram |
| mode | mode:reason |
| rootfs_fsck | rc |
| rootfs | mounted or error |
| home | mounted/missing/fsck-failed |
| android | mounted/missing |
| switch_root | /sbin/init |
| rescue | reason |
| rescue_timeout | bootloader |
| panic | text |

**Linux markers (QEMU only).** In Linux, `altura-boottest` (5.3) writes `ALTURA-BT <key> <value>`
to `/dev/ttyAMA0`, using the same protocol as scripts/altura/boottest.py MARK_RE. Keys:

- kernel, os_release, boot_env, root_source, cmdline_overlay, systemd_ready, failed_units;
- lxc_android: the state is recorded as-is, never hidden; container_guard: pass/refused + reason;
- selinux;
- ro_parts: the list of protected partitions with their `/sys/class/block/<p>/ro`;
- compositor: backend and renderer;
- session: altura|phosh;
- shell_ready: layout=phone;
- shell_alive, done.

### 4.7 `build-info.json` (release asset, written by release_assets.py)

```json
{"name": "Altura OS Mobile for Huawei Y9 2019", "version": "1.0", "tag": "altura-os-y9-1.0",
 "boot_tested_on_phone": false,
 "boot_test_result": "Not tested on any phone. ...",
 "kernel": {"release": "4.9.148-altura-os", "file": "...", "size": 0, "sha256": "...",
            "source_commit": "259fed3e43b6edada452e43cf008da7c86160277",
            "toolchain_commit": "a9b70fc1b59747d1334677e539b2ef4c752a59a1",
            "initramfs_compression": "gz",
            "patches": ["0001-init-run-built-in-initramfs-despite-skip_initramfs.patch",
                        "0002-mtd-hisi_nve-refuse-all-NV-writes.patch"]},
 "initramfs": {"file": "AlturaOS-Mobile-Y9-1.0-initramfs.cpio", "size": 0, "sha256": "...", "pins": "..."},
 "rootfs": {"size": 6442450944, "sha256": "...", "snapshot": "http://releases.droidian.org/snapshots/101.20261023",
            "key": "F5E431F127AFEA50AB6C37037AC7CFDDA43098E0",
            "android_image": {"package": "android-system-gsi-28", "version": "...", "deb_sha256": "94b24129..."}},
 "qemu": {"...": "copied from qemu-results.json"},
 "workflow_run": "https://github.com/<owner>/<repo>/actions/runs/<id>"}
```

### 4.8 `qemu-results.json` (V produces it; release_assets.py consumes it)

```json
{"format": 1,
 "initramfs_scenarios": {"S1": "pass", "...": "...", "S14": "pass"},
 "protected_partitions_unchanged": true,
 "kernel49_skip_initramfs": "pass|fail",
 "kernel49_cgroup_devices": "pass|fail",
 "boot": {"kernel": "6.12.x (Debian, QEMU only)", "systemd_state": "running|degraded",
          "failed_units": ["..."], "lxc_android": "failed (no real vendor)", "compositor": "drm/pixman",
          "altura_shell_layout": "phone", "shell_alive": true, "phosh_session": "pass|fail",
          "screenshots": ["qemu-altura-phone.png", "qemu-phosh.png"],
          "userdata_outside_altura_unchanged": true, "f2fs_fsck_clean_after_shutdown": true,
          "protected_partitions_unchanged": true, "protected_partitions_ro_in_guest": true},
 "boot49": {"systemd_state": "running|degraded|failed", "target": "multi-user|altura-safe", "blocking": true}}
```

### 4.9 Workflow artifacts (names are the contract between jobs)

| artifact | producer | contents |
|---|---|---|
| y9os-initramfs | initramfs-build job | AlturaOS-Mobile-Y9-1.0-initramfs.cpio, initramfs-manifest.txt, tests-modules.cpio (test only), AlturaOS-Mobile-Y9-1.0-planb-recovery_ramdisk.img (artifact only, never released) |
| y9os-initramfs-test | initramfs-test job | initramfs-test.json, serial logs |
| y9os-kernel | kernel job | AlturaOS-Mobile-Y9-1.0-kernel.img, config-4.9.148-altura-os, kernel-build.json, halium-check.txt, header-compare.md, System.map, embedded-initramfs.gz (.lz4 only if RD_GZIP were off), altura-y9-os-1.0-changes.tar.gz |
| y9os-qemu49 | qemu49 job | Image-4.9-qemu (test only, never released), kernel49-test.json, serial logs |
| y9os-rootfs | rootfs job | rootfs.img.zst, home.img.zst, rootfs-packages.txt, rootfs-debs.sha256, rootfs-check.json (compression-level 0) |
| y9os-boottest | boottest job | qemu-results.json, qemu-altura-phone.png, qemu-phosh.png, serial logs (incl. the 4.9 P3 boot) |
| y9os-zips | zips job | all zips, altura-y9-pc.sh, installer-gate.txt |
