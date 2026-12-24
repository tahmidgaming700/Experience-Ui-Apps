"""Partition layout for each install mode x firmware (pure: builds sfdisk scripts, runs nothing).

erase       UEFI: new GPT, ESP 512 MiB (vfat "EFI") + root ext4 (rest). BIOS: new msdos (MBR)
            table with one primary root partition marked active (bootable), like Debian's
            installer and Altura OS 1.0; only disks of 2 TiB or more (too big for msdos) get GPT
            with a 1 MiB bios_grub partition. Some legacy BIOS/CSM firmware does not start a GPT
            disk (or one without an active partition), so msdos is the safe choice there.
free_space  new partitions inside one free region, 1 MiB aligned: an ESP only if UEFI and the
            disk has none (an existing ESP is reused), a 1 MiB bios_grub only if BIOS on a GPT
            disk without one, then root (rest of the region). On msdos tables a primary
            partition is used (a logical one inside the extended partition).
partition   no new partitions: the chosen partition is reformatted as root; UEFI reuses the
            disk's ESP (refused if there is none), BIOS on GPT needs a bios_grub partition.

Other partitions are never touched: free_space only appends (sfdisk --append), partition only
changes the chosen partition's type code.
"""
from __future__ import annotations

import dataclasses

from ..plan import MIN_DISK_BYTES, Plan
from ..probe import BIOS_GRUB_GUID, EXTENDED_MBR_TYPES, MIB

ESP_SIZE = 512 * MIB
BIOS_GRUB_SIZE = 1 * MIB
GPT_TYPES = {"esp": "C12A7328-F81F-11D2-BA4B-00A0C93EC93B",
             "bios_grub": "21686148-6449-6E6F-744E-656564454649",
             "root": "4F68BCE3-E8CD-4DB1-96E7-FBCAF984B709"}  # Linux root (x86-64)
MBR_TYPES = {"esp": "ef", "root": "83"}
NAMES = {"esp": "EFI", "bios_grub": "BIOS boot", "root": "Altura OS"}
# smallest ESP we reuse (Windows makes 100 MiB ones; GRUB needs a few MiB)
MIN_REUSED_ESP = 32 * MIB
# msdos tables address at most 2^32 sectors of 512 bytes; bigger disks get GPT (BIOS erase)
MSDOS_MAX_BYTES = 2 ** 32 * 512


class LayoutError(ValueError):
    """The plan cannot be carried out on this disk; the message is shown to the user."""


@dataclasses.dataclass
class NewPart:
    role: str            # esp | bios_grub | root
    start_bytes: int | None
    size_bytes: int | None   # None = rest of the disk


@dataclasses.dataclass
class Layout:
    mode: str
    disk: str
    firmware: str
    label: str                      # gpt | msdos (table after partitioning)
    wipe: bool = False              # erase the whole disk first
    new_label: bool = False         # write a new partition table
    new_parts: list = dataclasses.field(default_factory=list)
    root_path: str | None = None    # known up front (mode partition)
    esp_path: str | None = None     # reused ESP
    format_esp: bool = False        # True only for an ESP we create
    retype: tuple | None = None     # (partition number, type) for mode partition
    next_number: int = 1            # number the first new partition will most likely get
    boot_flag: bool = False         # msdos: mark the new root partition active (bootable)

    def sfdisk_script(self) -> str:
        lines = []
        if self.new_label:
            lines.append(f"label: {'gpt' if self.label == 'gpt' else 'dos'}")
            lines.append("")
        for p in self.new_parts:
            fields = []
            if p.start_bytes is not None:
                fields.append(f"start={p.start_bytes // MIB}MiB")
            if p.size_bytes is not None:
                fields.append(f"size={p.size_bytes // MIB}MiB")
            if self.label == "gpt":
                fields.append(f"type={GPT_TYPES[p.role]}")
                fields.append(f'name="{NAMES[p.role]}"')
            else:
                fields.append(f"type={MBR_TYPES[p.role]}")
                if self.boot_flag and p.role == "root":
                    fields.append("bootable")
            lines.append(", ".join(fields))
        return "\n".join(lines) + "\n"

    def sfdisk_argv(self) -> list[str]:
        if self.new_label:
            return ["sfdisk", "--wipe", "always", "--wipe-partitions", "always", self.disk]
        return ["sfdisk", "--append", "--wipe-partitions", "always", self.disk]


