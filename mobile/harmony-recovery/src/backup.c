#include "backup.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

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

static void mkdir_p(const char *path) {
    char tmp[512];
    snprintf(tmp, sizeof(tmp), "%s", path);
    for (char *p = tmp + 1; *p; p++) {
        if (*p == '/') {
            *p = '\0';
            mkdir(tmp, 0755);
            *p = '/';
        }
    }
    mkdir(tmp, 0755);
}

int backup_compute_sha256(const char *file_path, char *out, size_t out_len) {
    if (out_len < 65) return -1;

    char cmd[512];
    snprintf(cmd, sizeof(cmd), "sha256sum '%s' 2>/dev/null", file_path);

    FILE *fp = popen(cmd, "r");
    if (!fp) return -1;

    char line[256];
    if (!fgets(line, sizeof(line), fp)) {
        pclose(fp);
        return -1;
    }
    pclose(fp);

    char *space = strchr(line, ' ');
    if (space) *space = '\0';
    if (strlen(line) != 64) return -1;

    snprintf(out, out_len, "%s", line);
    return 0;
}

int backup_verify_sha256(const char *file_path, const char *expected) {
    char computed[65];
    if (backup_compute_sha256(file_path, computed, sizeof(computed)) != 0)
        return -1;
    return strcmp(computed, expected) == 0 ? 0 : -1;
}

int backup_partition(const char *device, const char *name,
                     const char *dest_dir, backup_progress_cb cb) {
    if (!device || !name || !dest_dir) return -1;

    mkdir_p(dest_dir);

    time_t now = time(NULL);
    struct tm *tm = localtime(&now);
    char timestamp[32];
    strftime(timestamp, sizeof(timestamp), "%Y%m%d_%H%M%S", tm);

    char img_path[512], gz_path[512], sha_path[512];
    snprintf(img_path, sizeof(img_path), "%s/%s_%s.img", dest_dir, name, timestamp);
    snprintf(gz_path, sizeof(gz_path), "%s/%s_%s.img.gz", dest_dir, name, timestamp);
    snprintf(sha_path, sizeof(sha_path), "%s/%s_%s.sha256", dest_dir, name, timestamp);

    if (cb) cb(5, "Reading partition...");

    char cmd[1024];
    snprintf(cmd, sizeof(cmd), "dd if='%s' of='%s' bs=4096 2>/dev/null", device, img_path);
    if (run_shell(cmd) != 0) {
        if (cb) cb(0, "dd failed");
        return -1;
    }

    if (cb) cb(50, "Compressing...");

    snprintf(cmd, sizeof(cmd), "gzip -1 '%s'", img_path);
    if (run_shell(cmd) != 0) {
        if (cb) cb(0, "Compression failed");
        unlink(img_path);
        return -1;
    }

    if (cb) cb(80, "Computing checksum...");

    char sha[65];
    if (backup_compute_sha256(gz_path, sha, sizeof(sha)) == 0) {
        FILE *fp = fopen(sha_path, "w");
        if (fp) {
            fprintf(fp, "%s  %s_%s.img.gz\n", sha, name, timestamp);
            fclose(fp);
        }
    }

    if (cb) {
        char msg[256];
        snprintf(msg, sizeof(msg), "Backed up %s to %s", name, gz_path);
        cb(100, msg);
    }
    return 0;
}

int restore_partition(const char *device, const char *src_file,
                      backup_progress_cb cb) {
    if (!device || !src_file) return -1;

    struct stat st;
    if (stat(src_file, &st) != 0) {
        if (cb) cb(0, "Backup file not found");
        return -1;
    }

    char sha_path[512];
    snprintf(sha_path, sizeof(sha_path), "%s", src_file);
    size_t len = strlen(sha_path);

    int is_gz = (len > 3 && strcmp(sha_path + len - 3, ".gz") == 0);

    if (is_gz) {
        snprintf(sha_path + len - 3, sizeof(sha_path) - len + 3, ".sha256");
        sha_path[len - 3 + 7] = '\0';
    } else {
        snprintf(sha_path + len, sizeof(sha_path) - len, ".sha256");
    }

    if (stat(sha_path, &st) == 0) {
        if (cb) cb(5, "Verifying checksum...");
        FILE *fp = fopen(sha_path, "r");
        if (fp) {
            char expected[65];
            if (fscanf(fp, "%64s", expected) == 1) {
                fclose(fp);
                if (backup_verify_sha256(src_file, expected) != 0) {
                    if (cb) cb(0, "Checksum mismatch! Aborting.");
                    return -1;
                }
            } else {
                fclose(fp);
            }
        }
    }

    if (cb) cb(20, "Restoring partition...");

    char cmd[1024];
    if (is_gz) {
        snprintf(cmd, sizeof(cmd),
                 "gzip -d -c '%s' | dd of='%s' bs=4096 2>/dev/null", src_file, device);
    } else {
        snprintf(cmd, sizeof(cmd),
                 "dd if='%s' of='%s' bs=4096 2>/dev/null", src_file, device);
    }

    if (run_shell(cmd) != 0) {
        if (cb) cb(0, "Restore failed");
        return -1;
    }

    sync();

    if (cb) cb(100, "Restore complete!");
    return 0;
}

int backup_list_available(const char *dir, char names[][128], int max_names) {
    char cmd[512];
    snprintf(cmd, sizeof(cmd), "ls -1 '%s' 2>/dev/null", dir);

    FILE *fp = popen(cmd, "r");
    if (!fp) return 0;

    int count = 0;
    char line[256];
    while (fgets(line, sizeof(line), fp) && count < max_names) {
        line[strcspn(line, "\n")] = '\0';
        size_t flen = strlen(line);
        if ((flen > 7 && strcmp(line + flen - 7, ".img.gz") == 0) ||
            (flen > 4 && strcmp(line + flen - 4, ".img") == 0)) {
            snprintf(names[count], 128, "%s", line);
            count++;
        }
    }
    pclose(fp);
    return count;
}
