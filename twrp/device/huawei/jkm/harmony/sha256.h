#ifndef HARMONY_SHA256_H
#define HARMONY_SHA256_H

#include <stddef.h>
#include <stdint.h>

#define SHA256_DIGEST_LEN 32

typedef struct {
    uint32_t state[8];
    uint64_t bitlen;
    uint8_t buffer[64];
    size_t buflen;
} sha256_ctx;

void sha256_init(sha256_ctx *c);
void sha256_update(sha256_ctx *c, const void *data, size_t len);
void sha256_final(sha256_ctx *c, uint8_t out[SHA256_DIGEST_LEN]);

/* Hash a whole file. Returns 0 on success, -1 on error. */
int sha256_file(const char *path, uint8_t out[SHA256_DIGEST_LEN]);

/* Format a digest as a 64-char lowercase hex string (plus NUL). */
void sha256_hex(const uint8_t digest[SHA256_DIGEST_LEN], char out[65]);

#endif
