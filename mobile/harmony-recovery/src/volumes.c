#include "volumes.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <unistd.h>

/* Partition labels that recovery must never format or overwrite. Wiping any of
 * these can hard-brick the device, so formatting is refused outright. */
static const char *PROTECTED[] = {
    "xloader", "fastboot", "dts", "dto", "oeminfo", "nvme",
    "modemnvm", "vbmeta", "erecovery", "sbl1", "tz", "rpm", "aboot",
    "frp", "persist", NULL};

static void strip(char *s) {
    char *e = s + strlen(s);
    while (e > s && (e[-1] == '\n' || e[-1] == '\r' || e[-1] == ' ' ||
                     e[-1] == '\t'))
        *--e = '\0';
    while (*s == ' ' || *s == '\t') memmove(s, s + 1, strlen(s));
}

int volume_is_protected(const char *name) {
    if (!name) return 0;
    const char *base = strrchr(name, '/');
    base = base ? base + 1 : name;
    for (int i = 0; PROTECTED[i]; i++) {
        size_t len = strlen(PROTECTED[i]);
        if (strncmp(base, PROTECTED[i], len) == 0) return 1;
    }
    return 0;
}

int volumes_load(volume_table *t, const char *fstab_path) {
    memset(t, 0, sizeof *t);
    FILE *f = fopen(fstab_path, "r");
    if (!f) return -1;
    char line[512];
    while (fgets(line, sizeof line, f) && t->count < VOL_MAX) {
        char *hash = strchr(line, '#');
        if (hash) *hash = '\0';
        strip(line);
        if (line[0] == '\0') continue;
        char dev[128] = "", mnt[64] = "", fs[16] = "";
        if (sscanf(line, "%127s %63s %15s", dev, mnt, fs) < 3) continue;
        volume *v = &t->items[t->count++];
        snprintf(v->device, sizeof v->device, "%s", dev);
        snprintf(v->mount_point, sizeof v->mount_point, "%s", mnt);
        snprintf(v->fs_type, sizeof v->fs_type, "%s", fs);
        if (strncmp(dev, "/dev/block/by-name/", 19) == 0)
            snprintf(v->by_name, sizeof v->by_name, "%s", dev);
    }
    fclose(f);
    volumes_resolve(t);
    return 0;
}

void volumes_resolve(volume_table *t) {
    for (int i = 0; i < t->count; i++) {
        volume *v = &t->items[i];
        if (v->by_name[0]) {
            char target[96];
            ssize_t n = readlink(v->by_name, target, sizeof target - 1);
            if (n > 0) {
                target[n] = '\0';
                if (target[0] == '/') {
                    snprintf(v->device, sizeof v->device, "%s", target);
                } else {
                    snprintf(v->device, sizeof v->device,
                             "/dev/block/by-name/%s", target);
                }
            }
        }
    }
}

volume *volume_for(volume_table *t, const char *mount_point) {
    for (int i = 0; i < t->count; i++)
        if (strcmp(t->items[i].mount_point, mount_point) == 0)
            return &t->items[i];
    return NULL;
}

int volume_mount(volume *v) {
    if (v->mounted) return 0;
    mkdir(v->mount_point, 0755);
    const char *types[] = {v->fs_type, "ext4", "f2fs", "vfat", NULL};
    for (int i = 0; types[i]; i++) {
        if (types[i][0] == '\0') continue;
        if (mount(v->device, v->mount_point, types[i], 0, NULL) == 0) {
            v->mounted = 1;
            return 0;
        }
    }
    return -1;
}

int volume_unmount(volume *v) {
    if (!v->mounted) return 0;
    if (umount(v->mount_point) == 0) {
        v->mounted = 0;
        return 0;
    }
    return -1;
}

int volume_format(volume *v) {
    const char *name = v->by_name[0] ? v->by_name : v->device;
    if (volume_is_protected(name)) return -2; /* refused: protected partition */
    if (v->mounted) volume_unmount(v);
    char cmd[512];
    if (strcmp(v->fs_type, "f2fs") == 0)
        snprintf(cmd, sizeof cmd, "mkfs.f2fs -f %s", v->device);
    else if (strcmp(v->fs_type, "vfat") == 0)
        snprintf(cmd, sizeof cmd, "mkfs.vfat %s", v->device);
    else
        snprintf(cmd, sizeof cmd, "mkfs.ext4 -F %s", v->device);
    return system(cmd) == 0 ? 0 : -1;
}
