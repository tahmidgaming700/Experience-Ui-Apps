"""Hardware probe for the installer: disks, partitions, free space, firmware, live medium.

`altura-install-helper --probe` prints probe() as one JSON object (format in README.md). The
parse_* functions take the text output of lsblk / sfdisk / blkid / os-prober, so they can be
unit-tested without root; probe() runs the commands. Standard library only.

Sources:
  lsblk -J -b -o ...            disk/partition tree, model, size, removable, mount points
  sfdisk --json DISK            partition table type, start/size of every partition, usable area
                                (free regions are computed from it, aligned to 1 MiB)
  blkid -p -o export PART       file system type and label when lsblk has none (no udev data)
  os-prober                     names of other operating systems (optional)
  findmnt /run/live/medium      the live medium (that whole disk is never offered)
  /sys/firmware/efi             UEFI or BIOS; efivars SecureBoot-* for the Secure Boot state
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess

from .plan import MIN_DISK_BYTES

MIB = 1024 * 1024
GIB = 1024 * MIB
ALIGN = MIB
# free regions smaller than this are not reported (partition gaps from alignment etc.)
MIN_REGION_BYTES = 16 * MIB
LIVE_MEDIUM_MOUNT = "/run/live/medium"
LSBLK_COLUMNS = ("NAME,PATH,TYPE,SIZE,MODEL,RM,HOTPLUG,TRAN,RO,PTTYPE,FSTYPE,LABEL,PARTLABEL,"
                 "PARTTYPE,PARTN,MOUNTPOINTS,UUID,PKNAME")

ESP_GUID = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
BIOS_GRUB_GUID = "21686148-6449-6e6f-744e-656564454649"
MSR_GUID = "e3c9e316-0b5c-4db8-817d-f92df00215ae"
WIN_RECOVERY_GUID = "de94bba4-06d1-4d40-a16a-bfd50179d6ac"
EXTENDED_MBR_TYPES = {"5", "f", "85", "0x5", "0xf", "0x85"}
ESP_MBR_TYPES = {"ef", "0xef"}
SECURE_BOOT_VAR = "SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"


def _run(argv, timeout=60):
    """Run a probe command; return stdout text or None (command missing / failed)."""
    if not shutil.which(argv[0]):
        return None
    try:
        r = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def align_up(n: int, a: int = ALIGN) -> int:
    return -(-n // a) * a


def align_down(n: int, a: int = ALIGN) -> int:
    return n // a * a


def human_size(n: int) -> str:
    """1000-based like most disk labels: 256 GB, 512 MB."""
    for unit, f in (("TB", 10 ** 12), ("GB", 10 ** 9), ("MB", 10 ** 6), ("kB", 10 ** 3)):
        if n >= f:
            v = n / f
            return f"{v:.0f} {unit}" if v >= 10 else f"{v:.1f} {unit}"
    return f"{n} B"


# ---- parsers ----------------------------------------------------------------------------------
def parse_lsblk(text: str) -> list[dict]:
    """lsblk -J output -> list of top-level block devices (dicts, children kept)."""
    data = json.loads(text) if text else {}
    return list(data.get("blockdevices") or [])


def parse_sfdisk(text: str | None) -> dict | None:
    """sfdisk --json output -> {"label", "sectorsize", "firstlba", "lastlba", "partitions":
    [{"node","start","size","type","name"}]} or None (no partition table)."""
    if not text:
        return None
    try:
        pt = json.loads(text).get("partitiontable")
    except ValueError:
        return None
    if not pt:
        return None
    return {"label": pt.get("label"), "sectorsize": int(pt.get("sectorsize") or 512),
            "firstlba": pt.get("firstlba"), "lastlba": pt.get("lastlba"),
            "partitions": list(pt.get("partitions") or [])}


def parse_blkid_export(text: str | None) -> dict:
    """blkid -p -o export -> {"TYPE": "vfat", "LABEL": "...", ...}."""
    out = {}
    for line in (text or "").splitlines():
        k, sep, v = line.partition("=")
        if sep:
            out[k.strip()] = v.strip()
    return out


def parse_os_prober(text: str | None) -> dict:
    """os-prober lines 'DEV[@path]:Long name:Short:type' -> {DEV: Long name}."""
    out = {}
    for line in (text or "").splitlines():
        parts = line.strip().split(":")
        if len(parts) >= 2 and parts[0].startswith("/dev/"):
            dev = parts[0].split("@", 1)[0]
            name = parts[1] or (parts[2] if len(parts) > 2 else "")
            out.setdefault(dev, name or None)
    return out


def partition_number(path: str) -> int | None:
    m = re.search(r"(\d+)$", path or "")
    return int(m.group(1)) if m else None


def partition_path(disk: str, number: int) -> str:
    """'/dev/sda',1 -> '/dev/sda1'; '/dev/nvme0n1',1 -> '/dev/nvme0n1p1' (same for mmcblk, loop)."""
    sep = "p" if disk[-1:].isdigit() else ""
    return f"{disk}{sep}{number}"


def _norm_type(t) -> str:
    return str(t or "").strip().lower()


def is_esp_type(ptype) -> bool:
    t = _norm_type(ptype)
    return t == ESP_GUID or t in ESP_MBR_TYPES


def compute_free_regions(table: dict | None, disk_size: int) -> list[dict]:
    """Free, 1 MiB-aligned regions >= MIN_REGION_BYTES on a disk (bytes).

    No table: the whole disk minus 1 MiB at each end. GPT: inside firstlba..lastlba. msdos:
    gaps between primary/extended partitions and gaps inside the extended partition (those
    can only hold logical partitions; they are marked "logical": true)."""
    if table is None:
        start, end = ALIGN, align_down(disk_size - ALIGN)
        return [{"start_bytes": start, "size_bytes": end - start}] if end - start >= MIN_REGION_BYTES else []
    ss = table["sectorsize"]
    parts = table["partitions"]
    if table["label"] == "gpt":
        lo = int(table.get("firstlba") or 34) * ss
        hi = (int(table.get("lastlba") or (disk_size // ss - 34)) + 1) * ss
    else:
        lo, hi = ss, disk_size
    regions = []

    def gaps(lo_b, hi_b, used, logical):
        cur = lo_b
        for s, e in sorted(used):
            if s > cur:
                regions.append((cur, s, logical))
            cur = max(cur, e)
        if hi_b > cur:
            regions.append((cur, hi_b, logical))

    primaries, logicals, extended = [], [], None
    for p in parts:
        s = int(p["start"]) * ss
        e = s + int(p["size"]) * ss
        num = partition_number(p.get("node", "")) or 0
        if table["label"] != "gpt" and _norm_type(p.get("type")) in EXTENDED_MBR_TYPES:
            extended = (s, e)
            primaries.append((s, e))
        elif table["label"] != "gpt" and num >= 5:
            logicals.append((s, e))
        else:
            primaries.append((s, e))
    gaps(lo, hi, primaries, False)
    if extended:
        # a logical partition needs its EBR in front of it: keep 1 MiB of room
        gaps(extended[0], extended[1], [(s - ALIGN, e) for s, e in logicals], True)
    out = []
    for s, e, logical in regions:
        s2, e2 = align_up(s), align_down(e)
        if e2 - s2 >= MIN_REGION_BYTES:
            r = {"start_bytes": s2, "size_bytes": e2 - s2}
            if logical:
                r["logical"] = True
            out.append(r)
    return out


def build_disk(dev: dict, table: dict | None, blkid_info: dict, os_names: dict,
               live_disk: str | None) -> dict:
    """One disk entry of the probe result from its lsblk node, sfdisk table, blkid data
    ({partition path: blkid dict}) and os-prober names."""
    path = dev.get("path") or "/dev/" + dev["name"]
    size = int(dev.get("size") or 0)
    pttype = (table or {}).get("label") or dev.get("pttype")
    if pttype == "dos":
        pttype = "msdos"
    starts = {}
    if table:
        ss = table["sectorsize"]
        for p in table["partitions"]:
            starts[p.get("node")] = (int(p["start"]) * ss, int(p["size"]) * ss, p.get("type"),
                                     p.get("name"))
    parts = []
    for ch in dev.get("children") or []:
        if ch.get("type") not in ("part", None):
            continue
        ppath = ch.get("path") or "/dev/" + ch["name"]
        bi = blkid_info.get(ppath, {})
        start, psize, stype, sname = starts.get(ppath, (None, int(ch.get("size") or 0), None, None))
        ptype = ch.get("parttype") or stype
        fstype = ch.get("fstype") or bi.get("TYPE") or None
        number = ch.get("partn") or partition_number(ppath)
        mps = [m for m in (ch.get("mountpoints") or []) if m]
        parts.append({
            "path": ppath, "number": int(number) if number is not None else None,
            "start_bytes": start, "size_bytes": int(ch.get("size") or psize or 0),
            "fstype": fstype, "label": ch.get("label") or bi.get("LABEL") or ch.get("partlabel")
            or sname or "",
            "parttype": _norm_type(ptype) or None,
            "is_esp": is_esp_type(ptype),
            "os": os_names.get(ppath),
            "mountpoints": mps,
        })
    parts.sort(key=lambda p: (p["start_bytes"] is None, p["start_bytes"] or 0, p["number"] or 0))
    whole_fs = dev.get("fstype") or blkid_info.get(path, {}).get("TYPE") or None
    if whole_fs and not table and not parts:
        free = []  # a file system (or RAID/LVM member) on the whole disk: no free space
    elif table or not parts:
        free = compute_free_regions(table, size)
    else:
        free = []
    mounted = sorted({m for n in [dev] + list(descendants(dev))
                      for m in (n.get("mountpoints") or []) if m})
    return {
        "path": path, "model": (dev.get("model") or "").strip() or "Disk",
        "size_bytes": size, "removable": bool(dev.get("rm") or dev.get("hotplug")),
        "transport": dev.get("tran"),
        "is_live_medium": live_disk is not None and path == live_disk,
        "partition_table": pttype if pttype in ("gpt", "msdos") else None,
        "whole_disk_fstype": whole_fs,
        "mountpoints": mounted,
        "partitions": parts,
        "free_regions": free,
    }


def candidate_disks(devices: list[dict], include_loop: bool = False) -> list[dict]:
    """Whole disks an installation could go to (no loop/rom/zram/read-only/empty devices;
    include_loop=True lets loop devices through, for the loop-device install test only)."""
    out = []
    types = ("disk", "loop") if include_loop else ("disk",)
    for d in devices:
        if d.get("type") not in types or d.get("ro") or not int(d.get("size") or 0):
            continue
        name = d.get("name") or ""
        if name.startswith(("zram", "ram", "fd", "sr")) or re.match(r"mmcblk\d+boot\d", name):
            continue
        out.append(d)
    return out


def descendants(dev: dict):
    """All nodes below a block device in the lsblk tree (partitions, and device-mapper/loop
    devices on them, e.g. the live ISO mapped by a multi-ISO boot stick)."""
    for ch in dev.get("children") or []:
        yield ch
        yield from descendants(ch)


def _path(n: dict) -> str:
    return n.get("path") or "/dev/" + n.get("name", "")


def parent_disk(devices: list[dict], node: str | None) -> str | None:
    """Whole-disk path that holds block device `node` (itself if it is a disk), looking through
    partitions and devices stacked on them."""
    if not node:
        return None
    for d in devices:
        if _path(d) == node or any(_path(ch) == node for ch in descendants(d)):
            return _path(d)
    return None


def secure_boot_state(efivars="/sys/firmware/efi/efivars") -> bool | None:
    """True/False from the SecureBoot EFI variable; None if unknown (BIOS or no efivars)."""
    try:
        with open(os.path.join(efivars, SECURE_BOOT_VAR), "rb") as f:
            data = f.read()
    except OSError:
        return None
    return bool(data[-1]) if len(data) >= 5 else None


def firmware_type(sysfs="/sys/firmware/efi") -> str:
    return "uefi" if os.path.isdir(sysfs) else "bios"


def ram_bytes(meminfo="/proc/meminfo") -> int:
    try:
        with open(meminfo, encoding="ascii") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0


def live_medium_source(findmnt_out: str | None) -> str | None:
    s = (findmnt_out or "").strip().splitlines()
    return s[0].strip() if s and s[0].strip().startswith("/dev/") else None


# ---- probe --------------------------------------------------------------------------------------
def probe(run=_run, firmware: str | None = None, live_mount: str = LIVE_MEDIUM_MOUNT,
          include_loop: bool = False) -> dict:
    devices = parse_lsblk(run(["lsblk", "-J", "-b", "-o", LSBLK_COLUMNS]) or "")
    live_src = live_medium_source(run(["findmnt", "-n", "-o", "SOURCE", "--", live_mount]))
    live_disk = parent_disk(devices, live_src)
    os_names = parse_os_prober(run(["os-prober"], timeout=120)) if os.geteuid() == 0 else {}
    disks = []
    for dev in candidate_disks(devices, include_loop):
        path = dev.get("path") or "/dev/" + dev["name"]
        table = parse_sfdisk(run(["sfdisk", "--json", path]))
        bi = {}
        if not table and not dev.get("fstype"):
            bi[path] = parse_blkid_export(run(["blkid", "-p", "-o", "export", path]))
        for ch in dev.get("children") or []:
            if not ch.get("fstype"):
                cpath = ch.get("path") or "/dev/" + ch["name"]
                bi[cpath] = parse_blkid_export(run(["blkid", "-p", "-o", "export", cpath]))
        disks.append(build_disk(dev, table, bi, os_names, live_disk))
    fw = firmware or firmware_type()
    return {"firmware": fw, "secure_boot": secure_boot_state() if fw == "uefi" else False,
            "live_device": live_disk, "ram_bytes": ram_bytes(), "disks": disks,
            "min_disk_bytes": MIN_DISK_BYTES}


def find_disk(probe_result: dict, path: str) -> dict | None:
    for d in probe_result.get("disks", []):
        if d["path"] == path:
            return d
    return None


def find_partition(disk: dict, path: str) -> dict | None:
    for p in disk.get("partitions", []):
        if p["path"] == path:
            return p
    return None


def usable_disks(probe_result: dict) -> list[dict]:
    """Disks the UI may offer for "erase": not the live medium, at least min size."""
    m = probe_result.get("min_disk_bytes", MIN_DISK_BYTES)
    return [d for d in probe_result.get("disks", [])
            if not d["is_live_medium"] and not d.get("mountpoints") and d["size_bytes"] >= m]


def usable_free_regions(disk: dict, min_bytes: int = MIN_DISK_BYTES) -> list[dict]:
    if disk.get("is_live_medium"):
        return []
    return [r for r in disk.get("free_regions", []) if r["size_bytes"] >= min_bytes]


def usable_partitions(disk: dict, min_bytes: int = MIN_DISK_BYTES) -> list[dict]:
    """Partitions that may be reformatted for "partition" mode (not ESP, not mounted, big enough)."""
    if disk.get("is_live_medium"):
        return []
    return [p for p in disk.get("partitions", [])
            if not p["is_esp"] and not p.get("mountpoints") and p["size_bytes"] >= min_bytes
            and _norm_type(p.get("parttype")) not in EXTENDED_MBR_TYPES]


def main():  # pragma: no cover - thin wrapper
    print(json.dumps(probe(), indent=1))


if __name__ == "__main__":  # pragma: no cover
    main()
