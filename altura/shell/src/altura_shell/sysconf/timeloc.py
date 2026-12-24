"""Time & language logic: timedatectl output, time zone search, locales and keyboard layouts."""
from . import read_text

XKB_LST = "/usr/share/X11/xkb/rules/evdev.lst"
SUPPORTED = "/usr/share/i18n/SUPPORTED"
LANGUAGE_NAMES = {
    "en": "English", "de": "Deutsch", "fr": "Français", "es": "Español", "it": "Italiano", "pt": "Português",
    "nl": "Nederlands", "sv": "Svenska", "da": "Dansk", "nb": "Norsk bokmål", "fi": "Suomi", "pl": "Polski",
    "cs": "Čeština", "sk": "Slovenčina", "hu": "Magyar", "ro": "Română", "tr": "Türkçe", "el": "Ελληνικά",
    "ru": "Русский", "uk": "Українська", "ar": "العربية", "he": "עברית", "hi": "हिन्दी", "bn": "বাংলা",
    "ur": "اردو", "fa": "فارسی", "zh": "中文", "ja": "日本語", "ko": "한국어", "th": "ไทย", "vi": "Tiếng Việt",
    "id": "Bahasa Indonesia", "ms": "Bahasa Melayu", "ta": "தமிழ்", "sw": "Kiswahili", "ca": "Català",
}


def parse_show(text):
    """timedatectl show -> {'Timezone': 'Europe/Paris', 'NTP': 'yes', ...}"""
    out = {}
    for line in (text or "").splitlines():
        k, sep, v = line.partition("=")
        if sep:
            out[k.strip()] = v.strip()
    return out


def parse_timezones(text):
    return [z.strip() for z in (text or "").splitlines() if z.strip() and "/" in z or z.strip() == "UTC"]


def filter_timezones(zones, query, limit=200):
    q = (query or "").strip().lower().replace(" ", "_")
    if not q:
        return list(zones)[:limit]
    starts = [z for z in zones if z.lower().rsplit("/", 1)[-1].startswith(q)]
    contains = [z for z in zones if q in z.lower() and z not in starts]
    return (starts + contains)[:limit]


def tz_label(zone):
    return zone.replace("_", " ").replace("/", " / ")


def timezone_argv(zone, zones):
    if zone not in zones:
        raise ValueError(f"unknown time zone {zone!r}")
    return ["timedatectl", "set-timezone", zone]


def ntp_argv(on):
    return ["timedatectl", "set-ntp", "true" if on else "false"]


def locale_label(name):
    base = name.split(".")[0]
    if base in ("C", "POSIX", ""):
        return "System default (English)"
    lang, _, country = base.partition("_")
    lname = LANGUAGE_NAMES.get(lang, lang)
    return f"{lname} ({country})" if country else lname


def utf8_locales(supported_text=None, available=()):
    """Choosable locales: UTF-8 entries of /usr/share/i18n/SUPPORTED plus already generated ones."""
    from .validate import normalise_locale, parse_supported
    sup = parse_supported(supported_text if supported_text is not None else read_text(SUPPORTED))
    names = {n for n, cs in sup.items() if cs == "UTF-8" and "@" not in n}
    names |= {normalise_locale(a) for a in available if "." in a and not a.startswith("C.")}
    return sorted(names, key=lambda n: (locale_label(n).lower(), n))


def keyboard_layouts(lst_text=None):
    from .validate import parse_xkb_lst
    return parse_xkb_lst(lst_text if lst_text is not None else read_text(XKB_LST))


def current_keyboard(text):
    from .validate import get_shell_var
    return get_shell_var(text, "XKBLAYOUT") or "us", get_shell_var(text, "XKBVARIANT") or ""


def keyboard_argv(helper, layouts):
    """[(layout, variant), ...] -> pkexec helper argv; the variant list is left out when all are empty."""
    lay = ",".join(lv[0] for lv in layouts)
    var = ",".join(lv[1] for lv in layouts)
    return ["pkexec", helper, "set-keyboard", lay] + ([var] if var.strip(",") else [])
