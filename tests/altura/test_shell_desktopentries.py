"""Unit tests for altura-shell desktop-file parsing and app discovery (no GTK, no display).

  python3 -m unittest discover -s tests/altura -p 'test_shell*.py' -v
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "altura", "shell", "src"))

from altura_shell import desktopentries as de  # noqa: E402

BASIC = """# comment
[Desktop Entry]
Type=Application
Name=Files
Name[de]=Dateien
Name[de_AT]=Dateien AT
GenericName=File Manager
Comment=Access and organise files\\sand folders
Icon=org.gnome.Nautilus
Exec=nautilus --new-window %U
Categories=GNOME;GTK;Utility;Core;FileManager;
Keywords=folder;manager;explore;disk;filesystem;semi\\;colon;
MimeType=inode/directory;application/x-7z-compressed;
StartupWMClass=org.gnome.Nautilus
Actions=new-window;

[Desktop Action new-window]
Name=New Window
Exec=nautilus --new-window

[Other Group]
Name=Should not leak
"""


def write(base, rel, text):
    path = os.path.join(base, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def app(name, extra="", exec_="true"):
    return f"[Desktop Entry]\nType=Application\nName={name}\nExec={exec_}\n{extra}"


class ParseTests(unittest.TestCase):
    def test_basic_fields(self):
        e = de.parse_desktop_text(BASIC, "org.gnome.Nautilus.desktop", "/x", locales=[])
        self.assertEqual(e.name, "Files")
        self.assertEqual(e.generic_name, "File Manager")
        self.assertEqual(e.comment, "Access and organise files and folders")
        self.assertEqual(e.categories, ["GNOME", "GTK", "Utility", "Core", "FileManager"])
        self.assertIn("semi;colon", e.keywords)
        self.assertEqual(e.mime_types[0], "inode/directory")
        self.assertEqual(e.startup_wm_class, "org.gnome.Nautilus")
        self.assertEqual(e.actions, [("new-window", "New Window", "nautilus --new-window")])
        self.assertEqual(e.exec_name, "nautilus")

    def test_localised_name(self):
        self.assertEqual(de.parse_desktop_text(BASIC, locales=["de_AT", "de"]).name, "Dateien AT")
        self.assertEqual(de.parse_desktop_text(BASIC, locales=["de_CH", "de"]).name, "Dateien")
        self.assertEqual(de.parse_desktop_text(BASIC, locales=["fr"]).name, "Files")

    def test_locale_candidates(self):
        self.assertEqual(de.locale_candidates({"LANG": "de_DE.UTF-8"}), ["de_DE", "de"])
        self.assertEqual(de.locale_candidates({"LC_ALL": "sr_RS.UTF-8@latin"}),
                         ["sr_RS@latin", "sr_RS", "sr@latin", "sr"])
        self.assertEqual(de.locale_candidates({"LANG": "C.UTF-8"}), [])
        self.assertEqual(de.locale_candidates({}), [])

    def test_invalid_entries(self):
        self.assertIsNone(de.parse_desktop_text("[Desktop Entry]\nName=x\n"))  # no Type
        self.assertIsNone(de.parse_desktop_text("[Desktop Entry]\nType=Application\n"))  # no Name
        self.assertIsNone(de.parse_desktop_text("Name=x\nType=Application\n"))  # no group
        self.assertIsNone(de.parse_desktop_file("/nonexistent/file.desktop"))

    def test_first_duplicate_key_wins(self):
        e = de.parse_desktop_text("[Desktop Entry]\nType=Application\nName=A\nName=B\nExec=a\n", locales=[])
        self.assertEqual(e.name, "A")


class VisibilityTests(unittest.TestCase):
    def entry(self, extra):
        return de.parse_desktop_text(app("X", extra), "x.desktop", locales=[])

    def test_flags(self):
        show = lambda e, d=("Altura", "labwc"): de.should_show(e, list(d), which=lambda n: "/usr/bin/" + n)  # noqa: E731
        self.assertTrue(show(self.entry("")))
        self.assertFalse(show(self.entry("NoDisplay=true")))
        self.assertFalse(show(self.entry("Hidden=true")))
        self.assertFalse(show(self.entry("OnlyShowIn=KDE;")))
        self.assertTrue(show(self.entry("OnlyShowIn=KDE;Altura;")))
        self.assertTrue(show(self.entry("OnlyShowIn=altura;")))  # case-insensitive
        self.assertFalse(show(self.entry("NotShowIn=labwc;")))
        self.assertFalse(show(de.parse_desktop_text("[Desktop Entry]\nType=Link\nName=L\nURL=x\n")))
        self.assertFalse(show(de.parse_desktop_text("[Desktop Entry]\nType=Application\nName=N\n")))

    def test_try_exec(self):
        e = self.entry("TryExec=missing-program")
        self.assertFalse(de.should_show(e, [], which=lambda n: None))
        self.assertTrue(de.should_show(e, [], which=lambda n: "/usr/bin/x"))
        self.assertTrue(de.should_show(e, [], which=lambda n: None, check_try_exec=False))
        self.assertFalse(de.should_show(self.entry("TryExec=/nonexistent/abs/prog"), [], which=lambda n: None))


class DiscoveryTests(unittest.TestCase):
    def test_load_applications_priority_and_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            home, sys1, sys2 = (os.path.join(tmp, d) for d in ("home", "sys1", "sys2"))
            write(sys1, "applications/zeta.desktop", app("Zeta"))
            write(sys1, "applications/hidden-by-user.desktop", app("System Version"))
            write(sys2, "applications/hidden-by-user.desktop", app("Lower Priority"))
            write(sys2, "applications/alpha.desktop", app("alpha"))
            write(sys2, "applications/kde4/konsole.desktop", app("Konsole"))
            write(sys2, "applications/nodisp.desktop", app("Nope", "NoDisplay=true"))
            write(sys2, "applications/readme.txt", "not a desktop file")
            write(home, "applications/hidden-by-user.desktop", app("User Hidden", "Hidden=true"))
            write(home, "applications/mine.desktop", app("Mine"))
            env = {"HOME": tmp, "XDG_DATA_HOME": home, "XDG_DATA_DIRS": f"{sys1}:{sys2}",
                   "XDG_CURRENT_DESKTOP": "Altura:labwc:wlroots"}
            apps = de.load_applications(env, which=lambda n: "/bin/" + n, locales=[])
            ids = [a.id for a in apps]
            self.assertEqual(ids, ["alpha.desktop", "kde4-konsole.desktop", "mine.desktop", "zeta.desktop"])
            self.assertNotIn("hidden-by-user.desktop", ids)  # user's Hidden=true shadows both system copies

    def test_dirs(self):
        env = {"HOME": "/h", "XDG_DATA_DIRS": "/a:/b:/a"}
        self.assertEqual(de.xdg_application_dirs(env), ["/h/.local/share/applications", "/a/applications",
                                                        "/b/applications"])
        self.assertEqual(de.xdg_application_dirs({"HOME": "/h"})[1:], ["/usr/local/share/applications",
                                                                        "/usr/share/applications"])


class ExecTests(unittest.TestCase):
    def e(self, exec_, extra=""):
        return de.parse_desktop_text(app("Name Here", extra + "Icon=ico\n", exec_), "n.desktop", "/p/n.desktop",
                                     locales=[])

    def test_split_quoting(self):
        self.assertEqual(de.split_exec('prog "a b" c'), ["prog", "a b", "c"])
        self.assertEqual(de.split_exec('prog "say \\"hi\\"" "x\\\\y"'), ["prog", 'say "hi"', "x\\y"])
        self.assertEqual(de.split_exec('prog ""'), ["prog", ""])
        with self.assertRaises(ValueError):
            de.split_exec('prog "unterminated')

    def test_field_codes(self):
        self.assertEqual(de.expand_exec(self.e("viewer %f"), ["/tmp/a.png", "/tmp/b.png"]), ["viewer", "/tmp/a.png"])
        self.assertEqual(de.expand_exec(self.e("viewer %F"), ["/a", "/b"]), ["viewer", "/a", "/b"])
        self.assertEqual(de.expand_exec(self.e("viewer %U")), ["viewer"])
        self.assertEqual(de.expand_exec(self.e("app %i %c %k")), ["app", "--icon", "ico", "Name Here", "/p/n.desktop"])
        self.assertEqual(de.expand_exec(self.e("app --rate=100%% %d %N")), ["app", "--rate=100%"])
        self.assertEqual(de.expand_exec(self.e("htop", "Terminal=true\n")), ["foot", "-e", "htop"])

    def test_exec_name(self):
        self.assertEqual(self.e("/usr/bin/firefox-esr %u").exec_name, "firefox-esr")
        self.assertEqual(self.e("env GDK_BACKEND=x11 gimp %U").exec_name, "gimp")
        self.assertEqual(self.e('"unterminated').exec_name, "")


class AppIdTests(unittest.TestCase):
    def test_find_for_app_id(self):
        mk = lambda did, extra="", ex="prog": de.parse_desktop_text(app(did, extra, ex), did, locales=[])  # noqa: E731
        apps = [mk("org.gnome.Nautilus.desktop", ex="nautilus"), mk("firefox-esr.desktop", "StartupWMClass=firefox\n",
                                                                     "firefox-esr"),
                mk("org.codeberg.dnkl.foot.desktop", ex="foot"), mk("gimp.desktop", ex="gimp-2.10")]
        f = lambda a: (de.find_for_app_id(apps, a) or type("N", (), {"id": None})).id  # noqa: E731
        self.assertEqual(f("org.gnome.Nautilus"), "org.gnome.Nautilus.desktop")
        self.assertEqual(f("ORG.GNOME.NAUTILUS"), "org.gnome.Nautilus.desktop")
        self.assertEqual(f("firefox"), "firefox-esr.desktop")
        self.assertEqual(f("foot"), "org.codeberg.dnkl.foot.desktop")
        self.assertEqual(f("nautilus"), "org.gnome.Nautilus.desktop")
        self.assertEqual(f("gimp-2.10"), "gimp.desktop")
        self.assertIsNone(f("unknown-app"))
        self.assertIsNone(f(""))


if __name__ == "__main__":
    unittest.main()
