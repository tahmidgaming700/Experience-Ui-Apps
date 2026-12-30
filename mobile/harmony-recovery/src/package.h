#ifndef HARMONY_PACKAGE_H
#define HARMONY_PACKAGE_H

#include "sha256.h"

/* Recovery-side install errors (negative; installer exit codes are >= 0). */
#define PACKAGE_ERR_UNSIGNED (-21)      /* no Harmony signature present */
#define PACKAGE_ERR_BAD_SIGNATURE (-20) /* signature present but invalid */

/* Progress callback: fraction in [0,1] and an optional status line. */
typedef void (*package_progress_cb)(float fraction, const char *status,
                                     void *user);

typedef struct {
    package_progress_cb on_progress;
    void *user;
} package_ctx;

/* Verify the package's SHA-256 matches expected_hex (64 chars). If
 * expected_hex is NULL the check is skipped. Returns 0 on match. */
int package_verify(const char *zip_path, const char *expected_hex);

/* Extract META-INF/com/google/android/update-binary from the ZIP and run it
 * with the recovery API: argv = {binary, api_version, pipe_fd, zip_path}. The
 * update-binary writes "progress"/"ui_print"/"set_progress" commands back over
 * the pipe, which we forward to ctx->on_progress. Returns the installer exit
 * code, or a negative value on a recovery-side error.
 *
 * OEM-style lockdown: the package's Harmony signature is verified FIRST. An
 * unsigned package returns PACKAGE_ERR_UNSIGNED and an invalidly-signed one
 * returns PACKAGE_ERR_BAD_SIGNATURE — the installer is never run for either,
 * so only Harmony-signed OS packages install. */
int package_install(const char *zip_path, package_ctx *ctx);

#endif
