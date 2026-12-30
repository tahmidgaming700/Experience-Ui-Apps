#ifndef HARMONY_PACKAGE_H
#define HARMONY_PACKAGE_H

#include "sha256.h"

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
 * code, or a negative value on a recovery-side error. */
int package_install(const char *zip_path, package_ctx *ctx);

#endif
