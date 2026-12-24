"""Languages, keyboard layouts and time zones for the installer pages (no GTK; unit-tested).

Sources on Debian: /usr/share/i18n/SUPPORTED (package locales), /usr/share/X11/xkb/rules/evdev.lst
(xkb-data), /usr/share/zoneinfo/zone.tab (tzdata). Each list has a built-in fallback so the
installer still works when a file is missing.
"""
from __future__ import annotations

import datetime
import os
import re

SUPPORTED_FILE = "/usr/share/i18n/SUPPORTED"
EVDEV_LST = "/usr/share/X11/xkb/rules/evdev.lst"
ZONE_TAB = "/usr/share/zoneinfo/zone.tab"
ZONEINFO_DIR = "/usr/share/zoneinfo"

# (locale, name in the language itself, English name). Common languages first by region; the list
# is searchable in the UI so its order only matters for the default view (sorted by English name).
LOCALES = (
    ("en_US.UTF-8", "English (United States)", "English (United States)"),
    ("en_GB.UTF-8", "English (United Kingdom)", "English (United Kingdom)"),
    ("en_IN.UTF-8", "English (India)", "English (India)"),
    ("en_AU.UTF-8", "English (Australia)", "English (Australia)"),
    ("en_CA.UTF-8", "English (Canada)", "English (Canada)"),
    ("bn_BD.UTF-8", "\u09ac\u09be\u0982\u09b2\u09be (\u09ac\u09be\u0982\u09b2\u09be\u09a6\u09c7\u09b6)", "Bangla (Bangladesh)"),
    ("bn_IN.UTF-8", "\u09ac\u09be\u0982\u09b2\u09be (\u09ad\u09be\u09b0\u09a4)", "Bangla (India)"),
    ("hi_IN.UTF-8", "\u0939\u093f\u0928\u094d\u0926\u0940", "Hindi"),
    ("ur_PK.UTF-8", "\u0627\u0631\u062f\u0648", "Urdu"),
    ("ta_IN.UTF-8", "\u0ba4\u0bae\u0bbf\u0bb4\u0bcd", "Tamil"),
    ("ne_NP.UTF-8", "\u0928\u0947\u092a\u093e\u0932\u0940", "Nepali"),
    ("ar_SA.UTF-8", "\u0627\u0644\u0639\u0631\u0628\u064a\u0629", "Arabic"),
    ("fa_IR.UTF-8", "\u0641\u0627\u0631\u0633\u06cc", "Persian"),
    ("tr_TR.UTF-8", "T\u00fcrk\u00e7e", "Turkish"),
    ("de_DE.UTF-8", "Deutsch", "German"),
    ("fr_FR.UTF-8", "Fran\u00e7ais", "French"),
    ("es_ES.UTF-8", "Espa\u00f1ol (Espa\u00f1a)", "Spanish (Spain)"),
    ("es_MX.UTF-8", "Espa\u00f1ol (M\u00e9xico)", "Spanish (Mexico)"),
    ("pt_BR.UTF-8", "Portugu\u00eas (Brasil)", "Portuguese (Brazil)"),
    ("pt_PT.UTF-8", "Portugu\u00eas (Portugal)", "Portuguese (Portugal)"),
    ("it_IT.UTF-8", "Italiano", "Italian"),
    ("nl_NL.UTF-8", "Nederlands", "Dutch"),
    ("pl_PL.UTF-8", "Polski", "Polish"),
    ("cs_CZ.UTF-8", "\u010ce\u0161tina", "Czech"),
    ("sv_SE.UTF-8", "Svenska", "Swedish"),
    ("da_DK.UTF-8", "Dansk", "Danish"),
    ("nb_NO.UTF-8", "Norsk bokm\u00e5l", "Norwegian"),
    ("fi_FI.UTF-8", "Suomi", "Finnish"),
    ("el_GR.UTF-8", "\u0395\u03bb\u03bb\u03b7\u03bd\u03b9\u03ba\u03ac", "Greek"),
    ("hu_HU.UTF-8", "Magyar", "Hungarian"),
    ("ro_RO.UTF-8", "Rom\u00e2n\u0103", "Romanian"),
    ("uk_UA.UTF-8", "\u0423\u043a\u0440\u0430\u0457\u043d\u0441\u044c\u043a\u0430", "Ukrainian"),
    ("ru_RU.UTF-8", "\u0420\u0443\u0441\u0441\u043a\u0438\u0439", "Russian"),
    ("he_IL.UTF-8", "\u05e2\u05d1\u05e8\u05d9\u05ea", "Hebrew"),
    ("id_ID.UTF-8", "Bahasa Indonesia", "Indonesian"),
    ("ms_MY.UTF-8", "Bahasa Melayu", "Malay"),
    ("vi_VN.UTF-8", "Ti\u1ebfng Vi\u1ec7t", "Vietnamese"),
    ("th_TH.UTF-8", "\u0e44\u0e17\u0e22", "Thai"),
    ("fil_PH.UTF-8", "Filipino", "Filipino"),
    ("zh_CN.UTF-8", "\u4e2d\u6587 (\u7b80\u4f53)", "Chinese (Simplified)"),
    ("zh_TW.UTF-8", "\u4e2d\u6587 (\u7e41\u9ad4)", "Chinese (Traditional)"),
    ("ja_JP.UTF-8", "\u65e5\u672c\u8a9e", "Japanese"),
    ("ko_KR.UTF-8", "\ud55c\uad6d\uc5b4", "Korean"),
    ("sw_KE.UTF-8", "Kiswahili", "Swahili"),
)

