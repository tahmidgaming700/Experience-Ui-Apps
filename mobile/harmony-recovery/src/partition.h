#ifndef HARMONY_PARTITION_H
#define HARMONY_PARTITION_H

#define PART_MAX       64
#define PART_NAME_LEN  64
#define PART_PATH_LEN  128

typedef struct {
    char name[PART_NAME_LEN];
    char device[PART_PATH_LEN];
    char mount_point[PART_PATH_LEN];
    char fs_type[32];
    unsigned long size_mb;
    int  mounted;
} partition_t;

typedef struct {
    partition_t parts[PART_MAX];
    int         count;
} partition_list_t;

int  part_scan(partition_list_t *list);
int  part_mount(const char *device, const char *mount_point, const char *fs_type);
int  part_umount(const char *mount_point);
int  part_format(const char *device, const char *fs_type);
int  part_wipe_data(partition_list_t *list);
int  part_wipe_cache(partition_list_t *list);
int  part_wipe_dalvik(void);
const char *part_find_device(partition_list_t *list, const char *name);

#endif
