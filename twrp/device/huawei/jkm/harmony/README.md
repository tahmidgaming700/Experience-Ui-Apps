# Harmony signed-package lockdown for the TWRP build

Harmony Recovery is a TWRP-based recovery (OrangeFox-style fork: full TWRP underneath). On
top of stock TWRP it adds an **OEM-style signed-package lockdown** so the recovery installs
and flashes **only images signed by the Harmony RSA-2048 key** — exactly the lockdown the
from-scratch C recovery (`mobile/harmony-recovery/`) already ships.

## What is here

| File | What it is |
|------|------------|
| `verify.c`, `verify.h` | Self-contained RSA-2048 PKCS#1 v1.5 + SHA-256 verifier. **Byte-for-byte the same source** as `mobile/harmony-recovery/src/verify.c`, so the embedded `HARMONY_RSA_N` modulus and `HARMSIG1` trailer format are identical. No OpenSSL; builds static. |
| `sha256.c`, `sha256.h` | Self-contained SHA-256, same source as the C recovery. |
| `harmony_pubkey.pem` | The Harmony **public** key (same modulus as `verify.c`). Safe to publish. |

Sign packages/images with the dev key using `mobile/harmony-recovery/tools/sign-package.sh`
(the committed private key is a **dev/test key only** — see
`mobile/harmony-recovery/keys/README.md`). A signed ZIP stays a valid ZIP: the
`sig(256) || "HARMSIG1" || payload_len(8, LE)` trailer sits after the archive end.

## How it wires into TWRP

`../patches/0003-harmony-signed-lockdown.patch` adds a single gate to TWRP's zip installer
(`bootable/recovery/twinstall.cpp`, `TWinstall_zip`): before the `update-binary` runs, it calls
`harmony_verify_file(path)` and refuses the install (`INSTALL_CORRUPT`) when the file is not
Harmony-signed. The same gate idea covers the signed partition-flash path. OpenRecoveryScript
(`install` commands from `/cache/recovery/openrecoveryscript`) goes through the same
`TWinstall_zip`, so scripted installs are gated too.

## Honesty — this is compile/structure-only (`boot_tested=false`)

- The **verifier itself is real and host-tested**: `tests/y9kernel/test_harmony_recovery.py::`
  `TestSignatureVerifier::test_sign_then_verify_accepts_valid_rejects_tampered` compiles these
  exact sources and proves a validly-signed package verifies while a tampered/unsigned one is
  rejected.
- The **TWRP integration is NOT boot-tested and NOT proven to compile inside the full TWRP
  tree.** `0003` is a best-effort hook: `scripts/twrp/build-jkm.sh prepare` tries to apply it
  and vendors these sources into `bootable/recovery`, but if the context does not match the
  pinned `twrp-11` tree it logs a warning and continues **without** the lockdown compiled in,
  rather than faking success. No claim is made that the on-device install path enforces the
  signature until it has been built and booted. `boot_tested` stays `false`.
