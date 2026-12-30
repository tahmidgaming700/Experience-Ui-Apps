#ifndef HARMONY_BACKUP_H
#define HARMONY_BACKUP_H

#include <stddef.h>

#define BACKUP_DIR "/sdcard/HarmonyBackup"

typedef void (*backup_progress_cb)(int percent, const char *msg);

int  backup_partition(const char *device, const char *name,
                      const char *dest_dir, backup_progress_cb cb);
int  restore_partition(const char *device, const char *src_file,
                       backup_progress_cb cb);
int  backup_verify_sha256(const char *file_path, const char *expected);
int  backup_compute_sha256(const char *file_path, char *out, size_t out_len);
int  backup_list_available(const char *dir, char names[][128], int max_names);

#endif
