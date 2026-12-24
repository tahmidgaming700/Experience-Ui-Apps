"""Checks the helper runs against a fresh probe before it touches any disk."""
from __future__ import annotations

from ..plan import Plan, validate_plan
from ..probe import find_disk
from .layout import Layout, LayoutError, plan_layout


def active_swaps(proc_swaps_text: str) -> set[str]:
    out = set()
    for line in proc_swaps_text.splitlines()[1:]:
        f = line.split()
        if f and f[0].startswith("/dev/"):
            out.add(f[0])
    return out


def check(plan: Plan, probe_result: dict, target: str = "/mnt/altura-target",
          swaps: set[str] | None = None, zoneinfo_dir: str | None = None) -> Layout:
    """Raise LayoutError with a user-facing message if the plan must not run; else return the
    partition layout."""
    problems = validate_plan(plan, zoneinfo_dir)
    if problems:
        raise LayoutError("The installation settings are not valid: " + "; ".join(problems))
    disk = find_disk(probe_result, plan.disk)
    if disk is None:
        raise LayoutError(f"The disk {plan.disk} was not found (only whole disks can be chosen).")
    if disk.get("is_live_medium") or plan.disk == probe_result.get("live_device"):
        raise LayoutError("This disk holds the running live system; it cannot be used.")
    busy = [m for m in disk.get("mountpoints", []) if not (m == target or m.startswith(target + "/"))]
    for p in disk.get("partitions", []):
        busy += [m for m in p.get("mountpoints", []) or []
                 if not (m == target or m.startswith(target + "/")) and m != "[SWAP]"]
    if busy:
        raise LayoutError(f"Partitions of {plan.disk} are in use (mounted at {', '.join(sorted(set(busy)))}). "
                          "Unmount them first.")
    on_disk = {p["path"] for p in disk.get("partitions", [])} | {disk["path"]}
    swapping = sorted((swaps or set()) & on_disk)
    if swapping:
        raise LayoutError(f"Swap space on {', '.join(swapping)} is in use. Turn it off first "
                          "(sudo swapoff -a).")
    return plan_layout(plan, disk, probe_result["firmware"],
                       probe_result.get("min_disk_bytes") or 0)
