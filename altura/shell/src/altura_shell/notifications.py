"""org.freedesktop.Notifications server (Desktop Notifications Specification 1.2), so the shell can
show toasts and keep a notification centre with a count. The store is pure Python and unit-tested;
the D-Bus part uses Gio."""
import html
import re
import time

from . import VERSION

REASON_EXPIRED, REASON_DISMISSED, REASON_CLOSED_BY_CALL = 1, 2, 3
SERVER_INFO = ("Altura OS Shell", "Altura OS", VERSION, "1.2")
CAPABILITIES = ["body", "actions", "persistence", "icon-static"]
INTROSPECTION = """<node>
  <interface name="org.freedesktop.Notifications">
    <method name="Notify">
      <arg type="s" name="app_name" direction="in"/>
      <arg type="u" name="replaces_id" direction="in"/>
      <arg type="s" name="app_icon" direction="in"/>
      <arg type="s" name="summary" direction="in"/>
      <arg type="s" name="body" direction="in"/>
      <arg type="as" name="actions" direction="in"/>
      <arg type="a{sv}" name="hints" direction="in"/>
      <arg type="i" name="expire_timeout" direction="in"/>
      <arg type="u" name="id" direction="out"/>
    </method>
    <method name="CloseNotification"><arg type="u" name="id" direction="in"/></method>
    <method name="GetCapabilities"><arg type="as" name="capabilities" direction="out"/></method>
    <method name="GetServerInformation">
      <arg type="s" name="name" direction="out"/>
      <arg type="s" name="vendor" direction="out"/>
      <arg type="s" name="version" direction="out"/>
      <arg type="s" name="spec_version" direction="out"/>
    </method>
    <signal name="NotificationClosed"><arg type="u" name="id"/><arg type="u" name="reason"/></signal>
    <signal name="ActionInvoked"><arg type="u" name="id"/><arg type="s" name="action_key"/></signal>
  </interface>
</node>"""


def plain_text(body):
    """Notification body markup -> plain text (tags removed, entities decoded)."""
    text = re.sub(r"<br\s*/?>", "\n", body or "", flags=re.I)
    text = re.sub(r"<[^>]{0,200}>", "", text)
    return html.unescape(text).strip()


class Notification:
    __slots__ = ("id", "app_name", "icon", "summary", "body", "actions", "urgency", "timeout_ms", "time")

    def __init__(self, nid, app_name, icon, summary, body, actions, urgency=1, timeout_ms=-1):
        self.id, self.app_name, self.icon = nid, app_name, icon
        self.summary, self.body = summary, plain_text(body)
        pairs = list(actions or [])
        self.actions = [(pairs[i], pairs[i + 1]) for i in range(0, len(pairs) - 1, 2)]
        self.urgency, self.timeout_ms, self.time = urgency, timeout_ms, time.time()


class Store:
    def __init__(self, limit=100):
        self.items = []
        self.limit = limit
        self._next = 1

    def add(self, app_name, replaces_id, icon, summary, body, actions, urgency=1, timeout_ms=-1):
        if replaces_id and any(n.id == replaces_id for n in self.items):
            nid = replaces_id
            self.items = [n for n in self.items if n.id != replaces_id]
        else:
            nid = self._next
            self._next += 1
        n = Notification(nid, app_name, icon, summary, body, actions, urgency, timeout_ms)
        self.items.insert(0, n)
        del self.items[self.limit:]
        return n

    def remove(self, nid):
        before = len(self.items)
        self.items = [n for n in self.items if n.id != nid]
        return len(self.items) != before

    def clear(self):
        ids = [n.id for n in self.items]
        self.items = []
        return ids

    def get(self, nid):
        return next((n for n in self.items if n.id == nid), None)

    def __len__(self):
        return len(self.items)


class Server:
    """on_added(notification), on_removed(id) are UI callbacks."""

    def __init__(self, store, on_added, on_removed):
        self.store, self.on_added, self.on_removed = store, on_added, on_removed
        self.connection = None
        self.owned = False

    def start(self):
        from gi.repository import Gio
        self._node = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION)
        Gio.bus_own_name(Gio.BusType.SESSION, "org.freedesktop.Notifications",
                         Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT | Gio.BusNameOwnerFlags.REPLACE,
                         self._on_bus, self._on_name_acquired, self._on_name_lost)

    def _on_bus(self, connection, _name):
        self.connection = connection
        connection.register_object("/org/freedesktop/Notifications", self._node.interfaces[0],
                                   self._on_call, None, None)

    def _on_name_acquired(self, *_a):
        self.owned = True

    def _on_name_lost(self, *_a):
        self.owned = False

    def _on_call(self, _conn, _sender, _path, _iface, method, params, invocation):
        from gi.repository import GLib
        if method == "Notify":
            app, replaces, icon, summary, body, actions, hints, timeout = params.unpack()
            urgency = hints.get("urgency", 1) if isinstance(hints, dict) else 1
            n = self.store.add(app, replaces, icon or (hints.get("image-path", "") if isinstance(hints, dict) else ""),
                               summary, body, actions, int(urgency) if isinstance(urgency, int) else 1, timeout)
            invocation.return_value(GLib.Variant("(u)", (n.id,)))
            self.on_added(n)
        elif method == "CloseNotification":
            (nid,) = params.unpack()
            if self.store.remove(nid):
                self.emit_closed(nid, REASON_CLOSED_BY_CALL)
                self.on_removed(nid)
            invocation.return_value(None)
        elif method == "GetCapabilities":
            invocation.return_value(GLib.Variant("(as)", (CAPABILITIES,)))
        elif method == "GetServerInformation":
            invocation.return_value(GLib.Variant("(ssss)", SERVER_INFO))
        else:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)

    def emit_closed(self, nid, reason):
        from gi.repository import GLib
        if self.connection:
            self.connection.emit_signal(None, "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
                                        "NotificationClosed", GLib.Variant("(uu)", (nid, reason)))

    def invoke_action(self, nid, key="default"):
        from gi.repository import GLib
        if self.connection:
            self.connection.emit_signal(None, "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
                                        "ActionInvoked", GLib.Variant("(us)", (nid, key)))

    def dismiss(self, nid):
        if self.store.remove(nid):
            self.emit_closed(nid, REASON_DISMISSED)
            self.on_removed(nid)

    def dismiss_all(self):
        for nid in self.store.clear():
            self.emit_closed(nid, REASON_DISMISSED)
            self.on_removed(nid)
