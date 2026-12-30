#include "package.h"
#include "verify.h"

#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#define UPDATE_BINARY "META-INF/com/google/android/update-binary"
#define EXTRACT_PATH "/tmp/update-binary"
#define RECOVERY_API_VERSION "3"

int package_verify(const char *zip_path, const char *expected_hex) {
    if (!expected_hex || !expected_hex[0]) return 0;
    uint8_t digest[SHA256_DIGEST_LEN];
    if (sha256_file(zip_path, digest) != 0) return -1;
    char hex[65];
    sha256_hex(digest, hex);
    return strcasecmp(hex, expected_hex) == 0 ? 0 : -2;
}

/* Extract one entry from the ZIP using the on-device unzip (toybox/busybox). */
static int extract_entry(const char *zip_path, const char *entry,
                         const char *dest) {
    char cmd[1024];
    snprintf(cmd, sizeof cmd, "unzip -o -p '%s' '%s' > '%s'", zip_path, entry,
             dest);
    if (system(cmd) != 0) return -1;
    struct stat st;
    if (stat(dest, &st) != 0 || st.st_size == 0) return -1;
    chmod(dest, 0755);
    return 0;
}

static void handle_command(const char *line, package_ctx *ctx,
                           float *fraction) {
    if (!ctx || !ctx->on_progress) return;
    if (strncmp(line, "ui_print", 8) == 0) {
        const char *msg = line + 8;
        while (*msg == ' ') msg++;
        ctx->on_progress(*fraction, msg, ctx->user);
    } else if (strncmp(line, "progress", 8) == 0) {
        float frac = 0;
        int steps = 0;
        if (sscanf(line + 8, "%f %d", &frac, &steps) >= 1) {
            *fraction = frac;
            ctx->on_progress(frac, NULL, ctx->user);
        }
    } else if (strncmp(line, "set_progress", 12) == 0) {
        float frac = 0;
        if (sscanf(line + 12, "%f", &frac) == 1) {
            *fraction = frac;
            ctx->on_progress(frac, NULL, ctx->user);
        }
    }
}

int package_install(const char *zip_path, package_ctx *ctx) {
    /* OEM-style lockdown: refuse to run the installer unless the package is
     * signed by the Harmony key. Only our own OS packages install. */
    int vr = harmony_verify_file(zip_path, NULL);
    if (vr == HARMONY_VERIFY_NO_SIGNATURE) return PACKAGE_ERR_UNSIGNED;
    if (vr != HARMONY_VERIFY_OK) return PACKAGE_ERR_BAD_SIGNATURE;

    if (extract_entry(zip_path, UPDATE_BINARY, EXTRACT_PATH) != 0) return -10;

    int pipefd[2];
    if (pipe(pipefd) != 0) return -11;

    pid_t pid = fork();
    if (pid < 0) {
        close(pipefd[0]);
        close(pipefd[1]);
        return -12;
    }
    if (pid == 0) {
        close(pipefd[0]);
        char fdbuf[16];
        snprintf(fdbuf, sizeof fdbuf, "%d", pipefd[1]);
        char *argv[] = {(char *)EXTRACT_PATH, (char *)RECOVERY_API_VERSION,
                        fdbuf, (char *)zip_path, NULL};
        execv(EXTRACT_PATH, argv);
        _exit(127);
    }

    close(pipefd[1]);
    FILE *fp = fdopen(pipefd[0], "r");
    float fraction = 0.f;
    if (fp) {
        char line[1024];
        while (fgets(line, sizeof line, fp)) {
            size_t n = strlen(line);
            while (n && (line[n - 1] == '\n' || line[n - 1] == '\r'))
                line[--n] = '\0';
            handle_command(line, ctx, &fraction);
        }
        fclose(fp);
    } else {
        close(pipefd[0]);
    }

    int status = 0;
    waitpid(pid, &status, 0);
    unlink(EXTRACT_PATH);
    if (WIFEXITED(status)) return WEXITSTATUS(status);
    return -13;
}
