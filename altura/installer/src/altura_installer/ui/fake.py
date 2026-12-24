"""Development / screenshot mode: ALTURA_INSTALLER_FAKE=1 (or =error, =slow) makes the installer
window use the sample probe below and a fake helper that only prints progress lines. Nothing on
the computer is read with root rights or changed.

    python3 -m altura_installer.ui.fake --probe
    python3 -m altura_installer.ui.fake --install PLANFILE [--confirm-stdin]
                                                   (deletes PLANFILE like the helper)

Disk and model names are made up.
"""
from __future__ import annotations

import json
import os
import sys
import time

GB = 1000 ** 3
MB = 1000 ** 2
MiB = 1024 ** 2

SAMPLE_PROBE = {
    "firmware": "uefi",
    "live_device": "/dev/sdc",
    "ram_bytes": 8 * 1024 ** 3,
    "min_disk_bytes": 31138512896,
    "disks": [
        {
            "path": "/dev/sda", "model": "Example SSD 512", "size_bytes": 512110190592,
            "removable": False, "is_live_medium": False, "partition_table": "gpt",
            "partitions": [
                {"path": "/dev/sda1", "number": 1, "start_bytes": 1 * MiB, "size_bytes": 100 * MiB,
                 "fstype": "vfat", "label": "SYSTEM", "is_esp": True, "os": None},
                {"path": "/dev/sda2", "number": 2, "start_bytes": 101 * MiB, "size_bytes": 16 * MiB,
                 "fstype": None, "label": "", "is_esp": False, "os": None},
                {"path": "/dev/sda3", "number": 3, "start_bytes": 117 * MiB, "size_bytes": 300 * GB,
                 "fstype": "ntfs", "label": "Windows", "is_esp": False, "os": "Windows Boot Manager"},
                {"path": "/dev/sda4", "number": 4, "start_bytes": 117 * MiB + 300 * GB,
                 "size_bytes": 650 * MiB, "fstype": "ntfs", "label": "Recovery", "is_esp": False,
                 "os": None},
                {"path": "/dev/sda5", "number": 5, "start_bytes": 118 * MiB + 300 * GB + 650 * MiB,
                 "size_bytes": 60 * GB, "fstype": "ext4", "label": "Data", "is_esp": False, "os": None},
            ],
            "free_regions": [
                {"start_bytes": 119 * MiB + 360 * GB + 650 * MiB, "size_bytes": 151 * GB},
            ],
        },
        {
            "path": "/dev/sdb", "model": "Example HDD 1TB", "size_bytes": 1000204886016,
            "removable": False, "is_live_medium": False, "partition_table": None,
            "partitions": [],
            "free_regions": [{"start_bytes": 1 * MiB, "size_bytes": 1000204886016 - 2 * MiB}],
        },
        {
            "path": "/dev/sdc", "model": "Example USB Stick", "size_bytes": 16008609792,
            "removable": True, "is_live_medium": True, "partition_table": "msdos",
            "partitions": [
                {"path": "/dev/sdc1", "number": 1, "start_bytes": 0, "size_bytes": 2400 * MB,
                 "fstype": "iso9660", "label": "ALTURA_OS_1_1", "is_esp": False, "os": None},
            ],
            "free_regions": [],
        },
    ],
}

STEPS = [
    ("partition", 0.02, "Creating partitions on /dev/sda"),
    ("format", 0.06, "Formatting the new partitions (ext4, FAT32)"),
    ("copy", 0.10, "Copying files"),
    ("copy", 0.35, "Copying files (35 %)"),
    ("copy", 0.60, "Copying files (60 %)"),
    ("copy", 0.80, "Copying files (80 %)"),
    ("configure", 0.84, "Creating your user account"),
    ("configure", 0.88, "Setting language, keyboard and time zone"),
    ("bootloader", 0.93, "Installing GRUB for UEFI"),
    ("bootloader", 0.96, "Adding Windows Boot Manager to the boot menu"),
    ("cleanup", 0.99, "Unmounting"),
]


def mode():
    return os.environ.get("ALTURA_INSTALLER_FAKE", "")


def fake_probe() -> dict:
    return json.loads(json.dumps(SAMPLE_PROBE))


def emit(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def fake_install(plan_path: str, kind: str = "", confirm: bool = False) -> int:
    try:
        with open(plan_path, encoding="utf-8") as f:
            json.load(f)
    except (OSError, ValueError) as e:
        emit({"step": "error", "message": f"cannot read the plan: {e}", "log": "/tmp/altura-installer-fake.log"})
        return 1
    finally:
        try:
            os.unlink(plan_path)
        except OSError:
            pass
    delay = float(os.environ.get("ALTURA_INSTALLER_FAKE_DELAY", "0.6"))
    sys.stdout.write("fake helper: this is not a real installation\n")  # a non-JSON line on purpose
    if confirm:  # same protocol as the real helper's --confirm-stdin
        time.sleep(delay * 3)  # the real helper re-checks the disks here
        emit({"step": "confirm", "fraction": 0.0, "message": "waiting for the go-ahead"})
        if sys.stdin.readline().strip() != "go":
            emit({"step": "error", "message": "The installation was cancelled. Nothing on your disks was changed.",
                  "log": "/tmp/altura-installer-fake.log"})
            return 1
    for step, frac, msg in STEPS:
        if kind == "error" and step == "bootloader":
            emit({"step": "error", "message": "grub-install failed: cannot find EFI directory.",
                  "log": "/var/log/altura-installer.log"})
            return 1
        if kind == "hold" and step == "copy" and frac >= 0.6:
            time.sleep(3600)  # screenshot mode: stay in the middle of copying
        emit({"step": step, "fraction": frac, "message": msg})
        time.sleep(delay)
    emit({"step": "done", "fraction": 1.0, "message": "Altura OS is installed."})
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--probe"]:
        print(json.dumps(fake_probe()))
        return 0
    if len(argv) in (2, 3) and argv[0] == "--install" and argv[2:] in ([], ["--confirm-stdin"]):
        return fake_install(argv[1], mode(), confirm=len(argv) == 3)
    print("usage: fake --probe | --install PLANFILE [--confirm-stdin]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
