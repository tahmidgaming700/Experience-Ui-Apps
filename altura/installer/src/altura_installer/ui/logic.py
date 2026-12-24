"""Pure logic of the "Install Altura OS" window: no GTK here, so all of it is unit-tested.

- sizes in words (human_size)
- the requirement checks on the Welcome page (check_requirements)
- the proportional disk bar (disk_segments)
- which install options a disk offers and what each one erases (disk_options)
- the plan the UI hands to the helper (build_plan) and the summary in plain words (summarize)
- the progress parser for the helper's JSON lines (ProgressParser)

Field names follow the installer contract (probe JSON and plan JSON) documented in
altura/installer/README.md.
"""
from __future__ import annotations

import json
import math

from .. import plan as planmod
from ..probe import EXTENDED_MBR_TYPES

MIN_DISK_BYTES = planmod.MIN_DISK_BYTES        # 29 GiB
MIN_RAM_BYTES = int(3.5 * 1024 ** 3)           # warn below 3.5 GiB (a 4 GB PC reports ~3.7 GiB)
GiB = 1024 ** 3
MiB = 1024 ** 2

# helper steps, in the order the helper runs them, with the words the progress page shows
STEPS = (
    ("partition", "Preparing the disk"),
    ("format", "Formatting partitions"),
    ("copy", "Copying Altura OS"),
    ("configure", "Setting up your system"),
    ("bootloader", "Installing the boot menu"),
    ("cleanup", "Finishing"),
)
STEP_LABELS = dict(STEPS)
STEP_LABELS["done"] = "Done"
STEP_LABELS["error"] = "Something went wrong"
STEP_ORDER = {name: i for i, (name, _label) in enumerate(STEPS)}
STEP_ORDER["done"] = len(STEPS)
# once one of these steps has started the disk is being changed: no more cancelling
POINT_OF_NO_RETURN = "partition"

DEFAULT_LOG = "/var/log/altura-installer.log"