# keyboard fallback when evdev.lst is missing: (layout, description)
FALLBACK_LAYOUTS = (
    ("us", "English (US)"), ("gb", "English (UK)"), ("bd", "Bangla"), ("in", "Indian"),
    ("de", "German"), ("fr", "French"), ("es", "Spanish"), ("it", "Italian"), ("pt", "Portuguese"),
    ("br", "Portuguese (Brazil)"), ("ru", "Russian"), ("ua", "Ukrainian"), ("ara", "Arabic"),
    ("tr", "Turkish"), ("pl", "Polish"), ("se", "Swedish"), ("no", "Norwegian"), ("dk", "Danish"),
    ("fi", "Finnish"), ("nl", "Dutch"), ("ch", "German (Switzerland)"), ("jp", "Japanese"),
    ("kr", "Korean"), ("cn", "Chinese"), ("latam", "Spanish (Latin American)"),
)
FALLBACK_VARIANTS = {
    "us": (("intl", "English (US, intl., with dead keys)"), ("dvorak", "English (Dvorak)"),
           ("colemak", "English (Colemak)")),
    "bd": (("probhat", "Bangla (Probhat)"),),
    "in": (("ben", "Bangla (India)"), ("hin-wx", "Hindi (Wx)"), ("eng", "English (India, with rupee)")),
    "de": (("nodeadkeys", "German (no dead keys)"),),
    "fr": (("oss", "French (alt.)"), ("azerty", "French (AZERTY)")),
}

# languages without a territory in the locale name -> default keyboard layout
_LAYOUT_FOR_LANG = {"en": "us", "bn": "bd", "hi": "in", "ta": "in", "ur": "pk", "ne": "np", "ar": "ara",
                    "fa": "ir", "el": "gr", "he": "il", "uk": "ua", "cs": "cz", "da": "dk", "sv": "se",
                    "nb": "no", "ja": "jp", "ko": "kr", "zh": "cn", "vi": "vn", "fil": "ph", "sw": "ke",
                    "ms": "my", "id": "id"}
_LAYOUT_FOR_LOCALE = {"en_US": "us", "en_GB": "gb", "en_IN": "in", "en_AU": "us", "en_CA": "us",
                      "pt_BR": "br", "es_MX": "latam", "zh_TW": "tw", "bn_IN": "in"}


def norm_locale(code: str) -> str:
    """'bn_BD.utf8' -> 'bn_BD.UTF-8'."""
    code = (code or "").strip()
    base, _dot, rest = code.partition(".")
    enc, _at, mod = rest.partition("@")
    if enc.lower() in ("utf8", "utf-8"):
        enc = "UTF-8"
    out = base + (("." + enc) if enc else "")
    return out + (("@" + mod) if mod else "")


def supported_locales(path=SUPPORTED_FILE):
    """Set of UTF-8 locales glibc can generate, or None if the list is not available."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    out = set()
    for line in lines:
        parts = line.split()
        if len(parts) >= 2 and parts[1].upper() == "UTF-8" and not line.startswith("#"):
            name = parts[0]
            base, at, mod = name.partition("@")
            if "." not in base:  # "bn_BD UTF-8" = bn_BD with UTF-8 characters = bn_BD.UTF-8
                name = base + ".UTF-8" + (at + mod)
            out.add(norm_locale(name))
    return out or None


def locale_list(supported_path=SUPPORTED_FILE):
    """[(locale, native, english)] sorted by English name; locales glibc cannot build are dropped."""
    sup = supported_locales(supported_path)
    items = [it for it in LOCALES if sup is None or it[0] in sup]
    if not items:
        items = [LOCALES[0]]
    return sorted(items, key=lambda it: it[2].lower())


def default_locale(env_lang=None, available=None) -> str:
    """Pick the live session's language if it is in the list, else US English."""
    available = available or [it[0] for it in LOCALES]
    lang = norm_locale(env_lang if env_lang is not None else os.environ.get("LANG", ""))
    if lang in available:
        return lang
    base = lang.split(".")[0]
    for code in available:
        if code.split(".")[0] == base:
            return code
    return "en_US.UTF-8"


def locale_display(code: str) -> str:
    for c, native, english in LOCALES:
        if c == code:
            return native if native == english else f"{native} \u2014 {english}"
    return code


def match(query: str, *fields) -> bool:
    """Case-insensitive, every word of the query must appear in one of the fields."""
    q = (query or "").lower().split()
    hay = " ".join(f or "" for f in fields).lower()
    return all(w in hay for w in q)


