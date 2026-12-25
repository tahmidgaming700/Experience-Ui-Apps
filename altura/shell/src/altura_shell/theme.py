"""Altura OS glass styling for the shell and its apps (GTK 4 CSS)."""
from .config import ACCENTS


def _rgb(hex_colour):
    h = hex_colour.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgba(hex_colour, alpha):
    r, g, b = _rgb(hex_colour)
    return f"rgba({r}, {g}, {b}, {alpha})"


# Phone layout sizes, in logical pixels (a 1080 px wide screen at scale 3 is 360 logical pixels wide).
PHONE_STATUS_BAR = 32
PHONE_NAV_BAR = 48
PHONE_SCALE = 1.1


def shell_css(accent="sky", color_scheme="dark", tablet=False, phone=False):
    acc = ACCENTS.get(accent, ACCENTS["sky"])
    dark = color_scheme != "light"
    fg = "#F4F6FF" if dark else "#0A0F24"
    fg_dim = "rgba(244, 246, 255, 0.70)" if dark else "rgba(10, 15, 36, 0.65)"
    panel = "rgba(14, 19, 44, 0.66)" if dark else "rgba(244, 246, 255, 0.72)"
    flyout = "rgba(16, 22, 50, 0.90)" if dark else "rgba(246, 248, 255, 0.94)"
    border = "rgba(255, 255, 255, 0.14)" if dark else "rgba(10, 15, 36, 0.12)"
    hover = "rgba(255, 255, 255, 0.10)" if dark else "rgba(10, 15, 36, 0.07)"
    press = "rgba(255, 255, 255, 0.16)" if dark else "rgba(10, 15, 36, 0.12)"
    tile = "rgba(255, 255, 255, 0.06)" if dark else "rgba(255, 255, 255, 0.60)"
    entry = "rgba(255, 255, 255, 0.10)" if dark else "rgba(255, 255, 255, 0.85)"
    desk_fg = "#FFFFFF" if dark else "#0A0F24"
    desk_shadow = "0 1px 3px rgba(0, 0, 0, 0.8)" if dark else "0 1px 2px rgba(255, 255, 255, 0.9)"
    scale = PHONE_SCALE if phone else (1.25 if tablet else 1.0)
    px = lambda v: f"{int(round(v * scale))}px"  # noqa: E731
    return f"""
window.altura-layer, window.altura-layer > * {{ background: transparent; }}
.altura {{ color: {fg}; font-family: "Inter", "Cantarell", sans-serif; font-size: {px(13)}; }}
.altura label.dim {{ color: {fg_dim}; }}
.altura .panel {{
  background-color: {panel};
  border-top: 1px solid {border};
  box-shadow: inset 0 1px rgba(255, 255, 255, 0.06);
}}
.altura .panel-glass {{ background-color: {rgba('#0A0F24', 0.38) if dark else rgba('#F4F6FF', 0.45)}; }}
.altura button.taskbar-button, .altura button.flat-tile, .altura button.tray-button {{
  background: transparent; border: none; box-shadow: none; color: {fg};
  border-radius: {px(10)}; padding: {px(4)} {px(6)}; min-height: {px(36)}; min-width: {px(36)};
  transition: background-color 120ms ease-out;
}}
.altura button.taskbar-button:hover, .altura button.flat-tile:hover, .altura button.tray-button:hover {{ background-color: {hover}; }}
.altura button.taskbar-button:active, .altura button.flat-tile:active, .altura button.tray-button:active {{ background-color: {press}; }}
.altura menubutton.tray-button > button, .altura menubutton.tray-button > button:checked {{
  background: transparent; border: none; box-shadow: none; color: {fg}; min-height: {px(36)}; min-width: {px(36)};
  border-radius: {px(10)};
}}
.altura menubutton.tray-button > button:hover {{ background-color: {hover}; }}
.altura button.taskbar-button.active {{ background-color: {hover}; }}
.altura .run-indicator {{ min-width: {px(6)}; min-height: 3px; border-radius: 2px; background-color: {fg_dim}; }}
.altura .run-indicator.active {{ min-width: {px(16)}; background-color: {acc}; }}
.altura entry.search, .altura .search-pill {{
  background-color: {entry}; color: {fg}; border-radius: 999px; border: 1px solid {border};
  min-height: {px(34)}; padding: 0 {px(12)}; box-shadow: none; outline: none;
}}
.altura entry.search:focus-within {{ border-color: {acc}; }}
.altura .flyout {{
  background-color: {flyout}; border: 1px solid {border}; border-radius: {px(20)};
  box-shadow: 0 18px 48px rgba(0, 0, 0, 0.45), inset 0 1px rgba(255, 255, 255, 0.06);
  padding: {px(18)};
}}
.altura .section-title {{ font-weight: 700; font-size: {px(14)}; }}
.altura .big-clock {{ font-size: {px(30)}; font-weight: 300; }}
.altura .app-tile {{ padding: {px(8)} {px(4)}; border-radius: {px(14)}; }}
.altura .app-tile label {{ font-size: {px(12)}; }}
.altura .app-row {{ padding: {px(6)} {px(10)}; border-radius: {px(12)}; }}
.altura .app-row.selected, .altura .app-tile.selected {{ background-color: {rgba(acc, 0.22)}; }}
.altura .letter-header {{ color: {acc}; font-weight: 700; margin-top: {px(8)}; margin-left: {px(10)}; }}
.altura .user-bar {{ border-top: 1px solid {border}; padding-top: {px(12)}; margin-top: {px(6)}; }}
.altura .pill-button {{
  background-color: {tile}; border: 1px solid {border}; border-radius: 999px; color: {fg};
  padding: {px(6)} {px(14)}; box-shadow: none;
}}
.altura .pill-button:hover {{ background-color: {hover}; }}
.altura .qs-toggle {{
  background-color: {tile}; border: 1px solid {border}; border-radius: {px(16)}; color: {fg};
  padding: {px(10)} {px(12)}; min-height: {px(48)}; box-shadow: none;
}}
.altura .qs-toggle:checked, .altura .qs-toggle.on {{ background-color: {acc}; background-image: none;
  color: #FFFFFF; border-color: transparent; }}
.altura .qs-toggle:checked label.dim, .altura .qs-toggle.on label.dim {{ color: rgba(255, 255, 255, 0.85); }}
.altura scale trough {{ background-color: {hover}; border-radius: 999px; min-height: {px(6)}; }}
.altura scale highlight {{ background-color: {acc}; border-radius: 999px; }}
.altura scale slider {{ background-color: #FFFFFF; min-width: {px(18)}; min-height: {px(18)}; border-radius: 999px;
  box-shadow: 0 1px 4px rgba(0,0,0,0.4); }}
.altura .badge {{ background-color: {acc}; color: #FFFFFF; border-radius: 999px; font-size: {px(10)};
  font-weight: 700; padding: 0 {px(5)}; min-width: {px(10)}; }}
.altura .toast {{
  background-color: {flyout}; border: 1px solid {border}; border-radius: {px(18)}; padding: {px(14)};
  box-shadow: 0 12px 36px rgba(0, 0, 0, 0.45);
}}
.altura .notif-card {{ background-color: {tile}; border: 1px solid {border}; border-radius: {px(14)}; padding: {px(10)}; }}
.altura .desktop-icon {{ border-radius: {px(12)}; padding: {px(6)}; }}
.altura .desktop-icon label {{ color: {desk_fg}; text-shadow: {desk_shadow}; font-size: {px(12)}; }}
.altura .desktop-icon:hover {{ background-color: rgba(255, 255, 255, 0.14); }}
.altura .power-item {{ padding: {px(8)} {px(12)}; border-radius: {px(10)}; }}
.altura popover > contents {{ background-color: {flyout}; border: 1px solid {border}; border-radius: {px(14)}; color: {fg}; }}
.altura calendar {{ background: transparent; border: none; color: {fg}; }}
.altura calendar > grid > label.day-number:selected {{ background-color: {acc}; color: #FFFFFF; border-radius: 999px; }}
.altura calendar > grid > label.today {{ box-shadow: inset 0 -2px {acc}; }}
.altura scrollbar {{ background: transparent; }}
.altura list, .altura listview, .altura flowbox, .altura scrolledwindow, .altura viewport {{ background: transparent; color: {fg}; }}
.altura list > row {{ background: transparent; border-radius: {px(12)}; padding: 0; }}
.altura list > row:hover {{ background-color: {hover}; }}
.altura list > row:selected, .altura list > row:selected:hover {{ background-color: {rgba(acc, 0.28)}; color: {fg}; }}
.altura flowbox > flowboxchild {{ background: transparent; padding: 0; }}
.altura flowbox > flowboxchild:hover {{ background: transparent; }}
.altura .backdrop {{ background-color: rgba(5, 8, 20, 0.28); }}
""" + (phone_css(acc, dark, fg, fg_dim, panel, flyout, border, hover, press, tile) if phone else "")


