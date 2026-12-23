"""The Experience Desktop OS product version: desktop-os/VERSION, its one source.

remaster.sh, the workflow, the branding and the tests all read that file. A version is two to four
dotted numbers (1.0, 1.0.1); the ISO volume id writes the dots as underscores.
"""
import os
import re

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VERSION_FILE = os.path.join(REPO, "desktop-os", "VERSION")
PATTERN = re.compile(r"^[0-9]+(\.[0-9]+){1,3}$")


def check(v):
    v = (v or "").strip()
    if not PATTERN.match(v):
        raise SystemExit(f"desktop-os version {v!r} is not two to four dotted numbers")
    return v


def read(path=VERSION_FILE):
    with open(path, encoding="utf-8") as f:
        return check(f.read())


def iso_name(v):
    return f"ExperienceDesktopOS-{v}-x86_64"


def volume_id(v):
    return "EXPERIENCE_DESKTOP_" + v.replace(".", "_")


if __name__ == "__main__":
    print(read())
