"""Display settings through wlr-randr (wlroots output management). Pure parsing + argv builders."""
import json
import re

SCALES = (1.0, 1.25, 1.5, 1.75, 2.0)


def list_argv():
    return ["wlr-randr", "--json"]


def list_text_argv():
    return ["wlr-randr"]


def scale_argv(output, scale):
    if scale not in SCALES:
        raise ValueError(f"unsupported scale {scale}")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", output or ""):
        raise ValueError(f"bad output name {output!r}")
    return ["wlr-randr", "--output", output, "--scale", f"{scale:g}"]


def parse_json(text):
    """wlr-randr >= 0.4 --json -> [{'name', 'description', 'enabled', 'scale', 'mode': (w, h, hz)|None}]"""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    out = []
    for o in data if isinstance(data, list) else []:
        mode = None
        for m in o.get("modes", []):
            if m.get("current"):
                mode = (int(m.get("width", 0)), int(m.get("height", 0)), float(m.get("refresh", 0.0)))
        out.append({"name": o.get("name", ""), "description": o.get("description", ""),
                    "enabled": bool(o.get("enabled", True)), "scale": float(o.get("scale", 1.0)),
                    "mode": mode})
    return out


def parse_text(text):
    """Plain wlr-randr output (0.3 and later) -> same structure as parse_json."""
    out, cur = [], None
    for line in (text or "").splitlines():
        if line and not line[0].isspace():
            name, _, desc = line.partition(" ")
            cur = {"name": name, "description": desc.strip().strip('"'), "enabled": True, "scale": 1.0,
                   "mode": None}
            out.append(cur)
            continue
        if cur is None:
            continue
        s = line.strip()
        if s.startswith("Enabled:"):
            cur["enabled"] = s.split(":", 1)[1].strip() == "yes"
        elif s.startswith("Scale:"):
            try:
                cur["scale"] = float(s.split(":", 1)[1])
            except ValueError:
                pass
        else:
            m = re.match(r"(\d+)x(\d+) px(?:, ([0-9.]+) Hz)?.*\(.*current.*\)", s)
            if m:
                cur["mode"] = (int(m.group(1)), int(m.group(2)), float(m.group(3) or 0.0))
    return out


def nearest_scale(value):
    return min(SCALES, key=lambda s: abs(s - value))
