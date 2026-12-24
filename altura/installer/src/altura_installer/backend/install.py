"""The installation itself: partition, format, copy, configure, bootloader, cleanup.

Runs as root (altura-install-helper through pkexec, or altura-autoinstall). Every command goes
through Runner (log file + dry-run). Progress is reported through Runner.emit as
{"step", "fraction" (whole installation, 0..1), "message"}.
"""
from __future__ import annotations

import glob
import os
import re
import shutil
import time

from ..plan import Plan
from ..probe import parse_sfdisk, partition_path
from . import config
from .layout import Layout, match_new_partitions
from .runner import Runner, StepError

TARGET = "/mnt/altura-target"
# live-boot keeps the boot medium at /run/live/medium; the image file is live/filesystem.squashfs
# on it (the same file is mounted read-only at /run/live/rootfs/filesystem.squashfs/)
SQUASHFS_CANDIDATES = ["/run/live/medium/live/filesystem.squashfs",
                       "/run/live/findiso/live/filesystem.squashfs"]
ROOTFS_DIR_CANDIDATES = ["/run/live/rootfs/filesystem.squashfs"]
DEBS_DIR = "/usr/share/altura/installer/debs"
# whole-installation fraction at the start of each step
STEP_RANGES = {"partition": (0.00, 0.04), "format": (0.04, 0.07), "copy": (0.07, 0.72),
               "configure": (0.72, 0.88), "bootloader": (0.88, 0.97), "cleanup": (0.97, 1.0)}
BOOTTEST_MARKER = "/etc/altura/boottest"


def find_source() -> tuple[str, str]:
    """("squashfs", path) or ("dir", path) of the live root file system."""
    for p in SQUASHFS_CANDIDATES:
        if os.path.isfile(p):
            return "squashfs", p
    for p in ROOTFS_DIR_CANDIDATES:
        if os.path.isdir(os.path.join(p, "usr")):
            return "dir", p
    raise StepError("The Altura OS system image was not found (is this the live system?).")


def parse_unsquashfs_percent(line: str) -> float | None:
    """unsquashfs -percentage prints bare numbers (0..100), one per update."""
    m = re.fullmatch(r"\s*(\d{1,3})\s*", line)
    if m and int(m.group(1)) <= 100:
        return int(m.group(1)) / 100.0
    m = re.search(r"\]\s+\d+/\d+\s+(\d{1,3})%", line)  # progress-bar format
    if m:
        return int(m.group(1)) / 100.0
    return None


def parse_rsync_progress2(line: str) -> float | None:
    """rsync --info=progress2: '  1,234,567  45%   10.00MB/s  0:00:12 (xfr#1, to-chk=2/9)'."""
    m = re.search(r"\s(\d{1,3})%\s", line + " ")
    return int(m.group(1)) / 100.0 if m else None


