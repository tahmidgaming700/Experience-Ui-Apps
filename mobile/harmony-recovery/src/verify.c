/* Harmony Recovery package signature verification.
 *
 * Self-contained RSA-2048 PKCS#1 v1.5 + SHA-256 verifier. No OpenSSL; builds
 * into the static aarch64 recovery and into a host test harness unchanged.
 * Verifies Harmony's own package/image signatures — not an attestation or
 * integrity spoof.
 */
#include "verify.h"
#include "sha256.h"

#include <stdio.h>
#include <string.h>

/* ── Embedded Harmony public key ────────────────────────────────────────────
 * 2048-bit modulus (big-endian), public exponent 65537. The matching private
 * key lives only in keys/harmony_signing_key.pem (a dev/test signing key).
 */
static const uint8_t HARMONY_RSA_N[256] = {
    0xbc, 0x7c, 0x87, 0xe2, 0x86, 0xdb, 0xe5, 0xf8, 0xf2, 0x14, 0x4e, 0x7c,
    0x40, 0xa2, 0x74, 0x1e, 0x43, 0x48, 0x56, 0x22, 0xa5, 0xa5, 0xed, 0xf2,
    0x06, 0x85, 0x1b, 0x77, 0xb4, 0x81, 0x27, 0xea, 0x09, 0x7c, 0xef, 0x37,
    0xe5, 0x49, 0xa9, 0xec, 0xbe, 0x0f, 0xa7, 0xce, 0xc1, 0x38, 0x1a, 0x33,
    0x07, 0xed, 0x8c, 0xfc, 0xc0, 0xd3, 0x28, 0x3c, 0x09, 0x20, 0x67, 0xe6,
    0xd1, 0x10, 0x89, 0x6c, 0xe5, 0x55, 0x55, 0x95, 0x15, 0x9a, 0x02, 0xcf,
    0x1e, 0x13, 0x8b, 0x88, 0x6b, 0x99, 0x82, 0xeb, 0xd9, 0x72, 0xaf, 0x4e,
    0xb0, 0x58, 0xd9, 0x0f, 0xfc, 0x2d, 0x13, 0xea, 0x02, 0xdc, 0x0e, 0xc7,
    0x21, 0xef, 0x9a, 0x5d, 0x03, 0x9d, 0x76, 0x8c, 0xc7, 0x08, 0x00, 0xb5,
    0xc6, 0xb8, 0x17, 0xa1, 0x23, 0x89, 0xe6, 0xd8, 0xd0, 0x42, 0x57, 0x4c,
    0x28, 0x46, 0xd7, 0x52, 0x41, 0xd6, 0xe6, 0x60, 0x44, 0x3c, 0x78, 0x13,
    0xd5, 0x44, 0xe1, 0x61, 0x98, 0xb3, 0xfd, 0xab, 0xe7, 0x6d, 0x5b, 0xed,
    0x36, 0x42, 0xaa, 0xee, 0xec, 0x9c, 0xf1, 0x8c, 0x29, 0x47, 0xd8, 0x46,
    0x38, 0x61, 0xd1, 0x14, 0xbc, 0x6f, 0x9e, 0x1e, 0xce, 0x8c, 0x31, 0xaa,
    0x85, 0xc9, 0x75, 0x1c, 0x88, 0x20, 0x11, 0x9a, 0xf9, 0x2c, 0xa0, 0xde,
    0x3f, 0xbd, 0x0a, 0x0f, 0x97, 0xb8, 0xa0, 0x78, 0xfe, 0xde, 0x62, 0xef,
    0x53, 0x1d, 0xbb, 0xe6, 0x15, 0x81, 0xed, 0x71, 0x44, 0x8c, 0x0a, 0x51,
    0x2c, 0xa7, 0x86, 0x15, 0xdf, 0xdc, 0x4f, 0xf7, 0x0f, 0xa2, 0xa2, 0x7b,
    0x7b, 0xd7, 0x9e, 0xad, 0x7c, 0x6f, 0xce, 0x37, 0x92, 0x8a, 0x1c, 0x86,
    0xf3, 0x6f, 0xa6, 0x20, 0x64, 0xe5, 0x63, 0xb7, 0xdb, 0xd8, 0x21, 0xf2,
    0x9a, 0x63, 0x46, 0x61, 0x5e, 0xcd, 0xe6, 0x89, 0x37, 0x25, 0xe1, 0xd4,
    0x8d, 0x9f, 0x55, 0x55,
};
#define HARMONY_RSA_E 65537u

