#ifndef HARMONY_SNAPSHOT_H
#define HARMONY_SNAPSHOT_H

#include "volumes.h"

/* Back up a partition to <dest_dir>/<name>.img.gz and write a .sha256 sidecar
 * with the hash of the compressed image. Returns 0 on success. */
int snapshot_backup(const volume *v, const char *dest_dir);

/* Restore a partition from <src_dir>/<name>.img.gz after verifying it against
 * its .sha256 sidecar. Refuses to write protected partitions. Returns 0 on
 * success, -2 if the partition is protected, -3 on hash mismatch. */
int snapshot_restore(const volume *v, const char *src_dir);

/* Verify a compressed image against its sidecar without restoring. */
int snapshot_verify(const char *image_path);

#endif
