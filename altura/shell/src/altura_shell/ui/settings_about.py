"""Settings > About: device name (renamable), maker/model, hardware, Altura OS version, kernel,
firmware mode, boot logo source, Wi-Fi hardware summary, and a Copy button for all of it."""
import platform
import socket

from gi.repository import Gdk, Gtk

from . import settings_common as c
from .. import VERSION, layout, sysinfo
from ..sysconf import about, brand, validate

HELPER = "/usr/libexec/altura/altura-settings-helper"


class AboutPage:
    def __init__(self, win):
        self.win = win
        self.info = sysinfo.collect()
        self.dmi = about.dmi_info()
        self.brand = brand.read()
        self.details = []
        self.page = c.page(self._head(), self._device(), self._software())
        c.in_thread(self._slow_facts, self._show_slow)

    def _head(self):
        g = c.group()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, halign=Gtk.Align.CENTER, margin_top=6)
        img = Gtk.Image.new_from_icon_name("altura")
        img.set_pixel_size(96)
        box.append(img)
        self.host_label = Gtk.Label(label=socket.gethostname())
        self.host_label.add_css_class("about-title")
        box.append(self.host_label)
        model = about.device_name(self.dmi)
        if model == "Unknown" and (self.brand.get("vendor") or self.brand.get("product")):
            model = " ".join(x for x in (self.brand.get("vendor"), self.brand.get("product")) if x)
        self.model = model
        sub = Gtk.Label(label=model)
        sub.add_css_class("dim-label")
        box.append(sub)
        btns = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, margin_top=6)
        rename = Gtk.Button(label="Rename this PC")
        rename.add_css_class("pill")
        rename.connect("clicked", lambda *_a: self._rename())
        copy = Gtk.Button(label="Copy")
        copy.add_css_class("pill")
        copy.set_tooltip_text("Copy all details to the clipboard")
        copy.connect("clicked", lambda *_a: self._copy())
        btns.append(rename)
        btns.append(copy)
        box.append(btns)
        g.add(box)
        return g

    def _add(self, g, label, value, icon=None):
        r = c.row(label, value or "Unknown", icon)
        g.add(r)
        self.details.append([label, value or "Unknown", r])
        return r

    def _device(self):
        g = c.group("Device specifications")
        self.device_name_row = self._add(g, "Device name", socket.gethostname(), "computer-symbolic")
        self._add(g, "Maker and model", self.model, "computer-symbolic")
        self._add(g, "Processor", self.info["cpu"], "system-run-symbolic")
        self._add(g, "Memory (RAM)", self.info["memory"], "media-flash-symbolic")
        self.gpu_row = self._add(g, "Graphics", "Looking...", "video-display-symbolic")
        self.disk_row = self._add(g, "Storage", "Looking...", "drive-harddisk-symbolic")
        self.wifi_row = self._add(g, "Wi-Fi", "Looking...", "network-wireless-symbolic")
        self._add(g, "Firmware", about.firmware_mode() + (f", {self.dmi['bios_version']}"
                                                          if self.dmi.get("bios_version") else ""),
                  "application-x-firmware-symbolic")
        src = self.brand.get("logo_source")
        self._add(g, "Boot logo", brand.SOURCES.get(src, "Unknown (no record from this start)") if src
                  else "Unknown (no record from this start)", "image-x-generic-symbolic")
        return g

    def _software(self):
        g = c.group("Software")
        self._add(g, "Operating system", self.info["name"], "altura")
        self._add(g, "Version", f"{self.info['version'] or 'unknown'}")
        self._add(g, "Kernel", platform.release())
        self._add(g, "Architecture", self.info["machine"])
        osr = self.info["os_release"]
        if "debian" in osr.get("ID_LIKE", "").split() or osr.get("ID") == "debian":
            self._add(g, "Package base", "Debian 13 (trixie)")
        self._add(g, "Desktop", f"altura-shell {VERSION} on {layout.compositor_name()} (Wayland)")
        return g

    def _slow_facts(self):
        r = self.win.runner
        gpu = about.parse_lspci_gpus(r.run(["lspci"], timeout=10).out)
        disks = about.parse_lsblk_disks(r.run(about.LSBLK_ARGV, timeout=10).out)
        wifi = ""
        try:
            from .. import netctl
        except Exception:  # noqa: BLE001 - the network module is optional
            netctl = None
        wifi = about.wifi_summary(netctl)
        return gpu, disks, wifi

    def _show_slow(self, res):
        if isinstance(res, Exception):
            return
        gpu, disks, wifi = res
        self._set(self.gpu_row, "; ".join(gpu) or "Unknown")
        self._set(self.disk_row, "; ".join(f"{sysinfo.human_bytes(d['size'])} {d['kind']}"
                                           + (f" ({d['model']})" if d["model"] else "") for d in disks) or "Unknown")
        self._set(self.wifi_row, wifi or "See Network & internet for Wi-Fi details")

    def _set(self, r, value):
        c.set_subtitle(r, value)
        for d in self.details:
            if d[2] is r:
                d[1] = value

    def _copy(self):
        text = about.details_text([(d[0], d[1]) for d in self.details])
        disp = Gdk.Display.get_default()
        if disp is not None:
            disp.get_clipboard().set(text)
            self.win.toast("Details copied")

    def _rename(self):
        def ok(vals):
            name = vals["name"].strip()
            try:
                validate.hostname(name)
            except validate.Invalid as exc:
                self.win.toast(str(exc))
                return

            def done(r):
                if r.ok:
                    self.host_label.set_label(name)
                    self._set(self.device_name_row, name)
                    self.win.toast("This PC has been renamed")
                else:
                    self.win.toast(f"Not renamed: {c.error_text(r)}")
            c.run(self.win, ["pkexec", HELPER, "set-hostname", name], done, timeout=300)
        c.entry_dialog(self.win, "Rename this PC", "Letters, digits and hyphens. Other devices on the network see "
                       "this name.", [("name", "Device name", False, socket.gethostname())], "Rename", ok)


def build_page(win):
    return AboutPage(win).page