def _esp_on(disk: dict) -> dict | None:
    for p in disk.get("partitions", []):
        if p.get("is_esp"):
            return p
    return None


def _has_bios_grub(disk: dict) -> bool:
    return any((p.get("parttype") or "").lower() == BIOS_GRUB_GUID for p in disk.get("partitions", []))


def _check_reused_esp(esp: dict):
    if esp.get("fstype") not in ("vfat", None):
        raise LayoutError(f"The EFI system partition {esp['path']} is not formatted as FAT; "
                          "it is left alone. Choose \u201cErase disk\u201d or repair it first.")
    if esp.get("fstype") is None:
        raise LayoutError(f"The EFI system partition {esp['path']} has no file system; it is left "
                          "alone. Choose \u201cErase disk\u201d or repair it first.")
    if esp["size_bytes"] < MIN_REUSED_ESP:
        raise LayoutError(f"The EFI system partition {esp['path']} is too small.")


def plan_layout(plan: Plan, disk: dict, firmware: str, min_bytes: int = MIN_DISK_BYTES) -> Layout:
    """Layout for `plan` on probe disk entry `disk`. Raises LayoutError when impossible."""
    if disk.get("is_live_medium"):
        raise LayoutError("This disk holds the running live system; it cannot be used.")
    uefi = firmware == "uefi"
    if plan.mode == "erase":
        if disk["size_bytes"] < min_bytes:
            raise LayoutError("This disk is too small for Altura OS.")
        msdos = not uefi and disk["size_bytes"] < MSDOS_MAX_BYTES
        lay = Layout("erase", disk["path"], firmware, "msdos" if msdos else "gpt", wipe=True,
                     new_label=True)
        if uefi:
            lay.new_parts = [NewPart("esp", MIB, ESP_SIZE), NewPart("root", MIB + ESP_SIZE, None)]
            lay.format_esp = True
        elif msdos:
            # GRUB's core image goes into the gap between the MBR and the first partition (1 MiB)
            lay.new_parts = [NewPart("root", MIB, None)]
            lay.boot_flag = True
        else:
            lay.new_parts = [NewPart("bios_grub", MIB, BIOS_GRUB_SIZE),
                             NewPart("root", MIB + BIOS_GRUB_SIZE, None)]
        return lay

    if plan.mode == "free_space":
        region = None
        for r in disk.get("free_regions", []):
            if r["start_bytes"] == plan.free_region_start_bytes:
                region = r
        if region is None:
            raise LayoutError("The chosen free space no longer exists on this disk.")
        if region["size_bytes"] < min_bytes:
            raise LayoutError("The chosen free space is too small for Altura OS.")
        table = disk.get("partition_table")
        lay = Layout("free_space", disk["path"], firmware, table or "gpt", new_label=table is None)
        nums = [p.get("number") or 0 for p in disk.get("partitions", [])]
        lay.next_number = (max(nums) + 1) if nums else 1
        if lay.label == "msdos" and region.get("logical"):
            lay.next_number = max(lay.next_number, 5)
        cur = region["start_bytes"]
        end = region["start_bytes"] + region["size_bytes"]
        need = []
        if uefi:
            esp = _esp_on(disk)
            if esp:
                _check_reused_esp(esp)
                lay.esp_path = esp["path"]
            else:
                need.append(("esp", ESP_SIZE))
                lay.format_esp = True
        elif lay.label == "gpt" and not _has_bios_grub(disk):
            need.append(("bios_grub", BIOS_GRUB_SIZE))
        if lay.label == "msdos" and region.get("logical") and any(r == "esp" for r, _s in need):
            # the UEFI specification only requires firmware to find an ESP in the MBR's own four
            # entries; a logical partition (inside the extended one) may not be found
            raise LayoutError("This free space is inside an extended partition, and the new EFI "
                              "system partition that this PC needs must be a primary partition. "
                              "Use other free space or erase the disk instead.")
        if lay.label == "msdos" and not region.get("logical"):
            parts = disk.get("partitions", [])
            primaries = [p for p in parts if (p.get("number") or 0) <= 4]
            wanted = len(need) + 1
            if len(primaries) + wanted > 4:
                free = max(0, 4 - len(primaries))
                raise LayoutError(
                    "This disk uses an MBR partition table, which holds at most four primary "
                    f"partitions. It has {len(primaries)}, and Altura OS needs {wanted} new "
                    f"partition{'s' if wanted > 1 else ''} here ({free} free). Use other free "
                    "space or erase the disk instead.")
        if lay.label == "msdos" and region.get("logical"):
            cur += MIB  # room for the extended boot record of the logical partition
        for role, size in need:
            lay.new_parts.append(NewPart(role, cur, size))
            cur += size
            if lay.label == "msdos" and region.get("logical"):
                cur += MIB
        root_size = end - cur
        if root_size < min_bytes - ESP_SIZE - MIB:
            raise LayoutError("The chosen free space is too small for Altura OS.")
        lay.new_parts.append(NewPart("root", cur, root_size))
        return lay

    if plan.mode == "partition":
        part = None
        for p in disk.get("partitions", []):
            if p["path"] == plan.partition:
                part = p
        if part is None:
            raise LayoutError(f"The partition {plan.partition} is not on {disk['path']}.")
        if part.get("is_esp"):
            raise LayoutError("The EFI system partition cannot be used for Altura OS.")
        if (part.get("parttype") or "").lower() in EXTENDED_MBR_TYPES:
            raise LayoutError("An extended partition cannot be formatted.")
        if part.get("mountpoints"):
            raise LayoutError(f"{part['path']} is in use (mounted). Unmount it first.")
        if part["size_bytes"] < min_bytes:
            raise LayoutError("This partition is too small for Altura OS.")
        table = disk.get("partition_table") or "gpt"
        lay = Layout("partition", disk["path"], firmware, table, root_path=part["path"])
        if uefi:
            esp = _esp_on(disk)
            if not esp:
                raise LayoutError("This disk has no EFI system partition. Use free space or "
                                  "erase the disk instead.")
            _check_reused_esp(esp)
            lay.esp_path = esp["path"]
        elif table == "gpt" and not _has_bios_grub(disk):
            raise LayoutError("On this PC (legacy BIOS start) a GPT disk needs a small "
                              "\u201cBIOS boot\u201d partition, and this disk has none. Use free "
                              "space or erase the disk instead.")
        if part.get("number"):
            lay.retype = (part["number"], GPT_TYPES["root"] if table == "gpt" else MBR_TYPES["root"])
        return lay

    raise LayoutError(f"unknown mode {plan.mode}")


def match_new_partitions(layout: Layout, sfdisk_table: dict) -> dict:
    """After partitioning: map each new role to its partition node by start offset
    ({"esp": "/dev/sda1", "root": "/dev/sda2"}). sfdisk_table is probe.parse_sfdisk()."""
    ss = sfdisk_table["sectorsize"]
    found = {}
    by_start = {int(p["start"]) * ss: p for p in sfdisk_table["partitions"]}
    for np_ in layout.new_parts:
        if np_.start_bytes is not None and np_.start_bytes in by_start:
            found[np_.role] = by_start[np_.start_bytes]["node"]
    # erase mode: root has a known start too; anything still missing is an error for the caller
    return found
