"""Experience UI glass look for the installer window (GTK 4 CSS, dark only).
Colours come from altura/branding/palette.json (deep, night, sky, cyan, violet, mint, amber, danger)."""
from __future__ import annotations

import os

WALLPAPER_NAMES = ("altura-glass-dark-2560x1600.jpg", "altura-glass-dark.jpg", "altura-glass-dark-3840x2160.jpg")
WALLPAPER_DIRS = ("/usr/share/altura/wallpapers",
                  os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "shell", "data", "wallpapers"))
MARK_FILES = ("/usr/share/altura/branding/altura-mark.svg",
              "/usr/share/icons/hicolor/scalable/apps/altura.svg",
              os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "branding", "altura-mark.svg"))

# colours of the disk bar segments (palette names in comments)
SEGMENT_COLOURS = {
    "esp": "#7C86B8",       # mist, darker
    "os": "#3D8BFF",        # sky
    "other": ("#8B5CF6", "#3CD6E8", "#F472B6", "#FBBF24"),  # violet, cyan, rose, amber
    "free": "rgba(255,255,255,0.16)",
    "new": "#34D399",       # mint: where Altura OS goes
    "erase": "#F87171",     # danger
}


def find_first(paths):
    for p in paths:
        if p and os.path.isfile(p):
            return os.path.abspath(p)
    return None


def wallpaper_path():
    env = os.environ.get("ALTURA_INSTALLER_WALLPAPER")
    if env:
        return env if os.path.isfile(env) else None
    return find_first(os.path.join(d, n) for d in WALLPAPER_DIRS for n in WALLPAPER_NAMES)


def mark_path():
    return find_first(MARK_FILES)


def css(wallpaper=None, tablet=False):
    s = 1.15 if tablet else 1.0

    def px(v):
        return f"{int(round(v * s))}px"

    if wallpaper:
        uri = "file://" + wallpaper.replace('"', "%22")
        bg = (f'background-image: linear-gradient(rgba(6, 10, 28, 0.58), rgba(6, 10, 28, 0.70)), url("{uri}");'
              " background-size: cover; background-position: center;")
    else:
        bg = "background-image: linear-gradient(160deg, #141B3D, #0A0F24 60%, #2B2F7A);"
    return f"""
window.altura-installer {{ {bg} color: #F4F6FF; }}
window.altura-installer headerbar {{ background: transparent; box-shadow: none; border: none; }}
.altura-installer .nav-bar {{
  background-color: rgba(10, 15, 36, 0.66); border-top: 1px solid rgba(255, 255, 255, 0.10);
  padding: {px(10)} {px(18)};
}}
.altura-installer .glass-card {{
  background-color: rgba(20, 27, 61, 0.70); border: 1px solid rgba(255, 255, 255, 0.13);
  border-radius: {px(20)}; padding: {px(16)} {px(18)};
  box-shadow: 0 14px 40px rgba(0, 0, 0, 0.35), inset 0 1px rgba(255, 255, 255, 0.06);
}}
.altura-installer .glass-card.danger {{ background-color: rgba(120, 24, 36, 0.62); border-color: rgba(248, 113, 113, 0.55); }}
.altura-installer .glass-card.note {{ background-color: rgba(43, 47, 122, 0.55); }}
.altura-installer .glass-card.selected {{ border-color: #3D8BFF; box-shadow: 0 0 0 2px rgba(61, 139, 255, 0.55),
  0 14px 40px rgba(0, 0, 0, 0.35); }}
.altura-installer list, .altura-installer list.boxed-list {{ background-color: rgba(255, 255, 255, 0.05);
  border-radius: {px(14)}; }}
.altura-installer list.boxed-list {{ border: 1px solid rgba(255, 255, 255, 0.10); box-shadow: none; }}
.altura-installer list > row {{ min-height: {px(44)}; }}
.altura-installer list > row:selected {{ background-color: rgba(61, 139, 255, 0.30); }}
.altura-installer list.picker > row {{ padding: {px(6)} {px(12)}; border-radius: {px(10)}; }}
.altura-installer list.picker {{ background: transparent; }}
.altura-installer .region-header {{ color: #3CD6E8; font-weight: 700; padding: {px(10)} {px(12)} {px(4)} {px(12)}; }}
.altura-installer .page-title {{ font-size: {px(28)}; font-weight: 800; }}
.altura-installer .page-subtitle {{ color: rgba(244, 246, 255, 0.75); font-size: {px(15)}; }}
.altura-installer .section-title {{ font-weight: 700; font-size: {px(15)}; }}
.altura-installer .dim {{ color: rgba(244, 246, 255, 0.68); }}
.altura-installer .warn-text {{ color: #FBBF24; }}
.altura-installer .error-text {{ color: #FCA5A5; }}
.altura-installer .ok-icon {{ color: #34D399; }}
.altura-installer .warn-icon {{ color: #FBBF24; }}
.altura-installer .error-icon {{ color: #F87171; }}
.altura-installer .info-icon {{ color: #B8C2E6; }}
.altura-installer button.nav {{ min-height: {px(44)}; min-width: {px(120)}; border-radius: 999px; font-weight: 700;
  padding: 0 {px(22)}; }}
.altura-installer button.big {{ min-height: {px(48)}; border-radius: 999px; padding: 0 {px(26)}; font-weight: 700; }}
.altura-installer .step-dot {{ min-width: {px(8)}; min-height: {px(8)}; border-radius: 999px;
  background-color: rgba(255, 255, 255, 0.25); }}
.altura-installer .step-dot.done {{ background-color: rgba(61, 139, 255, 0.70); }}
.altura-installer .step-dot.current {{ min-width: {px(26)}; background-color: #3D8BFF; }}
.altura-installer .legend-dot {{ min-width: {px(12)}; min-height: {px(12)}; border-radius: 999px; }}
.altura-installer .option-row {{ padding: {px(10)} {px(6)}; }}
.altura-installer .option-title {{ font-weight: 700; font-size: {px(15)}; }}
.altura-installer checkbutton {{ min-height: {px(28)}; }}
.altura-installer .slide {{ background-image: linear-gradient(135deg, rgba(61, 139, 255, 0.35), rgba(139, 92, 246, 0.30));
  border-radius: {px(20)}; padding: {px(20)} {px(24)}; border: 1px solid rgba(255, 255, 255, 0.14); }}
.altura-installer .slide-title {{ font-size: {px(20)}; font-weight: 800; }}
.altura-installer progressbar trough {{ min-height: {px(10)}; border-radius: 999px; background-color: rgba(255,255,255,0.12); }}
.altura-installer progressbar progress {{ min-height: {px(10)}; border-radius: 999px;
  background-image: linear-gradient(90deg, #3D8BFF, #3CD6E8); }}
.altura-installer textview.log, .altura-installer textview.log text {{ background-color: rgba(0, 0, 0, 0.35);
  color: #DDE3FF; font-family: monospace; font-size: {px(12)}; }}
.altura-installer entry.test-entry {{ min-height: {px(44)}; border-radius: {px(12)}; }}
.altura-installer searchentry {{ min-height: {px(40)}; border-radius: 999px; }}
.altura-installer .bold-action {{ font-weight: 800; font-size: {px(15)}; }}
.altura-installer .done-ok image.icon {{ color: #34D399; }}
.altura-installer .done-fail image.icon {{ color: #F87171; }}
.altura-installer .mono {{ font-family: monospace; }}
"""