/* ── Fixed-size big-number arithmetic (little-endian 32-bit limbs) ──────────*/
#define NW 64        /* modulus words: 2048 bits / 32 */
#define PW (2 * NW)  /* product words */

/* Load big-endian bytes into little-endian limbs. byte_len must be NW*4. */
static void bn_from_be(uint32_t w[NW], const uint8_t *be, size_t byte_len) {
    memset(w, 0, NW * sizeof(uint32_t));
    for (size_t i = 0; i < byte_len; i++) {
        size_t pos = byte_len - 1 - i; /* little-endian byte index */
        w[pos >> 2] |= (uint32_t)be[i] << (8 * (pos & 3));
    }
}

/* Store NW limbs into 256 big-endian bytes. */
static void bn_to_be(uint8_t be[256], const uint32_t w[NW]) {
    for (int j = 0; j < 256; j++) {
        int pos = 255 - j;
        be[j] = (uint8_t)(w[pos >> 2] >> (8 * (pos & 3)));
    }
}

/* Compare a[len] with b[len]: -1, 0, 1. */
static int bn_cmp(const uint32_t *a, const uint32_t *b, int len) {
    for (int i = len - 1; i >= 0; i--) {
        if (a[i] < b[i]) return -1;
        if (a[i] > b[i]) return 1;
    }
    return 0;
}

/* a[len] -= b[len], assuming a >= b. */
static void bn_sub(uint32_t *a, const uint32_t *b, int len) {
    uint64_t borrow = 0;
    for (int i = 0; i < len; i++) {
        uint64_t t = (uint64_t)a[i] - b[i] - borrow;
        a[i] = (uint32_t)t;
        borrow = (t >> 63) & 1;
    }
}

/* Schoolbook multiply: p[2*NW] = a[NW] * b[NW]. */
static void bn_mul(uint32_t p[PW], const uint32_t a[NW], const uint32_t b[NW]) {
    memset(p, 0, PW * sizeof(uint32_t));
    for (int i = 0; i < NW; i++) {
        uint64_t carry = 0;
        uint64_t ai = a[i];
        for (int j = 0; j < NW; j++) {
            uint64_t cur = (uint64_t)p[i + j] + ai * b[j] + carry;
            p[i + j] = (uint32_t)cur;
            carry = cur >> 32;
        }
        p[i + NW] += (uint32_t)carry;
    }
}

/* out[NW] = p[PW] mod N[NW], by binary long division (MSB-first). */
static void bn_mod(uint32_t out[NW], const uint32_t p[PW], const uint32_t N[NW]) {
    uint32_t rem[NW + 1];
    memset(rem, 0, sizeof rem);
    for (int bit = PW * 32 - 1; bit >= 0; bit--) {
        /* rem <<= 1 */
        uint32_t carry = 0;
        for (int w = 0; w <= NW; w++) {
            uint32_t nv = (rem[w] << 1) | carry;
            carry = rem[w] >> 31;
            rem[w] = nv;
        }
        /* bring in bit `bit` of p */
        rem[0] |= (p[bit >> 5] >> (bit & 31)) & 1u;
        /* if rem >= N, subtract N */
        if (rem[NW] != 0 || bn_cmp(rem, N, NW) >= 0) {
            bn_sub(rem, N, NW);
            rem[NW] = 0; /* rem < 2N, so the high word clears after one subtract */
        }
    }
    memcpy(out, rem, NW * sizeof(uint32_t));
}

static void bn_modmul(uint32_t r[NW], const uint32_t a[NW], const uint32_t b[NW],
                      const uint32_t N[NW]) {
    uint32_t p[PW];
    bn_mul(p, a, b);
    bn_mod(r, p, N);
}

/* result = base^65537 mod N. */
static void bn_modexp_f4(uint32_t result[NW], const uint32_t base[NW],
                         const uint32_t N[NW]) {
    uint32_t acc[NW];
    memset(acc, 0, sizeof acc);
    acc[0] = 1; /* acc = 1 */
    /* e = 0x10001, bits 16 and 0 set. Left-to-right from bit 16. */
    for (int bit = 16; bit >= 0; bit--) {
        bn_modmul(acc, acc, acc, N); /* square */
        if ((HARMONY_RSA_E >> bit) & 1u) bn_modmul(acc, acc, base, N);
    }
    memcpy(result, acc, NW * sizeof(uint32_t));
}

