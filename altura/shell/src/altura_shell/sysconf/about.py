"""About page logic: device facts from /sys/class/dmi/id, lspci, lsblk; the text for the Copy button."""
import os
import re
import shlex

from . import read_text

DMI = "/sys/class/dmi/id"
_PLACEHOLDERS = {"", "to be filled by o.e.m.", "default string", "system product name", "system manufacturer",
                 "not applicable", "not specified", "none", "o.e.m.", "oem", "123456789", "type1productconfigid"}


def clean_dmi(value):
    v = " ".join((value or "").split())
    return "" if v.lower() in _PLACEHOLDERS else v


def dmi_info(root=DMI):
    get = lambda k: clean_dmi(read_text(os.path.join(root, k), 256))  # noqa: E731
    return {"vendor": get("sys_vendor"), "product": get("product_name"), "version": get("product_version"),
            "family": get("product_family"), "board_vendor": get("board_vendor"),
            "bios_version": get("bios_version"), "bios_date": get("bios_date")}


def device_name(dmi):
    vendor, product, version = dmi.get("vendor", ""), dmi.get("product", ""), dmi.get("version", "")
    if product and vendor and product.lower().startswith(vendor.lower()):
        vendor = ""
    name = " ".join(x for x in (vendor, product) if x)
    if version and len(version) < 24 and version.lower() not in name.lower():
        name += f" ({version})"
    return name or "Unknown"


def parse_lspci_gpus(text):
    """lspci (default format) -> GPU names."""
    out = []
    for line in (text or "").splitlines():
        m = re.match(r"^\S+\s+(VGA compatible controller|3D controller|Display controller)(?: \[[0-9a-f]+\])?:\s*(.*)$",
                     line)
        if m:
            name = re.sub(r"\s*\[[0-9a-f]{4}:[0-9a-f]{4}\]", "", m.group(2))
            name = re.sub(r"\s*\(rev [0-9a-f]+\)$", "", name).strip()
            out.append(name)
    return out


LSBLK_ARGV = ["lsblk", "-dnbP", "-o", "NAME,SIZE,TYPE,ROTA,TRAN,MODEL"]


def parse_lsblk_disks(text, include_usb=False):
    """`lsblk -dnbP -o NAME,SIZE,TYPE,ROTA,TRAN,MODEL` -> [{'name', 'size', 'kind', 'model'}] (internal disks)."""
    out = []
    for line in (text or "").splitlines():
        try:
            f = dict(tok.split("=", 1) for tok in shlex.split(line) if "=" in tok)
        except ValueError:
            continue
        name = f.get("NAME", "")
        if f.get("TYPE") != "disk" or not name or name.startswith(("loop", "zram", "ram", "sr")):
            continue
        tran = f.get("TRAN", "")
        if tran == "usb" and not include_usb:
            continue
        try:
            size = int(f.get("SIZE", ""))
        except ValueError:
            continue
        kind = "NVMe SSD" if tran == "nvme" or name.startswith("nvme") else (
            "Hard disk" if f.get("ROTA") == "1" else ("USB drive" if tran == "usb" else "SSD"))
        out.append({"name": name, "size": size, "kind": kind, "model": " ".join(f.get("MODEL", "").split())})
    return out


def firmware_mode(efi_dir="/sys/firmware/efi"):
    return "UEFI" if os.path.isdir(efi_dir) else "Legacy BIOS"


def details_text(rows):
    """'Label: value' lines for the clipboard."""
    return "\n".join(f"{k}: {v}" for k, v in rows if v) + "\n"


def hardware_text(rep):
    """One line from netctl.NetCtl().hardware(): adapters with their drivers, then any problem."""
    if not isinstance(rep, dict):
        return ""
    parts = []
    for d in rep.get("controllers") or []:
        desc = d.get("description") or d.get("pci_id") or "Wi-Fi adapter"
        parts.append(f"{desc} (driver {d['driver']})" if d.get("driver") else f"{desc} (no driver loaded)")
    if not parts:
        for d in rep.get("devices") or []:
            name = d.get("device") or d.get("name") or d.get("iface") or "Wi-Fi"
            parts.append(str(name))
    text = "; ".join(parts) or "No Wi-Fi adapter found"
    msgs = [m for m in rep.get("messages") or [] if isinstance(m, str)]
    if msgs and (rep.get("missing") or (rep.get("rfkill") or {}).get("hard") or (rep.get("rfkill") or {}).get("soft")):
        text += ". " + msgs[0]
    return text


def wifi_summary(netctl_module):
    """Best-effort Wi-Fi hardware/driver text from the network module (netctl), if present."""
    if netctl_module is None:
        return ""
    cls = getattr(netctl_module, "NetCtl", None)
    if cls is not None:
        try:
            return hardware_text(cls().hardware())
        except Exception:  # noqa: BLE001 - another component's code; About must still open
            return ""
    for name in ("wifi_summary", "hardware_summary"):
        fn = getattr(netctl_module, name, None)
        if callable(fn):
            try:
                v = fn()
            except Exception:  # noqa: BLE001
                return ""
            if isinstance(v, str):
                return v
            if isinstance(v, dict):
                return ", ".join(f"{k}: {x}" for k, x in v.items())
    return ""
