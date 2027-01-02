#!/usr/bin/env python3
"""Write the EarthOS manufacturer-identity properties the EarthOS build sets in /system/build.prop.

The EarthOS workflow feeds each line of the output file to make-erofs-system.py as a
--system-prop-add KEY=VALUE (build AND compare, so every value is verified byte-level in the
image, never hidden). A file is used instead of the workflow's whitespace-split ADD env because
ro.build.display.id carries spaces.

What is set (the Harmony manufacturer identity over the PE13 GSI's stock Pixel identity):
  ro.product.system.manufacturer=Harmony        ro.product.system.brand=Harmony
  ro.product.system.model=EarthOS One           ro.product.system.name=earthos
  ro.product.system.device=genesis              (the Harmony hardware family codename)
  ro.build.display.id=EarthOS <ver> (EOS13.<build-id>)   (the build string Settings shows)
  ro.build.flavor=earthos-user
  ro.experience.os=EarthOS  ro.experience.version=<ver>  (the load-bearing ro.experience.* namespace)

What is NEVER set here (guarded below; the boot-critical and honesty-critical fields):
  ro.build.version.security_patch / sdk / release (the patch stays the base's lowest, unchanged),
  every *fingerprint* property (boot/GSI identity), ro.system.build.date.utc (the updater's
  identity stamp — the workflow raises it separately via --system-date-utc-plus).

  make-branding-props.py --build-id 202701021234 [--version 1.1] --out branding.props
"""
import argparse
import re
import sys

VERSION_DEFAULT = "1.1"

FORBIDDEN = (
    "ro.build.version.security_patch", "ro.build.version.sdk", "ro.build.version.release",
    "ro.system.build.date.utc",
)


def props_for(build_id, version):
    if not re.fullmatch(r"[0-9]{12}", build_id):
        sys.exit(f"--build-id must be the 12-digit EOS13 stamp, got {build_id!r}")
    if not re.fullmatch(r"[0-9]+(\.[0-9]+)*", version):
        sys.exit(f"--version must be a dotted number, got {version!r}")
    props = [
        ("ro.product.system.manufacturer", "Harmony"),
        ("ro.product.system.brand", "Harmony"),
        ("ro.product.system.model", "EarthOS One"),
        ("ro.product.system.name", "earthos"),
        ("ro.product.system.device", "genesis"),
        ("ro.build.display.id", f"EarthOS {version} (EOS13.{build_id})"),
        ("ro.build.flavor", "earthos-user"),
        ("ro.experience.os", "EarthOS"),
        ("ro.experience.version", version),
    ]
    for k, v in props:
        if k in FORBIDDEN or "fingerprint" in k:
            sys.exit(f"refusing to set {k}: boot/honesty-critical property")
        if "\n" in v or "=" in v:
            sys.exit(f"bad value for {k}: {v!r}")
    return props


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build-id", required=True, help="the 12-digit build stamp (EOS13.<this>)")
    ap.add_argument("--version", default=VERSION_DEFAULT, help=f"EarthOS version (default {VERSION_DEFAULT})")
    ap.add_argument("--out", required=True, help="props file, one KEY=VALUE per line")
    a = ap.parse_args()
    props = props_for(a.build_id, a.version)
    with open(a.out, "w") as f:
        f.write("# EarthOS branding properties (make-branding-props.py); one --system-prop-add each.\n")
        for k, v in props:
            f.write(f"{k}={v}\n")
    print(f"{a.out}: {len(props)} properties, display id 'EarthOS {a.version} (EOS13.{a.build_id})'")


if __name__ == "__main__":
    main()
