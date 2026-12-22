#!/usr/bin/env python3
"""Drop font families whose files are removed from /system/product/etc/fonts_customization.xml.

  fonts_prune.py --in fonts_customization.xml --out NEW.xml --removed NAMES.txt [--report R.json]

NAMES.txt lists the font files remaster.sh removes from /system/product/fonts (one file name per line;
Android 13 resolves every <font> of this file against /product/fonts/). Every <font> naming a removed
file is dropped; a <family> left without fonts is dropped with the comment line(s) right above it, and so
is every <alias> whose target family was dropped. Everything else (formatting, the licence header, the
other families, even ones that name files the base does not have) is kept byte for byte. The result is
parsed again and must not name any removed file.
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET

FAMILY = re.compile(r"(?P<lead>(?:[ \t]*<!--[^\n]*?-->[ \t]*\n)*)(?P<indent>[ \t]*)<family\b(?P<attrs>[^>]*)>"
                    r"(?P<body>.*?)</family>[ \t]*\n", re.S)
FONT = re.compile(r"[ \t]*<font\b[^>]*?(?:/>|>(?P<text>.*?)</font>)[ \t]*\n?", re.S)
ALIAS = re.compile(r"[ \t]*<alias\b(?P<attrs>[^>]*?)/>[ \t]*\n")


def attr(attrs, name):
    m = re.search(rf'\b{name}\s*=\s*"([^"]*)"', attrs)
    return m.group(1) if m else None


def font_file(text):
    """The file name is the first text of <font>, before any <axis> child."""
    return (text or "").split("<", 1)[0].strip()


def prune(xml, removed):
    removed_fonts, removed_families, removed_aliases = [], [], []

    def fam(m):
        body = m.group("body")

        def fnt(fm):
            f = font_file(fm.group("text"))
            if f and f in removed:
                removed_fonts.append(f)
                return ""
            return fm.group(0)
        new_body = FONT.sub(fnt, body)
        if not FONT.search(new_body):
            removed_families.append(attr(m.group("attrs"), "name") or "(unnamed)")
            return ""
        return m.group("lead") + m.group("indent") + "<family" + m.group("attrs") + ">" + new_body + "</family>\n"

    out = FAMILY.sub(fam, xml)
    gone = set(removed_families)

    def ali(m):
        if attr(m.group("attrs"), "to") in gone:
            removed_aliases.append(attr(m.group("attrs"), "name"))
            return ""
        return m.group(0)
    out = ALIAS.sub(ali, out)
    return out, {"removed_font_refs": sorted(set(removed_fonts)), "removed_families": removed_families,
                 "removed_aliases": removed_aliases}


def check(xml, removed):
    root = ET.fromstring(xml.encode("utf-8"))
    names = set()   # named families left
    for fam in root.iter("family"):
        fonts = list(fam.iter("font"))
        if not fonts:
            raise SystemExit(f"fonts_prune: family {fam.get('name')} has no fonts")
        for f in fonts:
            name = (f.text or "").strip()
            if name in removed:
                raise SystemExit(f"fonts_prune: family {fam.get('name')} still names {name}")
        if fam.get("name"):
            names.add(fam.get("name"))
    return names


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--removed", required=True)
    ap.add_argument("--report")
    a = ap.parse_args()
    removed = {ln.strip() for ln in open(a.removed) if ln.strip()}
    xml = open(a.src, encoding="utf-8").read()
    check_in = ET.fromstring(xml.encode("utf-8"))   # the input must be well-formed
    out, rep = prune(xml, removed)
    check(out, removed)
    rep["families_before"] = len(list(check_in.iter("family")))
    rep["families_after"] = len(list(ET.fromstring(out.encode("utf-8")).iter("family")))
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        f.write(out)
    if a.report:
        json.dump(rep, open(a.report, "w"), indent=2)
    print(f"fonts_prune: {rep['families_before']} -> {rep['families_after']} families, "
          f"{len(rep['removed_aliases'])} aliases removed, {len(rep['removed_font_refs'])} font files dropped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
