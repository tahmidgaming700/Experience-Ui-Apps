#ifndef HARMONY_VERIFY_H
#define HARMONY_VERIFY_H

#include <stddef.h>
#include <stdint.h>

/* Harmony Recovery package signing — OEM-style lockdown.
 *
 * Harmony signs every official OS package (EarthOS Mobile, Altura OS Mobile)
 * and every flashable partition image with a 2048-bit RSA key. The matching
 * PUBLIC key is baked into the recovery below; the recovery installs or flashes
 * ONLY images whose signature verifies against it. This verifies our own
 * packages — it is not Play Integrity / SafetyNet / attestation spoofing.
 *
 * Signature scheme (see tools/sign-package.sh):
 *   signed_file = payload || sig(256) || "HARMSIG1"(8) || payload_len(8, LE)
 *   sig = RSA-2048 PKCS#1 v1.5 over SHA-256(payload).
 * The trailer is appended AFTER a ZIP's end-of-central-directory, so a signed
 * package is still a valid ZIP that unzip reads normally.
 */

#define HARMONY_SIG_MAGIC "HARMSIG1"
#define HARMONY_SIG_MAGIC_LEN 8
#define HARMONY_RSA_SIG_LEN 256
#define HARMONY_SIG_TRAILER_LEN (HARMONY_RSA_SIG_LEN + HARMONY_SIG_MAGIC_LEN + 8)

enum {
    HARMONY_VERIFY_OK = 0,
    HARMONY_VERIFY_IO = -1,          /* cannot read the file */
    HARMONY_VERIFY_NO_SIGNATURE = -2,/* no Harmony trailer present */
    HARMONY_VERIFY_BAD_SIGNATURE = -3/* trailer present but signature invalid */
};

/* Verify a signed RSA PKCS#1 v1.5 signature (raw, big-endian, 256 bytes) over
 * the given SHA-256 digest, using the embedded Harmony public key. Returns 1
 * if valid, 0 otherwise. Self-contained: no OpenSSL, builds static. */
int harmony_rsa_verify(const uint8_t *sig, size_t sig_len,
                       const uint8_t sha256_digest[32]);

/* Verify a signed package/image file end to end: parse the appended trailer,
 * hash the payload, and check the signature against the embedded key. Returns
 * one of the HARMONY_VERIFY_* codes. On OK, *payload_len (if non-NULL) receives
 * the length of the signed payload (the file minus the trailer). */
int harmony_verify_file(const char *path, uint64_t *payload_len);

#endif
