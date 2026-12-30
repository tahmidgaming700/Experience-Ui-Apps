# Personal build for the owner's Huawei Y9 2019 (JKM-LX2): pure Pixel Experience 12.1 with phh su (root)

A **personal build for one phone**, the repository owner's Huawei Y9 2019 (JKM-LX2). It is the
rooted variant of the [pure Pixel Experience 12.1 + new recovery build](jkm-lx2-personal-pe-pure.md):
the identical PE 12.1 image with **phh-su (root) integrated**, published as a separate release
family (tag `jkm-lx2-personal-pe12.1-su*`).

Pixel Experience 12.1 (SDK 32) is exactly the base `scripts/gsi/add-phh-su.py` was written for, so
phh-su drops in as pinned in `scripts/gsi/phh-su/manifest.json` (the files phh's own su builds
carry: `/system/bin/phh-su`, `/system/xbin/su`, `/system/etc/init/su.rc`, the `me.phh.superuser`
app). The pure image is verified first; su is then added on top and the image keeps its exact
partition size.

## Honesty

Compile/structure-validation only. `boot_tested` is false — nobody has booted it on a device.
phh-su is ordinary root; it adds no Play Integrity, SafetyNet, fingerprint or attestation spoofing.
Erases the phone (new recovery), same as the plain pe-pure build.