class Installer:
    def __init__(self, plan: Plan, layout: Layout, runner: Runner, *, ram_bytes: int = 0,
                 source: tuple[str, str] | None = None, target: str = TARGET,
                 esp_mode: str = "mount", test_mode: bool = False,
                 have_efivars: bool | None = None):
        self.plan = plan
        self.layout = layout
        self.r = runner
        self.ram = ram_bytes
        self.source = source
        self.T = target
        self.uefi = layout.firmware == "uefi"
        self.esp_mode = esp_mode          # "mount" | "mtools" (loop test without vfat driver)
        self.test_mode = test_mode
        self.root_dev = layout.root_path
        self.esp_dev = layout.esp_path
        self.mounted: list[str] = []
        self.policy_rc = False
        self.grub_check: dict = {}
        self.root_uuid: str | None = None
        if have_efivars is None:
            d = "/sys/firmware/efi/efivars"
            have_efivars = os.path.isdir(d) and bool(os.listdir(d))
        self.have_efivars = bool(have_efivars) and self.uefi

    # ---- helpers --------------------------------------------------------------------------------
    def t(self, path: str) -> str:
        return os.path.join(self.T, path.lstrip("/"))

    def progress(self, step: str, within: float, message: str):
        lo, hi = STEP_RANGES[step]
        self.r.emit(step, lo + (hi - lo) * max(0.0, min(1.0, within)), message)

    def chroot(self, argv, **kw):
        return self.r.run(argv, chroot=self.T, **kw)

    def mount(self, args, where):
        self.r.run(["mount"] + list(args) + [where])
        self.mounted.append(where)

    def read_target(self, path: str, default: str = "") -> str:
        if self.r.dry_run:
            return default
        try:
            with open(self.t(path), encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            return default

    def uuid_of(self, dev: str) -> str:
        if self.r.dry_run:
            return "DRYRUN-UUID-" + os.path.basename(dev)
        out = self.r.run(["blkid", "-p", "-s", "UUID", "-o", "value", dev], capture=True).stdout
        uuid = (out or "").strip()
        if not uuid:
            raise StepError(f"Could not read the file system ID of {dev}.")
        return uuid

    # ---- steps ----------------------------------------------------------------------------------
    def step_partition(self):
        lay = self.layout
        self.progress("partition", 0, "Preparing the disk")
        if lay.mode == "partition":
            if lay.retype:
                self.r.run(["sfdisk", "--part-type", lay.disk, str(lay.retype[0]), lay.retype[1]])
            self.settle(lay.disk)
            return
        if lay.wipe:
            self.r.run(["wipefs", "-a", "-f", lay.disk])
        self.r.run(lay.sfdisk_argv(), input=lay.sfdisk_script())
        self.settle(lay.disk)
        out = self.r.run(["sfdisk", "--json", lay.disk], capture=True,
                         dry_output=self._dry_sfdisk()).stdout
        table = parse_sfdisk(out)
        if not table:
            raise StepError("The new partition table could not be read back.")
        found = match_new_partitions(lay, table)
        for p in lay.new_parts:
            if p.role not in found:
                raise StepError(f"The new {p.role} partition was not found after partitioning.")
        self.root_dev = found["root"]
        if "esp" in found:
            self.esp_dev = found["esp"]
        self.ensure_nodes([self.root_dev] + ([self.esp_dev] if self.esp_dev else []))
        self.progress("partition", 1, "Partitions created")

    def _dry_sfdisk(self) -> str:
        """sfdisk --json output that the dry run pretends to read back."""
        import json
        parts, n = [], self.layout.next_number - 1
        for p in self.layout.new_parts:
            n += 1
            parts.append({"node": partition_path(self.layout.disk, n),
                          "start": (p.start_bytes or 0) // 512, "size": (p.size_bytes or 0) // 512})
        return json.dumps({"partitiontable": {"label": self.layout.label, "sectorsize": 512,
                                              "partitions": parts}})

    def settle(self, disk: str):
        self.r.run(["udevadm", "settle", "--timeout=30"], check=False)
        self.r.run(["partx", "-u", disk], check=False)
        self.r.run(["partx", "-a", disk], check=False)
        self.r.run(["udevadm", "settle", "--timeout=30"], check=False)

    def ensure_nodes(self, devs):
        """Wait for partition device nodes; create them from sysfs if udev did not (seen in
        containers without udev, e.g. the loop-device install test)."""
        if self.r.dry_run:
            return
        for dev in devs:
            for _ in range(20):
                if os.path.exists(dev):
                    break
                time.sleep(0.5)
            if os.path.exists(dev):
                continue
            name = os.path.basename(dev)
            sysdev = glob.glob(f"/sys/class/block/{name}/dev")
            if not sysdev:
                raise StepError(f"The partition {dev} did not appear.")
            with open(sysdev[0], encoding="ascii") as f:
                major, minor = f.read().strip().split(":")
            self.r.log(f"creating missing device node {dev} ({major}:{minor})")
            os.mknod(dev, 0o600 | 0o060000, os.makedev(int(major), int(minor)))

    def step_format(self):
        self.progress("format", 0, "Formatting")
        self.r.run(["wipefs", "-a", "-f", self.root_dev])
        self.r.run(["mkfs.ext4", "-F", "-q", "-L", "altura", self.root_dev])
        if self.esp_dev and self.layout.format_esp:
            self.r.run(["mkfs.vfat", "-F", "32", "-n", "EFI", self.esp_dev])
        self.progress("format", 1, "Formatted")

    def step_copy(self):
        self.progress("copy", 0, "Copying Altura OS")
        if not self.r.dry_run:
            os.makedirs(self.T, exist_ok=True)
        self.mount([self.root_dev], self.T)
        kind, path = self.source or find_source()
        self.r.log(f"source: {kind} {path}")
        last = [-1.0]

        def on_line(line, parser):
            f = parser(line)
            if f is not None and f - last[0] >= 0.01:
                last[0] = f
                self.progress("copy", f, f"Copying Altura OS ({int(f * 100)} %)")

        if kind == "squashfs":
            self.r.stream(["unsquashfs", "-f", "-percentage", "-d", self.T, path],
                          lambda ln: on_line(ln, parse_unsquashfs_percent))
        else:
            self.r.stream(["rsync", "-aHAXx", "--numeric-ids", "--info=progress2",
                           "--exclude=/proc/*", "--exclude=/sys/*", "--exclude=/dev/*",
                           "--exclude=/run/*", "--exclude=/tmp/*", path.rstrip("/") + "/",
                           self.T + "/"], lambda ln: on_line(ln, parse_rsync_progress2))
        for d in ("proc", "sys", "dev", "run", "tmp", "boot/efi", "mnt"):
            if not self.r.dry_run:
                os.makedirs(self.t(d), exist_ok=True)
        if not self.r.dry_run:
            os.chmod(self.t("tmp"), 0o1777)
        if self.esp_dev:
            if self.esp_mode == "mount":
                self.mount(["-t", "vfat", "-o", "umask=0077", self.esp_dev], self.t("/boot/efi"))
            elif self.layout.esp_path and not self.layout.format_esp:
                # mtools mode with a reused ESP: start from its current contents
                self.r.run(["mcopy", "-s", "-n", "-i", self.esp_dev, "::/*", self.t("/boot/efi")],
                           check=False)
        self.progress("copy", 1, "Altura OS copied")

    def bind_mounts(self):
        for src, dst in (("/dev", "/dev"), ("/dev/pts", "/dev/pts"), ("/proc", "/proc"),
                         ("/sys", "/sys"), ("/run", "/run")):
            self.mount(["--bind", src], self.t(dst))
        if self.have_efivars:
            self.mount(["--bind", "/sys/firmware/efi/efivars"], self.t("/sys/firmware/efi/efivars"))
        # no services may start inside the chroot (package scripts)
        self.r.write_file(self.t("/usr/sbin/policy-rc.d"), "#!/bin/sh\nexit 101\n", 0o755)
        self.policy_rc = True

    def step_configure(self):
        p = self.plan
        self.progress("configure", 0, "Setting up the system")
        self.bind_mounts()
        # file systems
        root_uuid = self.root_uuid = self.uuid_of(self.root_dev)
        esp_uuid = self.uuid_of(self.esp_dev) if self.esp_dev else None
        swap = p.swap == "file"
        self.r.write_file(self.t("/etc/fstab"), config.fstab(root_uuid, esp_uuid, swap))
        if swap:
            size = config.swap_size(self.ram)
            self.r.run(["fallocate", "-l", str(size), self.t("/swapfile")])
            if not self.r.dry_run:
                os.chmod(self.t("/swapfile"), 0o600)
            self.r.run(["mkswap", self.t("/swapfile")])
        self.progress("configure", 0.1, "Computer name and language")
        # name, language, keyboard, time zone
        self.r.write_file(self.t("/etc/hostname"), p.hostname + "\n")
        self.r.write_file(self.t("/etc/hosts"), config.hosts(p.hostname))
        self.r.write_file(self.t("/etc/locale.gen"),
                          config.locale_gen(self.read_target("/etc/locale.gen"), p.locale))
        self.chroot(["locale-gen"])
        self.r.write_file(self.t("/etc/default/locale"), config.default_locale(p.locale))
        self.r.write_file(self.t("/etc/default/keyboard"),
                          config.default_keyboard(p.keyboard.layout, p.keyboard.variant))
        self.chroot(["setupcon", "--save-only"], check=False)
        labwc_env = "/etc/xdg/labwc/environment"
        if self.r.dry_run or os.path.exists(self.t(labwc_env)):
            self.r.write_file(self.t(labwc_env), config.labwc_environment(
                self.read_target(labwc_env), p.keyboard.layout, p.keyboard.variant))
        self.r.symlink(f"/usr/share/zoneinfo/{p.timezone}", self.t("/etc/localtime"))
        self.r.write_file(self.t("/etc/timezone"), p.timezone + "\n")
        # users: remove the live user, create the real one
        self.progress("configure", 0.25, "Creating your account")
        if self.r.dry_run or "\naltura:" in "\n" + self.read_target("/etc/passwd"):
            self.chroot(["userdel", "--force", "--remove", "altura"], check=False)
            self.r.remove(self.t("/home/altura"))
        groups = config.user_groups(self.read_target("/etc/group", "sudo:x:27:\n"))
        argv = ["useradd", "--create-home", "--shell", "/bin/bash", "--user-group"]
        if p.user.full_name:
            argv += ["--comment", p.user.full_name]
        if groups:
            argv += ["--groups", ",".join(groups)]
        self.chroot(argv + [p.user.username])
        self.chroot(["chpasswd"], input=f"{p.user.username}:{p.user.password}\n", secret_input=True)
        self.chroot(["passwd", "-l", "root"], check=False)
        self.chroot(["su", "-", p.user.username, "-c", "xdg-user-dirs-update"], check=False,
                    timeout=120)
        # login screen: automatic login only if chosen
        self.r.write_file(self.t("/etc/greetd/config.toml"),
                          config.greetd_config(p.user.username if p.user.autologin else None))
        # live-only packages and files
        self.progress("configure", 0.4, "Removing the live system parts")
        self.remove_live_parts()
        # identity of this installation
        self.r.write_file(self.t("/etc/machine-id"), "")
        self.r.remove(self.t("/var/lib/dbus/machine-id"))
        self.chroot(["systemd-machine-id-setup"], check=False)
        self.r.symlink("/etc/machine-id", self.t("/var/lib/dbus/machine-id"))
        if self.r.dry_run or os.path.exists(self.t("/usr/sbin/sshd")):
            for k in glob.glob(self.t("/etc/ssh/ssh_host_*")):
                self.r.remove(k)
            self.chroot(["ssh-keygen", "-A"], check=False)
        if self.test_mode:
            self.r.write_file(self.t(BOOTTEST_MARKER), "installed-system boot test\n")
        # initramfs (the image has none for the installed kernel; live-boot is gone now)
        self.progress("configure", 0.6, "Preparing the start of the system")
        kvers = sorted(os.listdir(self.t("/lib/modules"))) if not self.r.dry_run and \
            os.path.isdir(self.t("/lib/modules")) else ["KVER"]
        for kv in kvers:
            mode = "-u" if os.path.exists(self.t(f"/boot/initrd.img-{kv}")) else "-c"
            self.chroot(["update-initramfs", mode, "-k", kv])
        self.progress("configure", 1, "System set up")

    def remove_live_parts(self):
        status = self.read_target("/var/lib/dpkg/status", "Package: live-boot\nStatus: install ok installed\n")
        installed = set(re.findall(r"^Package: (\S+)\nStatus: install ok installed", status, re.M))
        purge = [pkg for pkg in config.LIVE_PACKAGES if pkg in installed]
        if purge:
            self.chroot(["apt-get", "-y", "-q", "purge"] + purge,
                        env={"DEBIAN_FRONTEND": "noninteractive"})
        for f in config.LIVE_ONLY_FILES:
            self.r.remove(self.t(f))
        for pat in config.LIVE_ONLY_GLOBS:
            for f in glob.glob(self.t(pat)):
                self.r.remove(f)
        self.chroot(["systemctl", "disable", "altura-live-installer.service",
                     "altura-autoinstall.service"], check=False)

    def step_bootloader(self):
        self.progress("bootloader", 0, "Installing the boot loader")
        pkg = "grub-efi-amd64" if self.uefi else "grub-pc"
        debs = sorted(glob.glob(self.t(f"{DEBS_DIR}/{pkg}_*.deb"))) if not self.r.dry_run \
            else [self.t(f"{DEBS_DIR}/{pkg}_DRYRUN.deb")]
        if self.uefi:
            sel = "grub-efi-amd64 grub2/update_nvram boolean true\n"
        else:
            sel = (f"grub-pc grub-pc/install_devices multiselect {self.disk_id()}\n"
                   "grub-pc grub-pc/install_devices_empty boolean false\n")
        self.chroot(["debconf-set-selections"], input=sel)
        if debs:
            self.chroot(["dpkg", "-i", "/" + os.path.relpath(debs[-1], self.T)])
        elif not os.path.exists(self.t(f"/usr/lib/grub/{'x86_64-efi' if self.uefi else 'i386-pc'}")):
            raise StepError(f"The boot loader package {pkg} is missing from the image.")
        self.r.remove(self.t(os.path.dirname(DEBS_DIR)))  # /usr/share/altura/installer
        # boot menu settings: always visible for 5 s, other systems listed, Altura theme
        self.progress("bootloader", 0.3, "Boot menu settings")
        self.fix_grub_defaults()
        theme = self.r.dry_run or os.path.exists(self.t(config.GRUB_THEME))
        extra = "altura.boottest=1 console=ttyS0,115200 console=tty0" if self.test_mode else ""
        self.r.write_file(self.t(config.GRUB_DROPIN), config.grub_dropin(theme, extra, self.test_mode))
        self.progress("bootloader", 0.45, "Installing GRUB")
        if self.uefi:
            argv = ["grub-install", "--target=x86_64-efi", "--efi-directory=/boot/efi",
                    "--bootloader-id=altura", "--recheck"]
            if not self.have_efivars:
                argv.append("--no-nvram")
            self.chroot(argv)
            self.efi_fallback()
        else:
            self.chroot(["grub-install", "--target=i386-pc", "--recheck", self.layout.disk])
        self.progress("bootloader", 0.75, "Writing the boot menu")
        made = self.ensure_by_uuid()
        try:
            self.chroot(["update-grub"])
        finally:
            if made:
                os.unlink(made)
        cfg = self.read_target("/boot/grub/grub.cfg")
        self.grub_check = config.check_grub_cfg(cfg) if cfg else {}
        self.r.log(f"grub.cfg check: {self.grub_check}")
        if cfg and not self.grub_check.get("ok"):
            raise StepError("The boot menu was written without the 5-second menu "
                            f"({self.grub_check}).")
        if cfg and not self.grub_check.get("root_by_uuid"):
            raise StepError("The boot menu does not find the system by its file system ID "
                            "(root=UUID=...).")
        if self.have_efivars:
            out = self.r.run(["efibootmgr"], check=False, capture=True).stdout or ""
            if "altura" not in out.lower():
                self.r.log("warning: no 'altura' entry in efibootmgr output (the firmware may "
                           "still start EFI/BOOT/BOOTX64.EFI)")
        if self.esp_mode == "mtools" and self.esp_dev:
            self.r.run(["mcopy", "-s", "-o", "-i", self.esp_dev]
                       + sorted(glob.glob(self.t("/boot/efi/*"))) + ["::/"])
        self.progress("bootloader", 1, "Boot loader installed")

    def ensure_by_uuid(self):
        """grub-mkconfig writes root=UUID=... only if /dev/disk/by-uuid/<uuid> exists (udev
        makes it); without it, it writes root=/dev/sdXN, which breaks when disks are renumbered.
        Create the missing link (only seen without udev, e.g. in the loop-device test)."""
        if self.r.dry_run or not self.root_uuid:
            return None
        link = f"/dev/disk/by-uuid/{self.root_uuid}"
        if os.path.exists(link):
            return None
        os.makedirs("/dev/disk/by-uuid", exist_ok=True)
        os.symlink(self.root_dev, link)
        self.r.log(f"created missing {link} -> {self.root_dev} (removed after update-grub)")
        return link

    def disk_id(self) -> str:
        """Stable /dev/disk/by-id name of the target disk for grub-pc's debconf answer."""
        for link in sorted(glob.glob("/dev/disk/by-id/*")):
            if "-part" in link or link.split("/")[-1].startswith(("wwn-", "nvme-eui")):
                continue
            try:
                if os.path.realpath(link) == os.path.realpath(self.layout.disk):
                    return link
            except OSError:
                pass
        return self.layout.disk

    def fix_grub_defaults(self):
        """Report (and neutralize) settings in /etc/default/grub* that would hide the menu."""
        files = [self.t("/etc/default/grub")] + sorted(glob.glob(self.t("/etc/default/grub.d/*.cfg")))
        for f in files:
            if self.r.dry_run or not os.path.isfile(f):
                continue
            with open(f, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            bad = config.find_menu_hiders(text)
            if bad:
                self.r.log(f"{f}: settings that hide the boot menu (overridden): {bad}")
        # Debian's default file sets GRUB_DISABLE_OS_PROBER=true; our drop-in (sourced last)
        # sets false, so Windows on the same PC is listed.

    def efi_fallback(self):
        """Copy GRUB to EFI/BOOT/BOOTX64.EFI (the path firmware starts when it has no boot entry)
        only if nothing is there yet, so Windows' copy is never replaced."""
        efi = self.t("/boot/efi/EFI")
        src = os.path.join(efi, "altura", "grubx64.efi")
        boot_dir = None
        if not self.r.dry_run and os.path.isdir(efi):
            for d in os.listdir(efi):
                if d.lower() == "boot":
                    boot_dir = os.path.join(efi, d)
        if boot_dir:
            for f in os.listdir(boot_dir):
                if f.lower() == "bootx64.efi":
                    self.r.log(f"EFI fallback {boot_dir}/{f} exists; left alone")
                    return
        dst_dir = boot_dir or os.path.join(efi, "BOOT")
        self.r.commands.append(f"copy {src} -> {dst_dir}/BOOTX64.EFI")
        if self.r.dry_run:
            return
        os.makedirs(dst_dir, exist_ok=True)
        shutil.copyfile(src, os.path.join(dst_dir, "BOOTX64.EFI"))
        self.r.log(f"EFI fallback copied to {dst_dir}/BOOTX64.EFI")

    def step_cleanup(self, ok: bool = True):
        if ok:
            self.progress("cleanup", 0, "Finishing")
        if self.policy_rc:
            self.r.remove(self.t("/usr/sbin/policy-rc.d"))
            self.policy_rc = False
        if ok and not self.r.dry_run and self.r.log_path and os.path.isdir(self.t("/var/log")):
            try:
                shutil.copyfile(self.r.log_path, self.t("/var/log/altura-installer.log"))
                os.chmod(self.t("/var/log/altura-installer.log"), 0o600)
            except OSError as e:
                self.r.log(f"could not copy the log: {e}")
        self.r.run(["sync"], check=False)
        self.unmount_all()
        if ok:
            self.progress("cleanup", 1, "Finished")

    def unmount_all(self):
        if not self.mounted:
            return
        r = self.r.run(["umount", "-R", self.T], check=False)
        if r.returncode != 0:
            self.r.run(["umount", "-R", "-l", self.T], check=False)
        self.mounted = []

    # ---- all ------------------------------------------------------------------------------------
    def run(self) -> bool:
        steps = [self.step_partition, self.step_format, self.step_copy, self.step_configure,
                 self.step_bootloader]
        try:
            for s in steps:
                s()
            self.step_cleanup(ok=True)
        except (StepError, OSError) as e:
            msg = str(e) if isinstance(e, StepError) else f"{e.__class__.__name__}: {e}"
            self.r.log(f"ERROR: {msg}")
            try:
                self.step_cleanup(ok=False)
            except Exception as e2:  # noqa: BLE001 - cleanup must not hide the first error
                self.r.log(f"cleanup after error failed: {e2}")
            self.r.emit("error", 0.0, msg, log=self.r.log_path)
            return False
        self.r.emit("done", 1.0, "Altura OS is installed.", grub=self.grub_check)
        return True
