#!/usr/bin/env python3
"""Write the add-phh-su.py style manifest for the EarthOS system typeface (EarthOS 1.2 deep
system layer) — the SAFEST font method that works on a GSI repack:

  /system/product/fonts/InterVariable.ttf            (OFL; the Inter variable font, wght axis)
  /system/product/fonts/InterVariable-LICENSE.txt    (the OFL license, laid next to the font)
  /system/product/etc/fonts_customization.xml        (registers NEW named families)

Android reads /product/etc/fonts_customization.xml (SystemFonts.OEM_XML) with fonts from
/product/fonts/ and adds the "new-named-family" entries — the same mechanism Pixel uses for its
own product fonts. The framework overlay then points config_bodyFontFamily /
config_headlineFontFamily (+Medium) at "earthos-sans" / "earthos-sans-medium". Why this is the
safe method (vs editing /system/etc/fonts.xml or byte-replacing Roboto, the classic bootloop
gambles): if the families are missing, Typeface.create() falls back to the default font — a
degrade, not a crash. The remaining risk is a MALFORMED customization XML: Android 13 catches
IOException/XmlPullParserException by returning an EMPTY FontConfig (no fonts at all) and does NOT
catch FontCustomizationParser's IllegalArgumentException — either would be fatal. So this script
(a) generates the XML deterministically, (b) re-parses and re-validates the exact bytes it wrote
against the parser's own rules, and (c) NEVER discards a base customization file: if the base GSI
already ships /system/product/etc/fonts_customization.xml (e.g. for its own product fonts), the
EarthOS families are TEXT-INSERTED before its closing tag, leaving the base bytes otherwise
untouched, and the path is listed in <out-dir>/excludes.txt so the workflow replaces the file
(exclude + add of the same path). If the base file does not parse or collides, the BUILD fails —
we never ship a guess.

  make-fonts-manifest.py --font InterVariable.ttf --license LICENSE.txt \
      --base /mnt/base --out-dir "$WORK/fonts"

writes <out-dir>/fonts-add.json (+ payload/) and <out-dir>/excludes.txt (one path per line, may
be empty). Pass every line of excludes.txt to make-erofs-system.py as --exclude.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import xml.etree.ElementTree as ET

LABEL = "u:object_r:system_file:s0"
FONTS_DIR = "system/product/fonts"
ETC_DIR = "system/product/etc"
XML_REL = f"{ETC_DIR}/fonts_customization.xml"
FONT_NAME = "InterVariable.ttf"
LICENSE_NAME = "InterVariable-LICENSE.txt"
FAMILIES = ("earthos-sans", "earthos-sans-medium")

# Our families: the Inter variable font, selected per weight through its wght axis. The medium
# family maps regular to wght 500 (exactly how AOSP's sans-serif-medium maps Roboto).
EARTHOS_FAMILIES = """\
    <family customizationType="new-named-family" name="earthos-sans">
        <font weight="400" style="normal">InterVariable.ttf
            <axis tag="wght" stylevalue="400"/>
        </font>
        <font weight="500" style="normal">InterVariable.ttf
            <axis tag="wght" stylevalue="500"/>
        </font>
        <font weight="700" style="normal">InterVariable.ttf
            <axis tag="wght" stylevalue="700"/>
        </font>
    </family>
    <family customizationType="new-named-family" name="earthos-sans-medium">
        <font weight="400" style="normal">InterVariable.ttf
            <axis tag="wght" stylevalue="500"/>
        </font>
        <font weight="700" style="normal">InterVariable.ttf
            <axis tag="wght" stylevalue="700"/>
        </font>
    </family>
"""

FRESH_XML = ('<?xml version="1.0" encoding="utf-8"?>\n'
             '<fonts-modification version="1">\n'
             + EARTHOS_FAMILIES +
             '</fonts-modification>\n')


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_customization(text, our_fonts):
    """Mirror FontCustomizationParser's fatal rules on the exact bytes we are about to ship:
    well-formed XML, <fonts-modification version>, every family is a new-named-family with a
    unique name, and every font file WE add really is in the payload. Returns the family names."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        sys.exit(f"fonts_customization.xml does not parse ({e}); refusing to ship it")
    if root.tag != "fonts-modification" or root.get("version") != "1":
        sys.exit("fonts_customization.xml: root must be <fonts-modification version=\"1\">")
    names = []
    for fam in root.findall("family"):
        if fam.get("customizationType") != "new-named-family":
            sys.exit("fonts_customization.xml: every family must be customizationType="
                     "\"new-named-family\" (anything else is fatal to the Android parser)")
        name = fam.get("name")
        if not name:
            sys.exit("fonts_customization.xml: a family has no name (fatal to the Android parser)")
        names.append(name)
        for font in fam.findall("font"):
            fname = (font.text or "").strip()
            if name in FAMILIES and fname not in our_fonts:
                sys.exit(f"family {name} references {fname!r}, which is not a shipped EarthOS font")
    if len(set(names)) != len(names):
        sys.exit("fonts_customization.xml: duplicate family name (fatal to the Android parser)")
    for wanted in FAMILIES:
        if wanted not in names:
            sys.exit(f"fonts_customization.xml: family {wanted} missing")
    return names


