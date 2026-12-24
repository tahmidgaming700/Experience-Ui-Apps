"""The Settings page registry (sidebar sections, keywords, old page names). Pure Python."""

# (section, [(key, title, icon, module, keywords)])
SECTIONS = (
    ("System", (
        ("display", "Display", "video-display-symbolic", "display",
         "screen monitor resolution refresh rate scale scaling zoom rotation orientation brightness night light"),
        ("sound", "Sound", "audio-volume-high-symbolic", "sound",
         "audio volume speakers headphones microphone input output mute"),
        ("notifications", "Notifications", "preferences-system-notifications-symbolic", "notifications",
         "do not disturb dnd alerts banners"),
        ("power", "Power & battery", "battery-good-symbolic", "power",
         "battery sleep suspend lid power button screen off idle lock timeout energy"),
        ("storage", "Storage", "drive-harddisk-symbolic", "storage", "disk space free usage drives"),
    )),
    ("Connections", (
        ("network", "Network & internet", "network-wireless-symbolic", "network",
         "wifi wi-fi wireless ethernet internet hotspot vpn airplane flight mode proxy"),
        ("bluetooth", "Bluetooth", "bluetooth-active-symbolic", "bluetooth", "bluetooth pair headset devices"),
        ("devices", "Devices", "input-mouse-symbolic", "devices",
         "printers printer mouse touchpad tap scrolling pointer speed keyboard layout tablet touch screen"),
    )),
    ("Personal", (
        ("personalization", "Personalization", "applications-graphics-symbolic", "personalization",
         "wallpaper background theme dark light accent colour color taskbar start menu tablet boot animation "
         "splash logo"),
        ("apps", "Apps", "view-app-grid-symbolic", "apps",
         "default apps browser mail startup autostart windows wine android waydroid flatpak flathub uninstall"),
        ("accounts", "Accounts", "system-users-symbolic", "accounts",
         "user name password sign in automatic login autologin"),
        ("time", "Time & language", "preferences-system-time-symbolic", "time",
         "date clock time zone timezone 24-hour ntp language region locale keyboard"),
        ("accessibility", "Accessibility", "preferences-desktop-accessibility-symbolic", "accessibility",
         "text size large cursor high contrast animations on-screen keyboard"),
    )),
    ("Updates & info", (
        ("update", "Update & security", "software-update-available-symbolic", "update",
         "updates upgrade packages security secure boot"),
        ("about", "About", "help-about-symbolic", "about",
         "device name hostname computer name processor cpu memory ram graphics gpu disk version kernel firmware"),
    )),
)
PAGES = tuple(p for _s, items in SECTIONS for p in items)
PAGE_KEYS = tuple(p[0] for p in PAGES)
# Page names used by Altura OS 1.0 and by other components, mapped to the pages above.
ALIASES = {
    "personalise": "personalization", "personalize": "personalization", "wallpaper": "personalization",
    "appearance": "personalization", "boot": "personalization", "boot-animation": "personalization",
    "tablet": "devices", "mouse": "devices", "touchpad": "devices", "keyboard": "devices",
    "printers": "devices", "printer": "devices",
    "wifi": "network", "wi-fi": "network", "internet": "network", "ethernet": "network",
    "bt": "bluetooth", "battery": "power", "volume": "sound", "audio": "sound",
    "language": "time", "region": "time", "datetime": "time", "date": "time", "clock": "time",
    "users": "accounts", "user": "accounts", "account": "accounts",
    "updates": "update", "security": "update", "system": "display", "dnd": "notifications",
}


def resolve_page(name):
    """Page key for a --page value (old 1.0 names and aliases accepted), or None."""
    if not name:
        return None
    name = name.strip().lower()
    if name in PAGE_KEYS:
        return name
    return ALIASES.get(name)


def page_from_args(args):
    """The --page value from a command line ('--page=NAME' or '--page NAME'; None if absent)."""
    page = None
    args = list(args[1:])
    for i, a in enumerate(args):
        if a.startswith("--page="):
            page = a.split("=", 1)[1]
        elif a == "--page" and i + 1 < len(args):
            page = args[i + 1]
    return page


def search_matches(query, title, keywords, extra=""):
    q = " ".join((query or "").lower().split())
    if not q:
        return True
    hay = f"{title} {keywords} {extra}".lower()
    return all(word in hay for word in q.split())
