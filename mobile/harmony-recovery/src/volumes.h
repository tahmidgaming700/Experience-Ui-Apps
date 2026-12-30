#ifndef HARMONY_VOLUMES_H
#define HARMONY_VOLUMES_H

#define VOL_MAX 32

typedef struct {
    char mount_point[64];   /* e.g. /system */
    char device[128];       /* resolved block device */
    char by_name[128];      /* /dev/block/by-name/<label> if known */
    char fs_type[16];       /* ext4 / f2fs / vfat */
    int mounted;
} volume;

typedef struct {
    volume items[VOL_MAX];
    int count;
} volume_table;

/* Parse an fstab (Harmony format: <by-name|device> <mount> <fstype>). */
int volumes_load(volume_table *t, const char *fstab_path);

/* Resolve by-name symlinks against /dev/block/by-name. */
void volumes_resolve(volume_table *t);

volume *volume_for(volume_table *t, const char *mount_point);

int volume_mount(volume *v);
int volume_unmount(volume *v);

/* Format a volume to its declared fs type (mkfs.ext4 / mkfs.f2fs / mkfs.vfat).
 * Refuses to touch partitions that must never be wiped. */
int volume_format(volume *v);

/* True if a partition label is on the never-touch list (bootloader, modem,
 * vendor-critical images). Protects the device from a catastrophic wipe. */
int volume_is_protected(const char *by_name_or_device);

#endif