def phone_css(acc, dark, fg, fg_dim, panel, flyout, border, hover, press, tile):
    """Extra rules for the phone layout (status bar, navigation bar, home, switcher, banner)."""
    bar = "rgba(8, 11, 28, 0.82)" if dark else "rgba(244, 246, 255, 0.88)"
    warn_bg = "#B45309" if dark else "#FDE68A"
    warn_fg = "#FFFFFF" if dark else "#451A03"
    return f"""
.altura .phone-statusbar {{ background-color: {bar}; min-height: {PHONE_STATUS_BAR}px; padding: 0 12px;
  font-size: 13px; font-weight: 600; }}
.altura .phone-statusbar label {{ color: {fg}; }}
.altura .phone-banner {{ background-color: {warn_bg}; color: {warn_fg}; font-size: 12px; font-weight: 600;
  padding: 3px 10px; }}
.altura .phone-navbar {{ background-color: {bar}; min-height: {PHONE_NAV_BAR}px; border-top: 1px solid {border}; }}
.altura button.nav-button {{ background: transparent; border: none; box-shadow: none; color: {fg};
  min-height: {PHONE_NAV_BAR - 8}px; border-radius: 999px; margin: 4px 18px; }}
.altura button.nav-button:hover {{ background-color: {hover}; }}
.altura button.nav-button:active {{ background-color: {press}; }}
.altura .phone-home-bg {{ background-color: {"#0A0F24" if dark else "#DDE3F5"}; }}
.altura.phone-home .flyout {{ background-color: transparent; border: none; box-shadow: none; padding: 12px; }}
.altura.phone-home .app-tile label {{ color: {"#FFFFFF" if dark else "#0A0F24"};
  text-shadow: {"0 1px 3px rgba(0, 0, 0, 0.8)" if dark else "none"}; font-size: 12px; }}
.altura .phone-sheet.flyout {{ border-radius: 0 0 24px 24px; margin: 0; padding: 14px; }}
.altura .switcher-card {{ background-color: {flyout}; border: 1px solid {border}; border-radius: 18px;
  padding: 12px; min-height: 150px; }}
.altura .switcher-card label.title {{ font-weight: 700; }}
.altura .power-sheet.flyout {{ min-width: 300px; }}
.altura .power-sheet .power-item {{ min-height: 40px; }}
.altura .power-sheet label.error {{ color: {"#FCA5A5" if dark else "#B91C1C"}; }}
"""


APP_CSS = """
.altura-dialog .title-2 { font-size: 18px; font-weight: 700; }
.title-3 { font-size: 15px; font-weight: 700; }
"""


def install_app_css(Gtk, extra=""):
    from gi.repository import Gdk
    provider = Gtk.CssProvider()
    css = APP_CSS + extra
    try:
        provider.load_from_string(css)
    except AttributeError:  # GTK < 4.12
        provider.load_from_data(css.encode())
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                              Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    return provider
