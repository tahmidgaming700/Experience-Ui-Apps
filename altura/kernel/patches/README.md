# Altura OS kernel patches

Empty on purpose: the Altura OS kernel is the unmodified kernel.org release
pinned in `../kernel.lock`. Everything Altura OS needs is a configuration
choice (`../config/*.fragment`).

If a patch is ever needed, put it here as `NNNN-short-name.patch` (applied in
name order with `patch -p1` by `scripts/altura/kernel/build.sh`), with a header
saying where it comes from (upstream commit or mailing-list link) and why. The
build lists every applied patch and its sha256 in `kernel-build.json` and
`kernel-source.txt`, because the patches are part of the GPL corresponding
source.
