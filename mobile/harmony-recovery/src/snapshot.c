#include "snapshot.h"
#include "sha256.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <unistd.h>

static const char *base_name(const volume *v) {
    const char *name = v->by_name[0] ? v->by_name : v->mount_point;
    const char *slash = strrchr(name, '/');
    return slash ? slash + 1 : name;
}

static int write_sidecar(const char *image_path) {
    uint8_t digest[SHA256_DIGEST_LEN];
    if (sha256_file(image_path, digest) != 0) return -1;
    char hex[65];
    sha256_hex(digest, hex);
    char sidecar[720];
    snprintf(sidecar, sizeof sidecar, "%s.sha256", image_path);
    FILE *f = fopen(sidecar, "w");
    if (!f) return -1;
    fprintf(f, "%s  %s\n", hex, image_path);
    fclose(f);
    return 0;
}

int snapshot_verify(const char *image_path) {
    char sidecar[640];
    snprintf(sidecar, sizeof sidecar, "%s.sha256", image_path);
    FILE *f = fopen(sidecar, "r");
    if (!f) return -1;
    char expected[65] = "";
    if (fscanf(f, "%64s", expected) != 1) {
        fclose(f);
        return -1;
    }
    fclose(f);
    uint8_t digest[SHA256_DIGEST_LEN];
    if (sha256_file(image_path, digest) != 0) return -1;
    char hex[65];
    sha256_hex(digest, hex);
    return strcasecmp(hex, expected) == 0 ? 0 : -3;
}

int snapshot_backup(const volume *v, const char *dest_dir) {
    mkdir(dest_dir, 0755);
    char image[640];
    snprintf(image, sizeof image, "%s/%s.img.gz", dest_dir, base_name(v));
    char cmd[1200];
    snprintf(cmd, sizeof cmd, "dd if=%s bs=4M 2>/dev/null | gzip -1 > '%s'",
             v->device, image);
    if (system(cmd) != 0) return -1;
    struct stat st;
    if (stat(image, &st) != 0 || st.st_size == 0) return -1;
    return write_sidecar(image);
}

int snapshot_restore(const volume *v, const char *src_dir) {
    const char *name = v->by_name[0] ? v->by_name : v->device;
    if (volume_is_protected(name)) return -2;
    char image[640];
    snprintf(image, sizeof image, "%s/%s.img.gz", src_dir, base_name(v));
    int vr = snapshot_verify(image);
    if (vr != 0) return vr == -3 ? -3 : -1;
    char cmd[1200];
    snprintf(cmd, sizeof cmd, "gzip -dc '%s' | dd of=%s bs=4M 2>/dev/null",
             image, v->device);
    return system(cmd) == 0 ? 0 : -1;
}
