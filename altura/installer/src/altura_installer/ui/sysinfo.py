"""What the Welcome page reads without root: power supply, Secure Boot, memory, disk sizes.
No GTK; every path can be redirected for the unit tests."""
from __future__ import annotations

import os
import re

POWER_DIR = "/sys/class/power_supply"
EFIVARS = "/sys/firmware/efi/efivars"
SECURE_BOOT_GUID = "8be4df61-93ca-11d2-aa0d-e098032b8c48"
SYS_BLOCK = "/sys/block"
LIVE_MEDIUM = "/run/live/medium"


def _read(path, default=None):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return default


def on_battery(power_dir=POWER_DIR):
    """True when running on battery, False when on mains, None when there is no battery (desktop
    PC, virtual machine) or nothing can be read."""
    try:
        names = sorted(os.listdir(power_dir))
    except OSError:
        return None
    batteries, mains = [], []
    for n in names:
        typ = _read(os.path.join(power_dir, n, "type"), "")
        if typ == "Battery":
            if _read(os.path.join(power_dir, n, "scope"), "") == "Device":
                continue  # mouse / keyboard battery
            batteries.append(_read(os.path.join(power_dir, n, "status"), ""))
        elif typ in ("Mains", "USB"):
            mains.append(_read(os.path.join(power_dir, n, "online"), ""))
    if not batteries:
        return None
    if any(m == "1" for m in mains):
        return False
    if mains and all(m == "0" for m in mains):
        return True
    return any(s == "Discharging" for s in batteries)


def secure_boot_enabled(efivars=EFIVARS):
    """True / False from the SecureBoot EFI variable, None on BIOS or when it cannot be read.
    The variable is 4 bytes of attributes followed by one byte (1 = enabled)."""
    path = os.path.join(efivars, f"SecureBoot-{SECURE_BOOT_GUID}")
    try:
        with open(path, "rb") as f:
            data = f.read(16)
    except OSError:
        return None
    if len(data) < 5:
        return None
    return data[4] == 1


def ram_bytes(meminfo="/proc/meminfo"):
    text = _read(meminfo, "") or ""
    for line in text.splitlines():
        if line.startswith("MemTotal:"):
            parts = line.split()
            try:
                return int(parts[1]) * 1024
            except (IndexError, ValueError):
                return None
    return None


def live_device(mounts="/proc/mounts", medium=LIVE_MEDIUM):
    """Kernel name of the disk the live system runs from ('sdb'), or None."""
    text = _read(mounts, "") or ""
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] == medium and parts[0].startswith("/dev/"):
            name = os.path.basename(parts[0])
            # /dev/sdb1 -> sdb, /dev/nvme0n1p1 -> nvme0n1, /dev/mmcblk0p1 -> mmcblk0
            m = re.match(r"^((?:nvme\d+n\d+)|(?:mmcblk\d+))(?:p\d+)?$", name)
            if m:
                return m.group(1)
            return name.rstrip("0123456789") or name
    return None


def largest_disk_bytes(sys_block=SYS_BLOCK, exclude=None):
    """Size of the biggest fixed or removable disk except loop/ram/zram/optical/live medium.
    None when /sys/block cannot be read."""
    try:
        names = os.listdir(sys_block)
    except OSError:
        return None
    best = 0
    for n in names:
        if n.startswith(("loop", "ram", "zram", "sr", "fd", "dm-", "md", "nbd")) or n == exclude:
            continue
        if "boot" in n or "rpmb" in n:
            continue
        sectors = _read(os.path.join(sys_block, n, "size"))
        try:
            size = int(sectors) * 512
        except (TypeError, ValueError):
            continue
        best = max(best, size)
    return best
