# Altura OS kernel patches

There are no patches: the Altura OS kernel is the unmodified kernel.org release
pinned in `../kernel.lock`. Everything Altura OS needs is a configuration
choice (`../config/*.fragment`).

## Checked for 1.1: firmware boot logo (BGRT)

A user's laptop showed no maker logo in the boot splash. We checked whether the
kernel rejects BGRT tables that the firmware's own OS accepts. In the pinned
6.18.70 `drivers/firmware/efi/efi-bgrt.c`:

- version 0 is already accepted (`bgrt->version > 1` is the only version
  check; upstream since 2020, "efi/bgrt: Accept BGRT tables with a version of 0
  on ... laptops", https://lore.kernel.org/linux-efi/?q=%22efi%2Fbgrt%3A+Accept+BGRT+tables+with+a+version+of+0%22);
- the status field is no longer checked at all (upstream since 2019, "efi/bgrt:
  Drop BGRT status field reserved bits check",
  https://lore.kernel.org/linux-efi/?q=%22efi%2Fbgrt%3A+Drop+BGRT+status+field+reserved+bits+check%22);
- the image must lie in EFI boot-services data memory. That check stays: the
  kernel reserves exactly that memory so the picture survives, and reading other
  memory types is not safe.

So no relaxation patch was needed, and none was added. The remaining reasons
for a missing logo are outside the kernel (legacy BIOS/CSM boot, firmware that
publishes no BGRT, a picture our decoder rejects); see
`docs/altura/boot-splash.md`. `tests/altura/test_kernel_patches.py` checks the
three points above against the pinned source, so a kernel update that changes
them is noticed.

## Adding a patch

Put it here as `NNNN-short-name.patch` (applied in name order with
`patch -p1 --forward --batch` by `scripts/altura/kernel/build.sh`, before the
configuration step; a patch that does not apply stops the build). The header
(before the first `--- a/` line) must have `Subject:`, `Why:` and `Evidence:`
lines: what it changes, why, and where it comes from (upstream commit or
mailing-list link). The build lists every applied patch and its sha256 in
`kernel-build.json` and `kernel-source.txt`, because the patches are part of
the GPL corresponding source. `tests/altura/test_kernel_patches.py` checks the
header, lists this file against the series, and (with the pinned source
available) that every patch applies cleanly in order without fuzz or offset.
