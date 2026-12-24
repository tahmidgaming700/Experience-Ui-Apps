"""Default apps: which desktop entry opens web pages, mail, folders, music, videos and pictures."""
import re

CATEGORIES = (
    ("browser", "Web browser", ("x-scheme-handler/http", "x-scheme-handler/https", "text/html")),
    ("mail", "Email", ("x-scheme-handler/mailto",)),
    ("files", "Files", ("inode/directory",)),
    ("music", "Music", ("audio/mpeg", "audio/flac", "audio/ogg", "audio/x-wav", "audio/mp4")),
    ("video", "Videos", ("video/mp4", "video/x-matroska", "video/webm", "video/quicktime")),
    ("images", "Pictures", ("image/jpeg", "image/png", "image/gif", "image/webp")),
)
_ID = re.compile(r"[A-Za-z0-9._-]{1,200}\.desktop")


def mimes_for(key):
    for k, _label, mimes in CATEGORIES:
        if k == key:
            return mimes
    raise KeyError(key)


def query_argv(mime):
    return ["xdg-mime", "query", "default", mime]


def set_argvs(key, desktop_id):
    if not _ID.fullmatch(desktop_id or ""):
        raise ValueError(f"bad desktop id {desktop_id!r}")
    return [["xdg-mime", "default", desktop_id, m] for m in mimes_for(key)]


def candidates(apps, key):
    """Visible apps whose MimeType covers the category's first MIME type."""
    want = mimes_for(key)[0]
    out = []
    for a in apps:
        types = getattr(a, "mime_types", None) or []
        if want in types:
            out.append(a)
    return sorted(out, key=lambda a: a.name.lower())
