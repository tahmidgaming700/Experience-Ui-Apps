"""Shared widgets and helpers for the Altura OS Settings pages (GTK 4 + libadwaita).

Each page module exposes build_page(win) -> Gtk.Widget. `win` is the SettingsWindow: it offers
win.runner (sysconf.Runner), win.cfg / win.save(**changes) (shell.json), win.prefs / win.save_prefs()
(settings.json), win.toast(text), win.confirm(...), win.show_page(key).
"""
import shutil
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402


def in_thread(work, done=None):
    """Run work() in a thread, then done(result) in the GTK main loop."""
    def target():
        try:
            res = work()
        except Exception as exc:  # noqa: BLE001 - reported to the page instead of killing the thread silently
            res = exc
        if done is not None:
            GLib.idle_add(lambda: (done(res), False)[1])
    threading.Thread(target=target, daemon=True).start()


def run(win, argv, done=None, input_text=None, timeout=60):
    """Run argv with win.runner in a thread; done(Result) in the main loop."""
    in_thread(lambda: win.runner.run(argv, input_text=input_text, timeout=timeout), done)


def run_many(win, argvs, done=None):
    def work():
        res = None
        for a in argvs:
            res = win.runner.run(a)
            if not res.ok:
                return res
        return res
    in_thread(work, done)


def have(prog):
    return shutil.which(prog) is not None


def page(*groups):
    p = Adw.PreferencesPage()
    for g in groups:
        p.add(g)
    return p


def group(title="", description=""):
    g = Adw.PreferencesGroup(title=GLib.markup_escape_text(title or ""))
    if description:
        g.set_description(GLib.markup_escape_text(description))
    return g


def row(title, subtitle="", icon=None, selectable=True):
    r = Adw.ActionRow(title=GLib.markup_escape_text(title), subtitle=GLib.markup_escape_text(subtitle or ""))
    r.set_subtitle_selectable(selectable)
    if icon:
        r.add_prefix(Gtk.Image.new_from_icon_name(icon))
    return r


def set_subtitle(r, text):
    r.set_subtitle(GLib.markup_escape_text(text or ""))


def status_row(title, ok, text_ok, text_bad, icon=None):
    r = row(title, text_ok if ok else text_bad, icon)
    img = Gtk.Image.new_from_icon_name("emblem-ok-symbolic" if ok else "dialog-information-symbolic")
    if ok:
        img.add_css_class("success")
    r.add_suffix(img)
    return r


def button(label, cb, suggested=False, destructive=False, icon=None):
    b = Gtk.Button(valign=Gtk.Align.CENTER)
    if icon and label:
        b.set_child(Adw.ButtonContent(icon_name=icon, label=label))
    elif icon:
        b.set_icon_name(icon)
        b.set_tooltip_text(label)
    else:
        b.set_label(label)
    if suggested:
        b.add_css_class("suggested-action")
    if destructive:
        b.add_css_class("destructive-action")
    b.connect("clicked", lambda *_a: cb())
    return b


def button_row(title, subtitle, label, cb, icon=None, **kw):
    r = row(title, subtitle, icon)
    r.add_suffix(button(label, cb, **kw))
    return r


def switch_row(title, subtitle, active, on_change):
    r = Adw.SwitchRow(title=GLib.markup_escape_text(title), subtitle=GLib.markup_escape_text(subtitle or ""))
    r.set_active(bool(active))
    r.connect("notify::active", lambda w, _p: on_change(w.get_active()))
    return r


def combo_row(title, subtitle, labels, selected, on_change):
    r = Adw.ComboRow(title=GLib.markup_escape_text(title), subtitle=GLib.markup_escape_text(subtitle or ""))
    r.set_model(Gtk.StringList.new(list(labels)))
    if 0 <= selected < len(labels):
        r.set_selected(selected)
    r._guard = False

    def changed(w, _p):
        if not w._guard:
            on_change(w.get_selected())
    r.connect("notify::selected", changed)
    return r


def set_combo_quiet(r, idx):
    r._guard = True
    r.set_selected(idx)
    r._guard = False


def spinner_row(title):
    r = row(title, "Loading...")
    sp = Gtk.Spinner(spinning=True, valign=Gtk.Align.CENTER)
    r.add_suffix(sp)
    return r


def clear_group(g, rows):
    for r in rows:
        g.remove(r)
    rows.clear()


def open_uri(win, uri):
    win.runner.spawn(["xdg-open", uri])


def entry_dialog(win, heading, body, fields, ok_label, on_ok):
    """Small form dialog. fields: [(key, label, password, initial)]. on_ok({key: text})."""
    dlg = Adw.MessageDialog(transient_for=win, heading=heading, body=body)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    entries = {}
    for key, label, password, initial in fields:
        e = Gtk.PasswordEntry(show_peek_icon=True) if password else Gtk.Entry()
        if hasattr(e, "set_placeholder_text"):
            e.set_placeholder_text(label)
        e.set_property("placeholder-text", label)
        if initial:
            e.set_text(initial)
        box.append(e)
        entries[key] = e
    dlg.set_extra_child(box)
    dlg.add_response("cancel", "Cancel")
    dlg.add_response("ok", ok_label)
    dlg.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
    dlg.set_default_response("ok")

    def resp(_d, r):
        if r == "ok":
            on_ok({k: e.get_text() for k, e in entries.items()})
    dlg.connect("response", resp)
    dlg.present()
    return dlg


def file_dialog(win, title, mimes, on_path):
    dlg = Gtk.FileDialog(title=title)
    filt = Gtk.FileFilter()
    filt.set_name("Pictures")
    for mt in mimes:
        filt.add_mime_type(mt)
    store = Gio.ListStore.new(Gtk.FileFilter)
    store.append(filt)
    dlg.set_filters(store)

    def done(d, res):
        try:
            f = d.open_finish(res)
        except GLib.Error:
            return
        if f is not None and f.get_path():
            on_path(f.get_path())
    dlg.open(win, None, done)


def error_text(res, fallback="Failed"):
    if isinstance(res, Exception):
        return str(res) or fallback
    text = (getattr(res, "err", "") or getattr(res, "out", "") or "").strip()
    return text.splitlines()[-1] if text else fallback


def unavailable_page(title, reason):
    st = Adw.StatusPage(title=title, description=reason, icon_name="dialog-information-symbolic")
    return st
