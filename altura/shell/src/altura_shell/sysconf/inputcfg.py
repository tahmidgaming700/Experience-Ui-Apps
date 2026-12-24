"""Mouse & touchpad: the <libinput> section of the user's labwc rc.xml.

labwc reads only the first rc.xml it finds, so when the user has none yet we start from a copy of the
system one (/etc/xdg/labwc/rc.xml) to keep its key bindings, then change only <libinput>.
"""
import os
import xml.etree.ElementTree as ET

from . import config_home

SYSTEM_RC = "/etc/xdg/labwc/rc.xml"
SPEEDS = (-1.0, -0.5, 0.0, 0.5, 1.0)
NS = "http://openbox.org/3.4/rc"


def user_rc(env=None):
    return os.path.join(config_home(env), "labwc", "rc.xml")


def _strip_ns(root):
    for el in root.iter():
        if isinstance(el.tag, str) and el.tag.startswith("{"):
            el.tag = el.tag.split("}", 1)[1]


def _parse(text):
    root = ET.fromstring(text)
    _strip_ns(root)
    return root


def _device(root, category, create=False):
    lib = root.find("libinput")
    if lib is None:
        if not create:
            return None
        lib = ET.SubElement(root, "libinput")
    for dev in lib.findall("device"):
        if dev.get("category", "default") == category:
            return dev
    if not create:
        return None
    return ET.SubElement(lib, "device", {"category": category})


def read_settings(text):
    """{'tap': bool, 'natural_scroll': bool, 'pointer_speed': float} for touchpads ("touchpad" wins over
    "default")."""
    out = {"tap": True, "natural_scroll": False, "pointer_speed": 0.0}
    try:
        root = _parse(text)
    except ET.ParseError:
        return out
    for cat in ("default", "touchpad"):
        dev = _device(root, cat)
        if dev is None:
            continue
        for tag, key in (("tap", "tap"), ("naturalScroll", "natural_scroll")):
            el = dev.find(tag)
            if el is not None and el.text:
                out[key] = el.text.strip().lower() == "yes"
        el = dev.find("pointerSpeed")
        if el is not None and el.text:
            try:
                out["pointer_speed"] = max(-1.0, min(1.0, float(el.text)))
            except ValueError:
                pass
    return out


def write_settings(text, settings):
    """rc.xml text with the touchpad settings (tap, natural scrolling, speed) in <device category="touchpad">
    and the pointer speed also in category "default" (mice). Other settings and elements are kept."""
    if not text or not text.strip():
        text = '<?xml version="1.0"?>\n<labwc_config>\n</labwc_config>\n'
    root = _parse(text)
    speed = f"{max(-1.0, min(1.0, float(settings.get('pointer_speed', 0.0)))):.2f}"
    touch = {"tap": "yes" if settings.get("tap", True) else "no",
             "naturalScroll": "yes" if settings.get("natural_scroll") else "no", "pointerSpeed": speed}
    for category, values in (("touchpad", touch), ("default", {"pointerSpeed": speed})):
        dev = _device(root, category, create=True)
        for tag, val in values.items():
            el = dev.find(tag)
            if el is None:
                el = ET.SubElement(dev, tag)
            el.text = val
    ET.indent(root, space="  ")
    return '<?xml version="1.0"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def load_text(env=None, system_rc=SYSTEM_RC):
    for p in (user_rc(env), system_rc):
        try:
            with open(p, encoding="utf-8") as fh:
                return fh.read()
        except OSError:
            continue
    return ""


def save(settings, env=None, system_rc=SYSTEM_RC):
    path = user_rc(env)
    text = write_settings(load_text(env, system_rc), settings)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)
    return path


def reconfigure_argv():
    return ["labwc", "--reconfigure"]
