"""Update & security logic: PackageKit's pkcon output, last update time, Secure Boot state."""
import os
import re

from . import read_text

APT_HISTORY = "/var/log/apt/history.log"
SECUREBOOT_VAR = "/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
_PKG = re.compile(r"^\s*(?P<kind>[A-Za-z]+)\s+(?P<nv>[A-Za-z0-9.+~:-]+)\.(?P<arch>[A-Za-z0-9_]+)"
                  r"(?:\s+\((?P<repo>[^)]*)\))?\s*$")
_VERSION = re.compile(r"(?:[0-9]+:)?[0-9][A-Za-z0-9.+~]*(?:-[A-Za-z0-9.+~]+)?")


def split_name_version(nv):
    """'libgtk-4-1-4.18.5-1' -> ('libgtk-4-1', '4.18.5-1'): the leftmost split whose right side is a valid
    Debian version (starts with a digit, at most one hyphen)."""
    for i, ch in enumerate(nv):
        if ch == "-" and i and _VERSION.fullmatch(nv[i + 1:]):
            return nv[:i], nv[i + 1:]
    return nv, ""


_PCT = re.compile(r"Percentage:\s*(\d+)")


def parse_get_updates(text):
    """pkcon get-updates -> [{'kind', 'package', 'version', 'arch', 'repo'}]. Only lines after 'Results:'."""
    out, results = [], False
    for line in (text or "").splitlines():
        if line.strip().startswith("Results:"):
            results = True
            continue
        if not results:
            continue
        m = _PKG.match(line)
        if m and m.group("kind") not in ("Transaction", "Status", "Results"):
            name, ver = split_name_version(m.group("nv"))
            out.append({"kind": m.group("kind"), "package": name, "version": ver,
                        "arch": m.group("arch"), "repo": m.group("repo") or ""})
    return out


def no_updates(text):
    return "There are no updates" in (text or "") or "No updates" in (text or "")


def parse_percentage(line):
    m = _PCT.search(line or "")
    return int(m.group(1)) if m else None


def last_update(text=None):
    """'2026-12-20  10:01:02' of the last apt run that upgraded or installed, from /var/log/apt/history.log."""
    text = read_text(APT_HISTORY) if text is None else text
    last, block = None, {}
    for line in (text or "").splitlines() + [""]:
        if not line.strip():
            if block.get("End-Date") and ("Upgrade" in block or "Install" in block):
                last = block["End-Date"]
            block = {}
            continue
        k, sep, v = line.partition(":")
        if sep:
            block[k.strip()] = v.strip()
    return last


def secure_boot_state(var_path=SECUREBOOT_VAR, efi_dir="/sys/firmware/efi"):
    """'on', 'off', 'bios' (legacy boot) or 'unknown'."""
    if not os.path.isdir(efi_dir):
        return "bios"
    try:
        with open(var_path, "rb") as fh:
            data = fh.read()
    except OSError:
        return "unknown"
    if len(data) >= 5:
        return "on" if data[4] == 1 else "off"
    return "unknown"


SECURE_BOOT_TEXT = {
    "on": "Secure Boot is on.",
    "off": "Secure Boot is off. Altura OS uses its own kernel, which is not signed with a key the firmware "
           "trusts, so Secure Boot has to stay off to start Altura OS.",
    "bios": "This PC started in legacy BIOS mode, which has no Secure Boot.",
    "unknown": "The Secure Boot state could not be read.",
}