/* DER DigestInfo prefix for SHA-256. */
static const uint8_t SHA256_DER[] = {0x30, 0x31, 0x30, 0x0d, 0x06, 0x09, 0x60,
                                     0x86, 0x48, 0x01, 0x65, 0x03, 0x04, 0x02,
                                     0x01, 0x05, 0x00, 0x04, 0x20};

int harmony_rsa_verify(const uint8_t *sig, size_t sig_len,
                       const uint8_t sha256_digest[32]) {
    if (sig_len != HARMONY_RSA_SIG_LEN) return 0;

    uint32_t N[NW], S[NW], M[NW];
    bn_from_be(N, HARMONY_RSA_N, 256);
    bn_from_be(S, sig, 256);
    /* reject s >= n (malformed) */
    if (bn_cmp(S, N, NW) >= 0) return 0;
    bn_modexp_f4(M, S, N);

    uint8_t em[256];
    bn_to_be(em, M);

    /* Expected EM: 00 01 FF..FF 00 DER(19) hash(32). */
    size_t der_len = sizeof SHA256_DER;        /* 19 */
    size_t t_len = der_len + 32;               /* 51 */
    size_t ps_len = 256 - 3 - t_len;           /* 202 */
    if (em[0] != 0x00 || em[1] != 0x01) return 0;
    for (size_t i = 0; i < ps_len; i++)
        if (em[2 + i] != 0xff) return 0;
    if (em[2 + ps_len] != 0x00) return 0;
    if (memcmp(em + 3 + ps_len, SHA256_DER, der_len) != 0) return 0;
    if (memcmp(em + 3 + ps_len + der_len, sha256_digest, 32) != 0) return 0;
    return 1;
}

/* Read the 8-byte little-endian value at offset in a buffer. */
static uint64_t read_le64(const uint8_t *b) {
    uint64_t v = 0;
    for (int i = 0; i < 8; i++) v |= (uint64_t)b[i] << (8 * i);
    return v;
}

int harmony_verify_file(const char *path, uint64_t *payload_len) {
    FILE *f = fopen(path, "rb");
    if (!f) return HARMONY_VERIFY_IO;

    if (fseek(f, 0, SEEK_END) != 0) { fclose(f); return HARMONY_VERIFY_IO; }
    long file_len = ftell(f);
    if (file_len < 0) { fclose(f); return HARMONY_VERIFY_IO; }
    if ((uint64_t)file_len < HARMONY_SIG_TRAILER_LEN) {
        fclose(f);
        return HARMONY_VERIFY_NO_SIGNATURE;
    }

    /* Read the trailer. */
    uint8_t trailer[HARMONY_SIG_TRAILER_LEN];
    if (fseek(f, file_len - HARMONY_SIG_TRAILER_LEN, SEEK_SET) != 0 ||
        fread(trailer, 1, HARMONY_SIG_TRAILER_LEN, f) != HARMONY_SIG_TRAILER_LEN) {
        fclose(f);
        return HARMONY_VERIFY_IO;
    }
    const uint8_t *sig = trailer;
    const uint8_t *magic = trailer + HARMONY_RSA_SIG_LEN;
    const uint8_t *size_le = magic + HARMONY_SIG_MAGIC_LEN;
    if (memcmp(magic, HARMONY_SIG_MAGIC, HARMONY_SIG_MAGIC_LEN) != 0) {
        fclose(f);
        return HARMONY_VERIFY_NO_SIGNATURE;
    }
    uint64_t declared = read_le64(size_le);
    if (declared != (uint64_t)file_len - HARMONY_SIG_TRAILER_LEN) {
        fclose(f);
        return HARMONY_VERIFY_BAD_SIGNATURE;
    }

    /* Hash the payload (first `declared` bytes). */
    if (fseek(f, 0, SEEK_SET) != 0) { fclose(f); return HARMONY_VERIFY_IO; }
    sha256_ctx c;
    sha256_init(&c);
    uint8_t buf[65536];
    uint64_t left = declared;
    while (left > 0) {
        size_t want = left < sizeof buf ? (size_t)left : sizeof buf;
        size_t got = fread(buf, 1, want, f);
        if (got == 0) { fclose(f); return HARMONY_VERIFY_IO; }
        sha256_update(&c, buf, got);
        left -= got;
    }
    fclose(f);
    uint8_t digest[SHA256_DIGEST_LEN];
    sha256_final(&c, digest);

    if (!harmony_rsa_verify(sig, HARMONY_RSA_SIG_LEN, digest))
        return HARMONY_VERIFY_BAD_SIGNATURE;
    if (payload_len) *payload_len = declared;
    return HARMONY_VERIFY_OK;
}