def validate_base(text):
    """The base's own customization must parse and follow the same fatal rules, or merging is a
    gamble we refuse. Returns its family names."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        sys.exit(f"the base fonts_customization.xml does not parse ({e}); refusing to merge")
    if root.tag != "fonts-modification":
        sys.exit("the base fonts_customization.xml is not a <fonts-modification> document")
    return [fam.get("name") for fam in root.findall("family")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--font", required=True, help="the OFL variable TTF (becomes InterVariable.ttf)")
    ap.add_argument("--license", required=True, help="its license text, laid next to the font")
    ap.add_argument("--base", required=True, help="the mounted base GSI root")
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    if not os.path.isdir(os.path.join(a.base, "system")):
        sys.exit(f"--base {a.base}: not a mounted system image (no system/)")
    with open(a.font, "rb") as f:
        magic = f.read(4)
    if magic not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
        sys.exit(f"--font {a.font}: not an sfnt font (magic {magic!r})")
    if os.path.getsize(a.license) <= 0:
        sys.exit(f"--license {a.license}: empty")
    os.makedirs(a.out_dir, exist_ok=True)

    # The customization XML: fresh, or the base's own with the EarthOS families text-inserted.
    base_xml = os.path.join(a.base, XML_REL)
    excludes = []
    if os.path.lexists(base_xml):
        base_text = open(base_xml, encoding="utf-8").read()
        base_names = validate_base(base_text)
        for n in FAMILIES:
            if n in base_names:
                sys.exit(f"the base customization already defines family {n}")
        closing = "</fonts-modification>"
        if closing not in base_text:
            sys.exit("the base fonts_customization.xml has no closing </fonts-modification> tag; "
                     "refusing to merge blind")
        xml_text = base_text.replace(closing, EARTHOS_FAMILIES + closing, 1)
        excludes.append("/" + XML_REL)   # intentional replace: exclude the base file, add ours
    else:
        xml_text = FRESH_XML
    validate_customization(xml_text, {FONT_NAME})

    dirs, files = [], []
    for rel in (FONTS_DIR, ETC_DIR):
        if not os.path.isdir(os.path.join(a.base, rel)):
            dirs.append({"path": "/" + rel, "mode": "0755", "uid": 0, "gid": 0, "selinux": LABEL})

    def add_file(src_bytes_or_path, rel, is_path):
        if os.path.lexists(os.path.join(a.base, rel)) and "/" + rel not in excludes:
            sys.exit(f"the base already has /{rel}")
        dst = os.path.join(a.out_dir, "payload", rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if is_path:
            shutil.copyfile(src_bytes_or_path, dst)
        else:
            with open(dst, "w", encoding="utf-8") as f:
                f.write(src_bytes_or_path)
        files.append({"path": "/" + rel, "payload": "payload/" + rel, "sha256": sha256_file(dst),
                      "size": os.path.getsize(dst), "mode": "0644", "uid": 0, "gid": 0,
                      "selinux": LABEL})

    add_file(a.font, f"{FONTS_DIR}/{FONT_NAME}", True)
    add_file(a.license, f"{FONTS_DIR}/{LICENSE_NAME}", True)
    add_file(xml_text, XML_REL, False)

    manifest = {
        "comment": ("EarthOS 1.2 system typeface: OFL Inter variable font + license in "
                    "/system/product/fonts and the new-named-family registration in "
                    "/system/product/etc/fonts_customization.xml (merged with the base's when it "
                    "has one — then that path is replaced via --exclude, see excludes.txt)."),
        "files": files,
        "refuse_if_present": [f["path"] for f in files if f["path"] not in excludes]
                             + [d["path"] for d in dirs],
    }
    if dirs:
        manifest["dirs"] = dirs
    with open(os.path.join(a.out_dir, "fonts-add.json"), "w") as f:
        json.dump(manifest, f, indent=2)
    with open(os.path.join(a.out_dir, "excludes.txt"), "w") as f:
        f.write("".join(p + "\n" for p in excludes))
    print(f"fonts-add.json: {len(files)} file(s), {len(dirs)} new dir(s), "
          f"{'replacing' if excludes else 'adding'} {'/' + XML_REL}")


if __name__ == "__main__":
    main()
