#ifndef HARMONY_FLASH_H
#define HARMONY_FLASH_H

#include <stdint.h>

/* Signed partition flashing.
 *
 * This is the ONE path allowed to write images (including erecovery_ramdisk,
 * which fastboot refuses on Huawei Kirin devices) — but only after the image's
 * Harmony signature verifies, and only to a partition on the explicit flash
 * allow-list. Casual format in volumes.c still refuses these partitions; this
 * is a deliberate, operator-driven flash, not an accidental wipe.
 *
 * Compile-only: never run on a device.
 */

enum {
    FLASH_OK = 0,
    FLASH_BAD_SIGNATURE = -1, /* image is not Harmony-signed */
    FLASH_NOT_ALLOWED = -2,   /* partition is not on the flash allow-list */
    FLASH_IO = -3             /* could not read image or write partition */
};

/* True if `label` (a by-name partition label) may be written by a signed flash.
 * The allow-list is the set of images one legitimately reflashes:
 * boot, recovery, recovery_ramdisk, erecovery_ramdisk, dtbo, vendor_boot. */
int flash_partition_allowed(const char *label);

/* Verify image_path's Harmony signature, then write its payload (the signed
 * bytes, trailer stripped) to /dev/block/by-name/<label>. Returns a FLASH_*
 * code. Writes nothing unless the signature verifies and the partition is
 * allowed. */
int flash_signed_image(const char *image_path, const char *label);

#endif
