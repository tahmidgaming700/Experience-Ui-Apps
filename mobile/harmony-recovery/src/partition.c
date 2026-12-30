#include "partition.h"

#include <dirent.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

static int run_cmd(const char *cmd) {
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

static void scan_by_name(partition_list_t *list) {
    const char *dirs[] = {
        "/dev/block/by-name",
        "/dev/block/platform/soc/by-name",
        "/dev/block/bootdevice/by-name",
        NULL
    };

    for (int d = 0; dirs[d]; d++) {
        DIR *dir = opendir(dirs[d]);
        if (!dir) continue;

        struct dirent *ent;
        while ((ent = readdir(dir)) != NULL && list->count < PART_MAX) {
            if (ent->d_name[0] == '.') continue;

            partition_t *p = &list->parts[list->count];
            memset(p, 0, sizeof(*p));
            snprintf(p->name, PART_NAME_LEN, "%s", ent->d_name);

            char link_path[256];
            snprintf(link_path, sizeof(link_path), "%s/%s", dirs[d], ent->d_name);

            char resolved[PART_PATH_LEN];
            if (realpath(link_path, resolved))
                snprintf(p->device, PART_PATH_LEN, "%s", resolved);
            else
                snprintf(p->device, PART_PATH_LEN, "%s", link_path);

            list->count++;
        }
        closedir(dir);
        if (list->count > 0) break;
    }
}

static void scan_proc_partitions(partition_list_t *list) {
    if (list->count > 0) return;

    FILE *fp = fopen("/proc/partitions", "r");
    if (!fp) return;

    char line[256];
    while (fgets(line, sizeof(line), fp) && list->count < PART_MAX) {
        unsigned int major_num, minor_num;
        unsigned long blocks;
        char name[128];
        if (sscanf(line, " %u %u %lu %127s", &major_num, &minor_num, &blocks, name) != 4)
            continue;
        if (strncmp(name, "loop", 4) == 0 || strncmp(name, "ram", 3) == 0)
            continue;

        partition_t *p = &list->parts[list->count];
        memset(p, 0, sizeof(*p));
        snprintf(p->name, PART_NAME_LEN, "%s", name);
        snprintf(p->device, PART_PATH_LEN, "/dev/block/%s", name);
        p->size_mb = blocks / 1024;
        list->count++;
    }
    fclose(fp);
}

static void read_mounts(partition_list_t *list) {
    FILE *fp = fopen("/proc/mounts", "r");
    if (!fp) return;

    char line[512];
    while (fgets(line, sizeof(line), fp)) {
        char dev[256], mp[256], fs[64];
        if (sscanf(line, "%255s %255s %63s", dev, mp, fs) < 3) continue;

        char resolved[PART_PATH_LEN];
        const char *dev_real = dev;
        if (realpath(dev, resolved)) dev_real = resolved;

        for (int i = 0; i < list->count; i++) {
            if (strcmp(list->parts[i].device, dev_real) == 0 ||
                strcmp(list->parts[i].device, dev) == 0) {
                snprintf(list->parts[i].mount_point, PART_PATH_LEN, "%s", mp);
                snprintf(list->parts[i].fs_type, 32, "%s", fs);
                list->parts[i].mounted = 1;
                break;
            }
        }
    }
    fclose(fp);
}

int part_scan(partition_list_t *list) {
    memset(list, 0, sizeof(*list));
    scan_by_name(list);
    scan_proc_partitions(list);
    read_mounts(list);
    return list->count;
}

const char *part_find_device(partition_list_t *list, const char *name) {
    for (int i = 0; i < list->count; i++) {
        if (strcmp(list->parts[i].name, name) == 0)
            return list->parts[i].device;
    }
    return NULL;
}

int part_mount(const char *device, const char *mount_point, const char *fs_type) {
    mkdir(mount_point, 0755);

    const char *fs_list[] = {NULL};
    if (fs_type && fs_type[0]) {
        fs_list[0] = fs_type;
    }

    const char *try_fs[] = {"ext4", "f2fs", "vfat", "exfat", "squashfs", "erofs", NULL};
    const char **attempt = (fs_list[0]) ? fs_list : try_fs;

    for (int i = 0; attempt[i]; i++) {
        unsigned long flags = MS_NOATIME;
        if (mount(device, mount_point, attempt[i], flags, "") == 0)
            return 0;
    }
    fprintf(stderr, "part_mount: failed to mount %s on %s: %s\n",
            device, mount_point, strerror(errno));
    return -1;
}

int part_umount(const char *mount_point) {
    if (umount2(mount_point, MNT_DETACH) == 0) return 0;
    if (umount(mount_point) == 0) return 0;
    fprintf(stderr, "part_umount: %s: %s\n", mount_point, strerror(errno));
    return -1;
}

int part_format(const char *device, const char *fs_type) {
    char cmd[512];
    if (strcmp(fs_type, "ext4") == 0) {
        snprintf(cmd, sizeof(cmd),
                 "mke2fs -t ext4 -b 4096 -O ^metadata_csum '%s'", device);
    } else if (strcmp(fs_type, "f2fs") == 0) {
        snprintf(cmd, sizeof(cmd), "mkfs.f2fs -f '%s'", device);
    } else if (strcmp(fs_type, "vfat") == 0) {
        snprintf(cmd, sizeof(cmd), "mkfs.vfat '%s'", device);
    } else {
        fprintf(stderr, "part_format: unknown fs type: %s\n", fs_type);
        return -1;
    }
    return run_cmd(cmd);
}

int part_wipe_data(partition_list_t *list) {
    const char *dev = part_find_device(list, "userdata");
    if (!dev) dev = part_find_device(list, "data");
    if (!dev) {
        fprintf(stderr, "part_wipe_data: userdata partition not found\n");
        return -1;
    }

    part_umount("/data");

    if (part_format(dev, "ext4") != 0) {
        if (part_format(dev, "f2fs") != 0) return -1;
    }

    mkdir("/data", 0771);
    return part_mount(dev, "/data", NULL);
}

int part_wipe_cache(partition_list_t *list) {
    const char *dev = part_find_device(list, "cache");
    if (!dev) {
        fprintf(stderr, "part_wipe_cache: cache partition not found\n");
        return -1;
    }

    part_umount("/cache");

    if (part_format(dev, "ext4") != 0) return -1;

    mkdir("/cache", 0770);
    return part_mount(dev, "/cache", NULL);
}

int part_wipe_dalvik(void) {
    const char *paths[] = {
        "/data/dalvik-cache",
        "/cache/dalvik-cache",
        NULL
    };

    int ok = 0;
    for (int i = 0; paths[i]; i++) {
        char cmd[256];
        snprintf(cmd, sizeof(cmd), "rm -rf '%s'", paths[i]);
        if (run_cmd(cmd) == 0) ok = 1;
    }
    return ok ? 0 : -1;
}
