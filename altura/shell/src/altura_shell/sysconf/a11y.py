"""Accessibility: gsettings keys GTK and libadwaita apps follow."""
IFACE = "org.gnome.desktop.interface"
A11Y_IFACE = "org.gnome.desktop.a11y.interface"
TEXT_SCALES = (1.0, 1.1, 1.25, 1.5, 1.75, 2.0)
CURSOR_SIZES = ((24, "Normal"), (32, "Large"), (48, "Extra large"), (64, "Huge"))
OSK_COMMANDS = ("wvkbd-mobintl",)


def get_argv(schema, key):
    return ["gsettings", "get", schema, key]


def text_scale_argv(factor):
    if factor not in TEXT_SCALES:
        raise ValueError(factor)
    return ["gsettings", "set", IFACE, "text-scaling-factor", f"{factor:g}"]


def cursor_size_argv(size):
    if size not in [s for s, _l in CURSOR_SIZES]:
        raise ValueError(size)
    return ["gsettings", "set", IFACE, "cursor-size", str(size)]


def high_contrast_argv(on):
    return ["gsettings", "set", A11Y_IFACE, "high-contrast", "true" if on else "false"]


def animations_argv(on):
    return ["gsettings", "set", IFACE, "enable-animations", "true" if on else "false"]


def parse_gvalue(text):
    t = (text or "").strip()
    if t in ("true", "false"):
        return t == "true"
    if t.startswith("uint32 "):
        t = t[7:]
    try:
        return float(t) if "." in t else int(t)
    except ValueError:
        return t.strip("'")


def nearest(values, v):
    try:
        return min(values, key=lambda x: abs(x - float(v)))
    except (TypeError, ValueError):
        return values[0]
