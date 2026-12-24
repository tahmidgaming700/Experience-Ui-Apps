"""Boot animation page: what the boot splash showed last boot (/run/altura/brand.json) in plain words.

altura-brandglass writes logo_source = "user" | "bgrt" | "name" | "mark", reason, firmware = "uefi" |
"bios", vendor, product. Older files (Altura OS 1.0) only had vendor/product/logo_source with other
values; anything missing or unknown is handled.
"""
import json
import os

from . import read_text

BRAND_JSON = "/run/altura/brand.json"
SET_LOGO_HELPER = "/usr/libexec/altura/altura-set-boot-logo"
SOURCES = {
    "user": "A picture you chose",
    "bgrt": "This PC's logo, from its firmware",
    "name": "This PC's maker and model name",
    "mark": "The Altura OS logo",
}

# altura-brandglass "reason" words (docs/altura/boot-splash.md) -> plain sentences; None = already said.
REASONS = {
    "user-logo": None, "firmware-logo": None, "bios-mode": None, "ok": None,
    "firmware-logo-not-displayed": "The firmware logo was found but could not be shown.",
    "no-bgrt": "The firmware does not provide a logo table (BGRT).",
    "bgrt-not-bmp": "The firmware's logo is in a format the splash cannot read.",
    "bgrt-unreadable": "The firmware's logo could not be read.",
    "bgrt-too-small": "The firmware's logo is too small to show.",
    "bgrt-blank": "The firmware's logo is blank.",
    "bmp-truncated": "The firmware's logo is damaged (cut short).",
    "disabled": "Showing the firmware logo is turned off.",
}


def reason_text(reason):
    if not reason:
        return ""
    if reason in REASONS:
        return REASONS[reason] or ""
    return f"Details: {reason}."


def read(path=None, env=None):
    env = os.environ if env is None else env
    text = read_text(path or env.get("ALTURA_BRAND_JSON") or BRAND_JSON, 1 << 16)
    try:
        data = json.loads(text) if text else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    out = {}
    for k in ("logo_source", "reason", "firmware", "vendor", "product"):
        v = data.get(k)
        if isinstance(v, str) and v.strip():
            out[k] = " ".join(v.split())[:160]
    return out


def explain(info):
    """(title, explanation) for the Boot animation page."""
    if not info:
        return ("Unknown", "The boot splash did not leave a record this time (it writes "
                           "/run/altura/brand.json while the PC starts). Restart to see which logo is used.")
    src, fw, reason = info.get("logo_source"), info.get("firmware"), info.get("reason", "")
    device = " ".join(x for x in (info.get("vendor"), info.get("product")) if x)
    title = SOURCES.get(src, "The Altura OS logo" if src else "Unknown")
    if src == "user":
        text = "The boot splash showed the picture you chose. Use the PC's logo again with the button below."
    elif src == "bgrt":
        text = "The PC's firmware handed over its own start-up logo (the BGRT table), and the boot splash " \
               "showed it above the Altura OS animation."
    elif fw == "bios":
        text = "This PC started in legacy BIOS mode, so its firmware did not provide a logo. " \
               "Starting in UEFI mode (if the PC supports it) or choosing a picture shows a logo."
        if src == "name" and device:
            text += f" Instead, the splash showed the name \"{device}\"."
    elif src == "name":
        text = "The firmware did not provide a logo image, so the boot splash showed the PC's maker and model" \
               + (f" (\"{device}\")" if device else "") + " as text instead."
    elif src == "mark":
        text = "No firmware logo or maker name was available, so the boot splash showed the Altura OS logo."
    else:
        text = "The boot splash showed the Altura OS logo."
    extra = reason_text(reason) if src != "user" else ""
    if extra and not (fw == "bios" and reason == "no-bgrt"):
        text += " " + extra
    return title, text


def firmware_label(fw):
    return {"uefi": "UEFI", "bios": "Legacy BIOS"}.get(fw or "", "Unknown")


def set_logo_argv(path):
    if not isinstance(path, str) or not path.startswith("/") or "\n" in path:
        raise ValueError("an absolute file path is needed")
    if os.path.splitext(path)[1].lower() not in (".png", ".jpg", ".jpeg", ".bmp"):
        raise ValueError("choose a PNG, JPEG or BMP picture")
    return ["pkexec", SET_LOGO_HELPER, path]


def reset_logo_argv():
    return ["pkexec", SET_LOGO_HELPER, "--reset"]