# ---- keyboard ----------------------------------------------------------------------------------
def parse_evdev_lst(text: str):
    """Return (layouts, variants): layouts = [(name, description)] sorted by description,
    variants = {layout: [(variant, description)]}."""
    section = None
    layouts = []
    variants = {}
    for raw in text.splitlines():
        if raw.startswith("!"):
            section = raw[1:].strip()
            continue
        line = raw.strip()
        if not line or section not in ("layout", "variant"):
            continue
        m = re.match(r"^(\S+)\s+(.*)$", line)
        if not m:
            continue
        name, desc = m.group(1), m.group(2).strip()
        if section == "layout":
            layouts.append((name, desc))
        else:
            lm = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", desc)
            if not lm:
                continue
            variants.setdefault(lm.group(1), []).append((name, lm.group(2).strip()))
    layouts.sort(key=lambda it: it[1].lower())
    for k in variants:
        variants[k].sort(key=lambda it: it[1].lower())
    return layouts, variants


def keyboard_lists(path=EVDEV_LST):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            layouts, variants = parse_evdev_lst(f.read())
    except OSError:
        layouts, variants = [], {}
    if not layouts:
        layouts = sorted(FALLBACK_LAYOUTS, key=lambda it: it[1].lower())
        variants = {k: list(v) for k, v in FALLBACK_VARIANTS.items()}
    return layouts, variants


def default_layout(locale: str, layouts, env_layout=None) -> str:
    """The live session's layout (XKB_DEFAULT_LAYOUT) if set, else one that fits the language."""
    names = {n for n, _d in layouts}
    env_layout = (env_layout if env_layout is not None else os.environ.get("XKB_DEFAULT_LAYOUT", ""))
    env_layout = env_layout.split(",")[0].strip()
    if env_layout and env_layout in names and env_layout != "us":
        return env_layout
    base = (locale or "").split(".")[0]
    lang, _u, terr = base.partition("_")
    for cand in (_LAYOUT_FOR_LOCALE.get(base), terr.lower() if terr else None, _LAYOUT_FOR_LANG.get(lang), lang):
        if cand and cand in names:
            return cand
    return "us" if "us" in names or not layouts else layouts[0][0]


# ---- time zones --------------------------------------------------------------------------------
def parse_zone_tab(text: str):
    """[(country_code, tz)] in file order."""
    out = []
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) >= 3:
            out.append((parts[0].strip(), parts[2].strip()))
    return out


def timezone_list(path=ZONE_TAB):
    """[(region, city_label, tz)] sorted by region then city; always contains Etc/UTC."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            pairs = parse_zone_tab(f.read())
    except OSError:
        pairs = [("BD", "Asia/Dhaka"), ("IN", "Asia/Kolkata"), ("GB", "Europe/London"),
                 ("US", "America/New_York"), ("US", "America/Los_Angeles"), ("DE", "Europe/Berlin")]
    seen = set()
    out = []
    for _cc, tz in pairs:
        if tz in seen or "/" not in tz:
            continue
        seen.add(tz)
        region, _s, city = tz.partition("/")
        out.append((region, city.replace("_", " ").replace("/", " \u2014 "), tz))
    out.append(("UTC", "Coordinated Universal Time", "Etc/UTC"))
    out.sort(key=lambda it: (it[0] == "UTC", it[0], it[1]))
    return out


def zone_for_country(cc: str, path=ZONE_TAB):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            pairs = parse_zone_tab(f.read())
    except OSError:
        return None
    for c, tz in pairs:
        if c == cc.upper():
            return tz
    return None


def current_timezone(timedatectl_output=None, etc_timezone="/etc/timezone", localtime="/etc/localtime"):
    """Live session's time zone: `timedatectl show -p Timezone --value` output, /etc/timezone or
    the /etc/localtime link. None if unknown."""
    if timedatectl_output:
        v = timedatectl_output.strip()
        if v:
            return v
    try:
        with open(etc_timezone, encoding="utf-8") as f:
            v = f.read().strip()
            if v:
                return v
    except OSError:
        pass
    try:
        target = os.readlink(localtime)
        if "zoneinfo/" in target:
            return target.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    return None


def guess_timezone(current, locale, zones, zone_tab=ZONE_TAB) -> str:
    """The live session's zone if it is a real place; otherwise the first zone of the language's
    country (bn_BD -> Asia/Dhaka); otherwise UTC."""
    valid = {tz for _r, _c, tz in zones}
    if current and current in valid and current not in ("Etc/UTC", "UTC"):
        return current
    terr = (locale or "").split(".")[0].partition("_")[2]
    if terr:
        tz = zone_for_country(terr, zone_tab)
        if tz and tz in valid:
            return tz
    return "Etc/UTC"


def local_time_preview(tz: str, now=None) -> str:
    """'14:05, Thursday 24 December' in that zone ('' if the zone is unknown)."""
    try:
        from zoneinfo import ZoneInfo
        zone = ZoneInfo(tz)
    except Exception:  # noqa: BLE001 - unknown zone / no tzdata
        return ""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    t = now.astimezone(zone)
    return f"{t:%H:%M}, {t:%A} {t.day} {t:%B}"