# ---- sizes -------------------------------------------------------------------------------------
def human_size(n) -> str:
    """Disk sizes the way disk makers and file managers print them (decimal units): 500 GB."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "?"
    if n < 0:
        n = 0
    units = ("bytes", "KB", "MB", "GB", "TB", "PB")
    if n < 1000:
        return f"{n} bytes"
    v = float(n)
    i = 0
    while v >= 1000 and i < len(units) - 1:
        v /= 1000.0
        i += 1
    if v >= 100:
        return f"{v:.0f} {units[i]}"
    s = f"{v:.1f}".rstrip("0").rstrip(".")
    return f"{s} {units[i]}"


def gib_text(n) -> str:
    """'29 GiB' style, for minimums that are defined in binary units."""
    v = int(n) / GiB
    s = f"{v:.1f}".rstrip("0").rstrip(".")
    return f"{s} GiB"


# ---- probe helpers -----------------------------------------------------------------------------
def usable_disks(probe: dict) -> list:
    """Disks the user may install to: never the live medium."""
    out = []
    for d in (probe or {}).get("disks") or []:
        if not isinstance(d, dict) or not d.get("path"):
            continue
        if d.get("is_live_medium") or (probe.get("live_device") and d.get("path") == probe.get("live_device")):
            continue
        out.append(d)
    return out


def min_bytes(probe: dict) -> int:
    try:
        v = int((probe or {}).get("min_disk_bytes") or MIN_DISK_BYTES)
    except (TypeError, ValueError):
        v = MIN_DISK_BYTES
    return v if v > 0 else MIN_DISK_BYTES


def partition_title(p: dict) -> str:
    """'Windows Boot Manager (/dev/sda3)', 'Data (/dev/sda5)', 'EFI system partition (/dev/sda1)'."""
    if p.get("os"):
        name = p["os"]
    elif p.get("is_esp"):
        name = "EFI system partition"
    elif p.get("label"):
        name = p["label"]
    elif p.get("fstype"):
        fs = {"vfat": "FAT32", "ntfs": "NTFS", "swap": "Swap"}.get(p["fstype"], p["fstype"])
        name = f"{fs} partition"
    else:
        name = "Unformatted partition"
    return f"{name} ({p.get('path', '?')})"


def partition_detail(p: dict) -> str:
    """'NTFS, 300 GB' / 'empty, 16 MB'."""
    fs = p.get("fstype")
    fs = {"vfat": "FAT32", "ntfs": "NTFS", "ext4": "ext4", "swap": "swap"}.get(fs, fs) if fs else "no file system"
    return f"{fs}, {human_size(p.get('size_bytes', 0))}"


def disk_title(d: dict) -> str:
    model = (d.get("model") or "").strip() or "Disk"
    return f"{model} ({d.get('path', '?')})"


# ---- Welcome page checks -----------------------------------------------------------------------
def check_requirements(largest_disk_bytes, ram_bytes, on_battery, secure_boot, min_disk=MIN_DISK_BYTES):
    """Return a list of (key, status, title, text) with status 'ok' | 'warn' | 'error' | 'info'.

    largest_disk_bytes: biggest disk that is not the live medium (None = unknown).
    ram_bytes: total memory (None = unknown). on_battery / secure_boot: True / False / None."""
    out = []
    if largest_disk_bytes is None:
        out.append(("disk", "info", "Disk space",
                    f"At least {gib_text(min_disk)} are needed. The disks are checked on the Disk step."))
    elif largest_disk_bytes >= min_disk:
        out.append(("disk", "ok", "Disk space",
                    f"A disk with {human_size(largest_disk_bytes)} was found ({gib_text(min_disk)} needed)."))
    else:
        out.append(("disk", "error", "Disk space",
                    f"No disk has {gib_text(min_disk)} or more. Altura OS cannot be installed on this computer."))
    if ram_bytes is None:
        out.append(("ram", "info", "Memory", "The amount of memory could not be read."))
    elif ram_bytes >= MIN_RAM_BYTES:
        out.append(("ram", "ok", "Memory", f"{gib_text(ram_bytes)} of memory."))
    else:
        out.append(("ram", "warn", "Memory",
                    f"Only {gib_text(ram_bytes)} of memory. Altura OS works best with 4 GB or more; "
                    "you can install anyway."))
    if on_battery:
        out.append(("power", "warn", "Power",
                    "This computer is running on battery. Plug in the charger so it does not switch off "
                    "while installing."))
    elif on_battery is False:
        out.append(("power", "ok", "Power", "Plugged in."))
    if secure_boot:
        out.append(("secureboot", "warn", "Secure Boot is on",
                    "Altura OS does not support Secure Boot yet. Turn Secure Boot off in the firmware "
                    "settings (press F2 or Del while the computer starts) or the installed system will "
                    "not start."))
    out.append(("internet", "ok", "Internet", "Not needed: everything is on this USB stick."))
    return out


def requirements_block(checks) -> bool:
    """True when a check makes installing impossible."""
    return any(status == "error" for _k, status, _t, _x in checks)


# ---- disk bar ----------------------------------------------------------------------------------
def disk_segments(disk: dict, min_fraction=0.03, ignore_free_below=16 * MiB):
    """Lay out the proportional bar of one disk.

    Returns a list of dicts sorted by position: {"kind": "partition"|"free", "path", "label",
    "detail", "start_bytes", "size_bytes", "x", "width"} where x/width are fractions of the bar
    (0..1, summing to 1). Tiny segments get at least min_fraction so they stay visible; the others
    shrink proportionally. Free regions below ignore_free_below (alignment gaps) are dropped."""
    size = max(int(disk.get("size_bytes") or 0), 1)
    items = []
    for p in disk.get("partitions") or []:
        try:
            start, length = int(p.get("start_bytes") or 0), int(p.get("size_bytes") or 0)
        except (TypeError, ValueError):
            continue
        if length <= 0:
            continue
        items.append({"kind": "partition", "path": p.get("path"), "label": partition_title(p),
                      "detail": partition_detail(p), "start_bytes": start, "size_bytes": length,
                      "is_esp": bool(p.get("is_esp")), "os": p.get("os")})
    for r in disk.get("free_regions") or []:
        try:
            start, length = int(r.get("start_bytes") or 0), int(r.get("size_bytes") or 0)
        except (TypeError, ValueError, AttributeError):
            continue
        if length < ignore_free_below:
            continue
        items.append({"kind": "free", "path": None, "label": "Free space",
                      "detail": human_size(length), "start_bytes": start, "size_bytes": length,
                      "is_esp": False, "os": None})
    if not items:
        return [{"kind": "free", "path": None, "label": "Free space", "detail": human_size(size),
                 "start_bytes": 0, "size_bytes": size, "x": 0.0, "width": 1.0, "is_esp": False,
                 "os": None}]
    items.sort(key=lambda s: s["start_bytes"])
    total = sum(s["size_bytes"] for s in items) or size
    raw = [s["size_bytes"] / total for s in items]
    n = len(items)
    min_fraction = min(min_fraction, 1.0 / n)
    small = [f < min_fraction for f in raw]
    fixed = min_fraction * sum(small)
    big_total = sum(f for f, s in zip(raw, small) if not s)
    widths = []
    for f, s in zip(raw, small):
        if s:
            widths.append(min_fraction)
        else:
            widths.append((1.0 - fixed) * f / big_total if big_total else 0.0)
    x = 0.0
    for s, w in zip(items, widths):
        s["x"] = x
        s["width"] = w
        x += w
    # absorb float error in the last segment
    items[-1]["width"] = max(0.0, 1.0 - items[-1]["x"])
    return items


def segment_roles(disk: dict, segments, mode=None, partition=None) -> list:
    """Colour role of every bar segment for the chosen install type: 'esp', 'os', 'other0'..,
    'free', 'new' (where Altura OS goes) or 'erase' (deleted by this choice)."""
    region = largest_free_region(disk) if mode == "free_space" else None
    has_parts = any(s["kind"] == "partition" for s in segments)
    out = []
    n = 0
    for seg in segments:
        if seg["kind"] == "free":
            if region and seg["start_bytes"] == region["start_bytes"]:
                out.append("new")
            elif mode == "erase" and not has_parts:
                out.append("new")
            else:
                out.append("free")
            continue
        if mode == "erase" or (mode == "partition" and seg.get("path") == partition):
            out.append("erase")
        elif seg.get("is_esp"):
            out.append("esp")
        elif seg.get("os"):
            out.append("os")
        else:
            out.append(f"other{n}")
            n += 1
    return out


def legend_text(seg: dict, role: str) -> str:
    text = f"{seg['label']} \u00b7 {seg['detail']}"
    if role == "erase":
        return text + " \u2014 will be erased"
    if role == "new":
        return text + " \u2014 for Altura OS"
    return text


# ---- options per disk --------------------------------------------------------------------------
def largest_free_region(disk: dict):
    best = None
    for r in disk.get("free_regions") or []:
        try:
            size = int(r.get("size_bytes") or 0)
            start = int(r.get("start_bytes") or 0)
        except (TypeError, ValueError, AttributeError):
            continue
        if best is None or size > best["size_bytes"]:
            best = {"start_bytes": start, "size_bytes": size}
    return best


def has_windows(disk: dict) -> bool:
    return any("windows" in (p.get("os") or "").lower() or (p.get("fstype") == "ntfs")
               for p in disk.get("partitions") or [])


def disk_options(disk: dict, minimum=MIN_DISK_BYTES) -> dict:
    """What the Disk page offers for one disk.

    {"erase": {"available", "erases": [partition dicts], "reason"},
     "free_space": {"available", "region": {...}|None, "reason"},
     "partition": {"available", "candidates": [partition dicts], "reason"}}"""
    size = int(disk.get("size_bytes") or 0)
    parts = [p for p in disk.get("partitions") or [] if isinstance(p, dict)]
    out = {}
    if size >= minimum:
        out["erase"] = {"available": True, "erases": parts, "reason": ""}
    else:
        out["erase"] = {"available": False, "erases": parts,
                        "reason": f"This disk is smaller than {gib_text(minimum)}."}
    region = largest_free_region(disk)
    if not disk.get("partition_table") and not parts:
        # a blank disk: nothing to keep, so "erase" is the honest choice (and needs no existing table)
        out["free_space"] = {"available": False, "region": region,
                             "reason": "This disk is empty (no partition table). Use \u201cErase disk\u201d: "
                                       "nothing is lost."}
    elif region and region["size_bytes"] >= minimum:
        out["free_space"] = {"available": True, "region": region, "reason": ""}
    else:
        have = human_size(region["size_bytes"]) if region else "no"
        why = f"This disk has {have} free space; {gib_text(minimum)} are needed."
        if has_windows(disk):
            why += (" To make room, start Windows, open Disk Management (right-click the Start button), "
                    "right-click the Windows partition, choose \u201cShrink Volume\u201d and shrink it by "
                    f"at least {gib_text(minimum)}. Then restart into this USB stick.")
        out["free_space"] = {"available": False, "region": region, "reason": why}
    # same rule as the backend (probe.usable_partitions): no ESP, no extended (container) partition,
    # nothing mounted, big enough
    cands = [p for p in parts if not p.get("is_esp") and not p.get("mountpoints")
             and str(p.get("parttype") or "").strip().lower() not in EXTENDED_MBR_TYPES
             and int(p.get("size_bytes") or 0) >= minimum]
    if cands:
        out["partition"] = {"available": True, "candidates": cands, "reason": ""}
    else:
        out["partition"] = {"available": False, "candidates": [],
                            "reason": f"No partition on this disk has {gib_text(minimum)} or more."}
    return out


def default_partition(candidates):
    """Preselect a partition for "Replace a partition" only if one holds no operating system;
    otherwise the user has to pick one."""
    for p in candidates or []:
        if not p.get("os"):
            return p.get("path")
    return None


def erase_warning(disk: dict) -> str:
    """The red text under "Erase disk": exactly what will be deleted."""
    parts = [p for p in disk.get("partitions") or [] if isinstance(p, dict)]
    if not parts:
        return (f"Everything on {disk_title(disk)} will be deleted. The disk looks empty "
                "(no partitions were found).")
    lines = [f"Everything on {disk_title(disk)} will be deleted, including:"]
    for p in parts:
        lines.append(f"\u2022 {partition_title(p)}, {partition_detail(p)}")
    if any(p.get("os") for p in parts):
        names = sorted({p["os"] for p in parts if p.get("os")})
        lines.append(f"{' and '.join(names)} will no longer start.")
    return "\n".join(lines)


def find_disk(probe: dict, path: str):
    for d in (probe or {}).get("disks") or []:
        if d.get("path") == path:
            return d
    return None


def find_partition(disk: dict, path: str):
    for p in (disk or {}).get("partitions") or []:
        if p.get("path") == path:
            return p
    return None


# ---- plan + summary ----------------------------------------------------------------------------
def build_plan(state: dict) -> "planmod.Plan":
    """state: {"mode", "disk", "partition", "free_region_start_bytes", "locale", "layout",
    "variant", "timezone", "full_name", "username", "password", "autologin", "hostname", "swap"}."""
    p = planmod.Plan(
        mode=state.get("mode") or "erase",
        disk=state.get("disk") or "",
        partition=state.get("partition") if state.get("mode") == "partition" else None,
        free_region_start_bytes=(state.get("free_region_start_bytes")
                                 if state.get("mode") == "free_space" else None),
        locale=state.get("locale") or "en_US.UTF-8",
        keyboard=planmod.Keyboard(layout=state.get("layout") or "us", variant=state.get("variant") or ""),
        timezone=state.get("timezone") or "Etc/UTC",
        user=planmod.User(full_name=state.get("full_name") or "", username=state.get("username") or "",
                          password=state.get("password") or "", autologin=bool(state.get("autologin"))),
        hostname=state.get("hostname") or "altura-pc",
        swap=state.get("swap") or "file",
    )
    return p


def destructive_action(plan: dict, probe: dict) -> dict:
    """{"text": sentence for the summary (shown in bold), "destructive": bool, "erases": [paths],
    "confirm": True when the Install button must ask again}."""
    disk = find_disk(probe, plan.get("disk")) or {"path": plan.get("disk"), "partitions": []}
    mode = plan.get("mode")
    if mode == "erase":
        parts = disk.get("partitions") or []
        if parts:
            names = "; ".join(f"{partition_title(p)}, {partition_detail(p)}" for p in parts)
            text = (f"The whole disk {disk_title(disk)}, {human_size(disk.get('size_bytes'))}, will be "
                    f"erased. These partitions and all files on them will be deleted: {names}.")
        else:
            text = (f"The whole disk {disk_title(disk)}, {human_size(disk.get('size_bytes'))}, will be "
                    "erased (it has no partitions now).")
        return {"text": text, "destructive": True, "erases": [p.get("path") for p in parts], "confirm": True}
    if mode == "partition":
        part = find_partition(disk, plan.get("partition")) or {"path": plan.get("partition")}
        text = (f"The partition {partition_title(part)}, {partition_detail(part)}, will be erased and "
                "all files on it will be deleted. Other partitions on "
                f"{disk_title(disk)} are kept.")
        return {"text": text, "destructive": True, "erases": [part.get("path")], "confirm": True}
    if mode == "free_space":
        size = None
        for r in disk.get("free_regions") or []:
            if r.get("start_bytes") == plan.get("free_region_start_bytes"):
                size = r.get("size_bytes")
        where = f"the {human_size(size)} of free space" if size else "the free space"
        text = (f"Altura OS will be installed in {where} on {disk_title(disk)}. Nothing is erased: "
                "the existing partitions and their files are kept, and the boot menu will let you choose "
                "between Altura OS and the other systems when the computer starts.")
        return {"text": text, "destructive": False, "erases": [], "confirm": False}
    return {"text": "Unknown install type.", "destructive": False, "erases": [], "confirm": False}


def summarize(plan: dict, probe: dict, locale_name=None, layout_name=None, variant_name=None) -> dict:
    """Plain-words summary for the Summary page.

    plan: plan dict (contract format). Returns {"rows": [(title, value)], "action": {...}}."""
    disk = find_disk(probe, plan.get("disk")) or {"path": plan.get("disk")}
    kb = plan.get("keyboard") or {}
    user = plan.get("user") or {}
    layout = layout_name or kb.get("layout", "")
    if kb.get("variant"):
        layout = f"{layout} \u2014 {variant_name or kb.get('variant')}"
    mode_words = {"erase": "Erase the whole disk and install Altura OS",
                  "free_space": "Install alongside the other systems, in free space",
                  "partition": f"Replace the partition {plan.get('partition')}"}
    who = user.get("full_name") or user.get("username", "")
    if user.get("full_name"):
        who = f"{user.get('full_name')} (user name \u201c{user.get('username', '')}\u201d)"
    rows = [
        ("Language", locale_name or plan.get("locale", "")),
        ("Keyboard", layout),
        ("Time zone", plan.get("timezone", "")),
        ("Install to", f"{disk_title(disk)}, {human_size(disk.get('size_bytes'))}"),
        ("Install type", mode_words.get(plan.get("mode"), plan.get("mode", ""))),
        ("Your account", who),
        ("Log in", "Automatically, without a password" if user.get("autologin")
         else "With your password"),
        ("Computer name", plan.get("hostname", "")),
        ("Boot menu", "Shown for 5 seconds at every start, listing every system on this computer"),
    ]
    return {"rows": rows, "action": destructive_action(plan, probe)}


# ---- progress ----------------------------------------------------------------------------------
class ProgressParser:
    """Turn the helper's stdout into events. Robust against partial lines, garbage and bad values.

    feed(text) -> list of events; finish() -> list of events for a trailing unterminated line.
    Events: {"type": "progress", "step", "label", "fraction", "message"}
            {"type": "done", "message"}
            {"type": "error", "message", "log"}
            {"type": "confirm"}               (the helper waits for "go" / "cancel" on stdin)
            {"type": "log", "text"}           (any line that is not a progress object)
    fraction is the helper's overall fraction (0..1) clamped and kept monotonic."""

    MAX_LINE = 64 * 1024

    def __init__(self):
        self._buf = ""
        self.fraction = 0.0
        self.step = None
        self.started_partitioning = False
        self.waiting_for_go = False
        self.finished = False
        self.error = None

    def feed(self, text) -> list:
        if isinstance(text, bytes):
            text = text.decode("utf-8", "replace")
        self._buf += text
        events = []
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            events.extend(self.line(line))
        if len(self._buf) > self.MAX_LINE:  # a runaway line without newline: flush it as log text
            events.append({"type": "log", "text": self._buf[:self.MAX_LINE]})
            self._buf = ""
        return events

    def finish(self) -> list:
        rest, self._buf = self._buf, ""
        return self.line(rest) if rest.strip() else []

    def line(self, line) -> list:
        if isinstance(line, bytes):
            line = line.decode("utf-8", "replace")
        line = line.rstrip("\r\n")
        if not line.strip():
            return []
        s = line.strip()
        obj = None
        if s.startswith("{"):
            try:
                obj = json.loads(s)
            except ValueError:
                obj = None
        if not isinstance(obj, dict) or not isinstance(obj.get("step"), str):
            return [{"type": "log", "text": line}]
        step = obj["step"]
        msg = obj.get("message")
        msg = msg if isinstance(msg, str) else ""
        if step == "confirm":
            self.waiting_for_go = True
            return [{"type": "log", "text": f"confirm: {msg}" if msg else "confirm"}, {"type": "confirm"}]
        if step == "error":
            log = obj.get("log") if isinstance(obj.get("log"), str) else DEFAULT_LOG
            self.error = msg or "The installation failed."
            return [{"type": "log", "text": f"error: {self.error}"},
                    {"type": "error", "message": self.error, "log": log}]
        frac = obj.get("fraction")
        if isinstance(frac, bool) or not isinstance(frac, (int, float)) or math.isnan(frac):
            frac = self.fraction
        frac = min(1.0, max(0.0, float(frac)))
        if step == "done":
            frac = 1.0
        if step in STEP_ORDER and STEP_ORDER[step] >= STEP_ORDER[POINT_OF_NO_RETURN]:
            self.started_partitioning = True
        self.fraction = max(self.fraction, frac)
        events = []
        if msg:
            events.append({"type": "log", "text": f"{step}: {msg}"})
        if step == "done":
            self.step = step
            self.finished = True
            events.append({"type": "done", "message": msg or "Altura OS is installed."})
            return events
        if step in STEP_ORDER:
            # steps only move forward: a late line for an earlier step does not move the list back
            if self.step is None or self.step not in STEP_ORDER or STEP_ORDER[step] >= STEP_ORDER[self.step]:
                self.step = step
        events.append({"type": "progress", "step": self.step or step,
                       "label": STEP_LABELS.get(self.step or step, step.capitalize()),
                       "fraction": self.fraction, "message": msg})
        return events


