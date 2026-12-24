"""Sound page logic: parse `wpctl status` (WirePlumber) and build wpctl argv lists."""
import re

_ITEM = re.compile(r"^(?P<default>\*)?\s*(?P<id>\d+)\.\s+(?P<name>.*?)(?:\s+\[vol:\s*(?P<vol>[0-9.]+)"
                   r"(?P<muted>\s+MUTED)?\])?\s*$")


def _strip_tree(line):
    # drop the box-drawing prefix: " │  *   50. Name"  ->  "*   50. Name"
    return line.lstrip(" \t│├└─").rstrip()


def parse_status(text):
    """{'sinks': [...], 'sources': [...]} from the Audio section; each {'id', 'name', 'default', 'volume', 'muted'}"""
    out = {"sinks": [], "sources": []}
    in_audio, section = False, None
    for raw in (text or "").splitlines():
        if raw and not raw[0].isspace() and raw.strip():
            in_audio = raw.strip() == "Audio"
            section = None
            continue
        if not in_audio:
            continue
        s = _strip_tree(raw)
        if s.endswith(":") and not re.match(r"^\*?\s*\d+\.", s):
            head = s[:-1].strip().lower()
            section = head if head in ("sinks", "sources") else None
            continue
        if section is None or not s:
            continue
        m = _ITEM.match(s)
        if not m:
            continue
        out[section].append({"id": int(m.group("id")), "name": m.group("name").strip(),
                             "default": bool(m.group("default")),
                             "volume": float(m.group("vol")) if m.group("vol") else None,
                             "muted": bool(m.group("muted"))})
    return out


def default_of(items):
    for it in items:
        if it["default"]:
            return it
    return items[0] if items else None


def set_default_argv(node_id):
    return ["wpctl", "set-default", str(int(node_id))]


def set_volume_argv(target, fraction):
    fraction = max(0.0, min(1.0, float(fraction)))
    return ["wpctl", "set-volume", _target(target), f"{fraction:.2f}"]


def set_mute_argv(target, muted):
    return ["wpctl", "set-mute", _target(target), "1" if muted else "0"]


def _target(target):
    if target in ("@DEFAULT_AUDIO_SINK@", "@DEFAULT_AUDIO_SOURCE@"):
        return target
    return str(int(target))
