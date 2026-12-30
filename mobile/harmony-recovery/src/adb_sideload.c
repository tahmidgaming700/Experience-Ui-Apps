#include "adb_sideload.h"

#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#define SIDELOAD_PATH "/tmp/sideload.zip"

static pid_t adbd_pid = -1;

static void write_usb_config(void) {
    const char *paths[] = {
        "/sys/class/android_usb/android0/enable",
        NULL
    };

    for (int i = 0; paths[i]; i++) {
        FILE *fp = fopen(paths[i], "w");
        if (!fp) continue;

        fclose(fp);

        char dir[256];
        snprintf(dir, sizeof(dir), "%s", paths[i]);
        char *slash = strrchr(dir, '/');
        if (slash) *slash = '\0';

        char path_buf[300];

        snprintf(path_buf, sizeof(path_buf), "%s/enable", dir);
        fp = fopen(path_buf, "w");
        if (fp) { fprintf(fp, "0"); fclose(fp); }

        snprintf(path_buf, sizeof(path_buf), "%s/idVendor", dir);
        fp = fopen(path_buf, "w");
        if (fp) { fprintf(fp, "18d1"); fclose(fp); }

        snprintf(path_buf, sizeof(path_buf), "%s/idProduct", dir);
        fp = fopen(path_buf, "w");
        if (fp) { fprintf(fp, "4EE2"); fclose(fp); }

        snprintf(path_buf, sizeof(path_buf), "%s/functions", dir);
        fp = fopen(path_buf, "w");
        if (fp) { fprintf(fp, "adb"); fclose(fp); }

        snprintf(path_buf, sizeof(path_buf), "%s/enable", dir);
        fp = fopen(path_buf, "w");
        if (fp) { fprintf(fp, "1"); fclose(fp); }

        break;
    }

    FILE *fp = fopen("/sys/class/android_usb/android0/enable", "w");
    if (fp) { fprintf(fp, "1"); fclose(fp); }

    mkdir("/dev/usb-ffs", 0755);
    mkdir("/dev/usb-ffs/adb", 0755);
}

static int wait_for_sideload(install_progress_cb cb) {
    if (cb) cb(0, "Waiting for sideload connection...");
    if (cb) cb(0, "Connect USB and run: adb sideload <file.zip>");

    for (int i = 0; i < 600; i++) {
        struct stat st;
        if (stat(SIDELOAD_PATH, &st) == 0 && st.st_size > 0) {
            if (cb) cb(10, "Sideload received, installing...");
            return install_zip(SIDELOAD_PATH, cb);
        }
        usleep(500000);
    }

    if (cb) cb(0, "Sideload timed out (5 min)");
    return -1;
}

int start_sideload(install_progress_cb cb) {
    unlink(SIDELOAD_PATH);
    write_usb_config();

    adbd_pid = fork();
    if (adbd_pid < 0) {
        if (cb) cb(0, "Failed to fork adbd");
        return -1;
    }

    if (adbd_pid == 0) {
        setenv("ADB_SIDELOAD_PATH", SIDELOAD_PATH, 1);

        const char *adbd_paths[] = {
            "/sbin/adbd",
            "/system/bin/adbd",
            NULL
        };
        for (int i = 0; adbd_paths[i]; i++) {
            struct stat st;
            if (stat(adbd_paths[i], &st) == 0) {
                execl(adbd_paths[i], "adbd", "--root_seclabel=u:r:su:s0",
                      "--device_banner=recovery", NULL);
            }
        }
        _exit(127);
    }

    usleep(500000);

    int result = wait_for_sideload(cb);

    stop_sideload();
    return result;
}

int stop_sideload(void) {
    if (adbd_pid > 0) {
        kill(adbd_pid, SIGTERM);
        usleep(200000);
        kill(adbd_pid, SIGKILL);
        waitpid(adbd_pid, NULL, 0);
        adbd_pid = -1;
    }
    unlink(SIDELOAD_PATH);
    return 0;
}
