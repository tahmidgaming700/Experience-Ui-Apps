"""Display page logic: full wlr-randr parsing (modes, transform), argv builders, revert state.

wlr-randr (0.4+) --json and the plain text format of older versions are both understood.
"""
import json
import re

from .prefs import TRANSFORMS

SCALES = (1.0, 1.25, 1.5, 1.75, 2.0)
ROTATIONS = (("normal", "Landscape"), ("90", "Portrait"), ("180", "Landscape (flipped)"),
             ("270", "Portrait (flipped)"))
_NAME = re.compile(r"[A-Za-z0-9._-]{1,64}")


def _mode(w, h, hz, preferred=False, current=False):
    return {"width": int(w), "height": int(h), "refresh": float(hz or 0.0), "preferred": bool(preferred),
            "current": bool(current)}


def parse_json(text):
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, list):
        return None
    outs = []
    for o in data:
        if not isinstance(o, dict):
            continue
        modes = [_mode(m.get("width", 0), m.get("height", 0), m.get("refresh", 0.0), m.get("preferred"),
                       m.get("current")) for m in o.get("modes", []) if isinstance(m, dict)]
        outs.append({"name": str(o.get("name", "")), "description": str(o.get("description", "") or ""),
                     "make": str(o.get("make", "") or ""), "model": str(o.get("model", "") or ""),
                     "enabled": bool(o.get("enabled", True)), "scale": float(o.get("scale", 1.0) or 1.0),
                     "transform": str(o.get("transform", "normal") or "normal"), "modes": modes})
    return outs


def parse_text(text):
    outs, cur = [], None
    for line in (text or "").splitlines():
        if line and not line[0].isspace():
            name, _, desc = line.partition(" ")
            cur = {"name": name, "description": desc.strip().strip('"'), "make": "", "model": "",
                   "enabled": True, "scale": 1.0, "transform": "normal", "modes": []}
            outs.append(cur)
            continue
        if cur is None:
            continue
        s = line.strip()
        key, sep, val = s.partition(":")
        val = val.strip()
        if sep and key == "Enabled":
            cur["enabled"] = val == "yes"
        elif sep and key == "Scale":
            try:
                cur["scale"] = float(val)
            except ValueError:
                pass
        elif sep and key == "Transform":
            cur["transform"] = val
        elif sep and key in ("Make", "Model"):
            cur[key.lower()] = val
        else:
            m = re.match(r"(\d+)x(\d+) px(?:, ([0-9.]+) Hz)?\s*(\((.*)\))?", s)
            if m:
                flags = m.group(5) or ""
                cur["modes"].append(_mode(m.group(1), m.group(2), m.group(3) or 0.0, "preferred" in flags,
                                          "current" in flags))
    return outs


def current_mode(output):
    for m in output["modes"]:
        if m["current"]:
            return m
    return None


def mode_string(m):
    """wlr-randr --mode value: WIDTHxHEIGHT, then @ and the refresh rate in Hz with 3 decimals."""
    if m["refresh"]:
        return f"{m['width']}x{m['height']}@{m['refresh']:.3f}"
    return f"{m['width']}x{m['height']}"


def resolutions(output):
    """Distinct (w, h) sizes, largest first, preferred marked."""
    seen, out = set(), []
    for m in sorted(output["modes"], key=lambda m: (m["width"] * m["height"], m["width"]), reverse=True):
        key = (m["width"], m["height"])
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out


def refresh_rates(output, size):
    rates = sorted({round(m["refresh"], 3) for m in output["modes"]
                    if (m["width"], m["height"]) == tuple(size) and m["refresh"]}, reverse=True)
    return rates


def resolution_label(size, output):
    pref = any(m["preferred"] and (m["width"], m["height"]) == tuple(size) for m in output["modes"])
    return f"{size[0]} x {size[1]}" + (" (recommended)" if pref else "")


def nearest_scale(v):
    return min(SCALES, key=lambda s: abs(s - v))


def state_of(output):
    """The settable state of an output, used to revert."""
    m = current_mode(output)
    return {"mode": mode_string(m) if m else None, "scale": nearest_scale(output["scale"]),
            "transform": output["transform"] if output["transform"] in TRANSFORMS else "normal"}


def apply_argv(name, mode=None, scale=None, transform=None):
    if not _NAME.fullmatch(name or ""):
        raise ValueError(f"bad output name {name!r}")
    argv = ["wlr-randr", "--output", name]
    if mode:
        if not re.fullmatch(r"[0-9]{2,5}x[0-9]{2,5}(@[0-9]{1,3}(\.[0-9]{1,3})?)?", mode):
            raise ValueError(f"bad mode {mode!r}")
        argv += ["--mode", mode]
    if scale is not None:
        if scale not in SCALES:
            raise ValueError(f"unsupported scale {scale}")
        argv += ["--scale", f"{scale:g}"]
    if transform is not None:
        if transform not in TRANSFORMS:
            raise ValueError(f"bad transform {transform!r}")
        argv += ["--transform", transform]
    return argv


def pick_mode(output, size, rate=None):
    """mode string for a chosen size and refresh rate (highest rate if rate is None/not found)."""
    rates = refresh_rates(output, size)
    if rate is None or round(rate, 3) not in rates:
        rate = rates[0] if rates else 0.0
    return mode_string(_mode(size[0], size[1], rate))


# ---- brightness (brightnessctl -m: device,class,current,percent,max) ----------------------------
def parse_brightnessctl_machine(text):
    for line in (text or "").splitlines():
        parts = line.strip().split(",")
        if len(parts) >= 5 and parts[1] == "backlight":
            try:
                return {"device": parts[0], "percent": int(parts[3].rstrip("%")), "max": int(parts[4])}
            except ValueError:
                continue
    return None


def brightness_argv(percent):
    percent = max(1, min(100, int(percent)))
    return ["brightnessctl", "-q", "-c", "backlight", "set", f"{percent}%"]
