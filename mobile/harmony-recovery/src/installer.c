#include "installer.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#define RECOVERY_API_VERSION 3
#define PIPE_BUF_SIZE 256
#define EXTRACT_DIR "/tmp/harmony_install"

static int run_shell(const char *cmd) {
    pid_t pid = fork();
    if (pid < 0) return -1;
    if (pid == 0) {
        execl("/sbin/sh", "sh", "-c", cmd, NULL);
        execl("/system/bin/sh", "sh", "-c", cmd, NULL);
        _exit(127);
    }
    int status;
    waitpid(pid, &status, 0);
    return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
}

static int extract_zip(const char *zip_path) {
    char cmd[512];

    snprintf(cmd, sizeof(cmd), "rm -rf '%s'", EXTRACT_DIR);
    run_shell(cmd);
    mkdir(EXTRACT_DIR, 0755);

    snprintf(cmd, sizeof(cmd), "unzip -o -q '%s' -d '%s'", zip_path, EXTRACT_DIR);
    return run_shell(cmd);
}

static int find_update_binary(char *out, size_t out_len) {
    const char *paths[] = {
        EXTRACT_DIR "/META-INF/com/google/android/update-binary",
        EXTRACT_DIR "/META-INF/com/google/android/update-binary-installer",
        NULL
    };

    for (int i = 0; paths[i]; i++) {
        struct stat st;
        if (stat(paths[i], &st) == 0) {
            snprintf(out, out_len, "%s", paths[i]);
            return 0;
        }
    }
    return -1;
}

static int has_updater_script(void) {
    const char *path = EXTRACT_DIR "/META-INF/com/google/android/updater-script";
    struct stat st;
    return stat(path, &st) == 0;
}

int install_zip(const char *zip_path, install_progress_cb cb) {
    if (!zip_path) return -1;

    struct stat st;
    if (stat(zip_path, &st) != 0) {
        if (cb) cb(0, "ZIP file not found");
        return -1;
    }

    if (cb) cb(5, "Extracting ZIP...");

    if (extract_zip(zip_path) != 0) {
        if (cb) cb(0, "Failed to extract ZIP");
        return -1;
    }

    if (cb) cb(15, "Looking for update-binary...");

    char binary_path[512];
    if (find_update_binary(binary_path, sizeof(binary_path)) != 0) {
        if (cb) cb(0, "No update-binary found in ZIP");
        return -1;
    }

    chmod(binary_path, 0755);

    int pipefd[2];
    if (pipe(pipefd) != 0) {
        if (cb) cb(0, "Failed to create pipe");
        return -1;
    }

    if (cb) cb(20, "Running update-binary...");

    pid_t pid = fork();
    if (pid < 0) {
        close(pipefd[0]);
        close(pipefd[1]);
        if (cb) cb(0, "Fork failed");
        return -1;
    }

    if (pid == 0) {
        close(pipefd[0]);

        char api_str[16], pipe_str[16];
        snprintf(api_str, sizeof(api_str), "%d", RECOVERY_API_VERSION);
        snprintf(pipe_str, sizeof(pipe_str), "%d", pipefd[1]);

        setenv("ZIPFILE", zip_path, 1);
        setenv("TMP", "/tmp", 1);
        setenv("TMPDIR", "/tmp", 1);

        execl(binary_path, "update-binary", api_str, pipe_str, zip_path, NULL);
        _exit(127);
    }

    close(pipefd[1]);

    FILE *pipe_fp = fdopen(pipefd[0], "r");
    if (pipe_fp) {
        char line[PIPE_BUF_SIZE];
        while (fgets(line, sizeof(line), pipe_fp)) {
            line[strcspn(line, "\n")] = '\0';

            if (strncmp(line, "progress ", 9) == 0) {
                float frac = 0;
                sscanf(line + 9, "%f", &frac);
                int pct = 20 + (int)(frac * 75.0f);
                if (pct > 95) pct = 95;
                if (cb) cb(pct, NULL);
            } else if (strncmp(line, "set_progress ", 13) == 0) {
                float frac = 0;
                sscanf(line + 13, "%f", &frac);
                int pct = 20 + (int)(frac * 75.0f);
                if (pct > 95) pct = 95;
                if (cb) cb(pct, NULL);
            } else if (strncmp(line, "ui_print ", 9) == 0) {
                if (cb) cb(-1, line + 9);
            } else if (strcmp(line, "ui_print") == 0) {
                /* blank line */
            }
        }
        fclose(pipe_fp);
    } else {
        close(pipefd[0]);
    }

    int status;
    waitpid(pid, &status, 0);

    char cmd[256];
    snprintf(cmd, sizeof(cmd), "rm -rf '%s'", EXTRACT_DIR);
    run_shell(cmd);

    int exit_code = WIFEXITED(status) ? WEXITSTATUS(status) : -1;
    if (exit_code == 0) {
        if (cb) cb(100, "Installation successful!");
    } else {
        char msg[64];
        snprintf(msg, sizeof(msg), "Installation failed (exit %d)", exit_code);
        if (cb) cb(0, msg);
    }
    return exit_code;
}

int install_verify_signature(const char *zip_path) {
    (void)zip_path;
    return 0;
}
