#include "flash.h"
#include "verify.h"

#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

/* Partitions a signed flash may write. erecovery_ramdisk is here on purpose:
 * fastboot refuses it on Kirin, so recovery is the only way to reflash it. */
static const char *FLASH_ALLOW[] = {
    "boot", "recovery", "recovery_ramdisk", "erecovery_ramdisk",
    "dtbo", "vendor_boot", NULL};

int flash_partition_allowed(const char *label) {
    if (!label) return 0;
    const char *base = strrchr(label, '/');
    base = base ? base + 1 : label;
    for (int i = 0; FLASH_ALLOW[i]; i++)
        if (strcmp(base, FLASH_ALLOW[i]) == 0) return 1;
    return 0;
}

int flash_signed_image(const char *image_path, const char *label) {
    if (!flash_partition_allowed(label)) return FLASH_NOT_ALLOWED;

    uint64_t payload = 0;
    int vr = harmony_verify_file(image_path, &payload);
    if (vr != HARMONY_VERIFY_OK) return FLASH_BAD_SIGNATURE;

    char dev[160];
    snprintf(dev, sizeof dev, "/dev/block/by-name/%s", label);

    int in = open(image_path, O_RDONLY);
    if (in < 0) return FLASH_IO;
    int out = open(dev, O_WRONLY);
    if (out < 0) {
        close(in);
        return FLASH_IO;
    }

    /* Copy exactly `payload` bytes — the signed image without the trailer. */
    uint8_t buf[65536];
    uint64_t left = payload;
    int rc = FLASH_OK;
    while (left > 0) {
        size_t want = left < sizeof buf ? (size_t)left : sizeof buf;
        ssize_t got = read(in, buf, want);
        if (got <= 0) { rc = FLASH_IO; break; }
        ssize_t off = 0;
        while (off < got) {
            ssize_t wr = write(out, buf + off, (size_t)(got - off));
            if (wr <= 0) { rc = FLASH_IO; break; }
            off += wr;
        }
        if (rc != FLASH_OK) break;
        left -= (uint64_t)got;
    }
    fsync(out);
    close(out);
    close(in);
    return rc;
}
