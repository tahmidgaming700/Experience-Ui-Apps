# Harmony Recovery signing keys

Harmony Recovery installs and flashes **only** images signed by the Harmony
key (OEM-style lockdown). This directory holds that key pair.

| File | What it is |
|------|------------|
| `harmony_pubkey.pem` | Public key. The same modulus is embedded in `src/verify.c`. Safe to publish. |
| `harmony_signing_key.pem` | **DEV / TEST signing key only.** |

> ⚠️ **`harmony_signing_key.pem` is a throwaway development key**, generated for
> this hobby project so the sign → verify chain works end to end in CI and on a
> bench. It is **not** a production signing key and carries no security value.
> A real deployment would generate a fresh key pair, keep the private key
> offline (HSM / air-gapped), and re-embed the new public modulus in
> `src/verify.c`. Do not reuse this key for anything you care about.

## Signing a package or image

```sh
tools/sign-package.sh my-earthos-mobile.zip            # -> my-earthos-mobile-signed.zip
HARMONY_KEY=/path/to/key tools/sign-package.sh boot.img boot.img.signed
```

The signer appends `RSA-2048 sig (256) || "HARMSIG1" || payload_len (8, LE)`
after the payload. `src/verify.c` checks that signature against the embedded
public key before any install or flash. See `src/verify.h` for the format.