def step_states(current) -> list:
    """[(name, label, 'done'|'active'|'pending')] for the step list on the progress page."""
    cur = STEP_ORDER.get(current, -1)
    out = []
    for name, label in STEPS:
        i = STEP_ORDER[name]
        out.append((name, label, "done" if i < cur else ("active" if i == cur else "pending")))
    return out


def exit_message(status: int) -> str:
    """Words for a helper that exited without an error line."""
    if status == 126:
        return "Permission to install was not given (the password prompt was closed)."
    if status == 127:
        return "This user is not allowed to install, or the install helper is missing."
    if status == 0:
        return ""
    return f"The installer stopped unexpectedly (exit status {status})."


def parse_probe_output(text: str) -> dict:
    """The helper prints one JSON object; tolerate log lines around it. Raises ValueError."""
    text = (text or "").strip()
    if not text:
        raise ValueError("the disk check printed nothing")
    try:
        obj = json.loads(text)
    except ValueError:
        obj = None
        for line in reversed(text.splitlines()):
            line = line.strip()
            if line.startswith("{"):
                try:
                    obj = json.loads(line)
                    break
                except ValueError:
                    continue
    if not isinstance(obj, dict) or not isinstance(obj.get("disks"), list):
        raise ValueError("the disk check did not print a disk list")
    return obj
