/*
 * ext4-dedup: share identical data blocks of regular files in an ext4 image, the way
 * AOSP's `e2fsdroid -s` does for system images, and set the shared_blocks feature.
 *
 * Why: prebuilt GSIs such as the LineageOS 18.1 TV GSI ship deduplicated
 * (shared_blocks). Editing them with debugfs needs `e2fsck -E unshare_blocks`, which
 * copies every shared block and grows the image by ~290 MiB. This tool puts the
 * deduplication back after editing, so the repacked image is about the size of the base.
 *
 *   ext4-dedup IMAGE            deduplicate; keeps the feature off (resize2fs -M next)
 *   ext4-dedup --mark IMAGE     set the shared_blocks feature (after the final resize)
 *
 * Only data blocks of regular, extent-mapped files in initialised extents are shared;
 * directories, symlinks, xattr blocks and extent-tree blocks are never touched. A block
 * is shared only after a full byte comparison with the block it is mapped to, so a
 * hash collision can never merge different data. The canonical block (first seen) stays
 * allocated and unchanged; the duplicate is freed. The filesystem stays mountable
 * read-only by any kernel that mounts the base (shared_blocks is a read-only-compatible
 * feature that the base already uses). e2fsck accepts duplicate blocks only while
 * shared_blocks is set, which is why --mark exists.
 *
 * Build: cc -O2 -o ext4-dedup ext4-dedup.c -lext2fs -lcom_err   (libext2fs-dev)
 */
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ext2fs/ext2fs.h>

struct slot { uint64_t hash; blk64_t blk; };
static struct slot *table;
static uint64_t table_mask;
static unsigned blksz;
static unsigned char *buf, *cmpbuf;

static uint64_t hash_block(const unsigned char *p, unsigned n)
{
	uint64_t h = 1469598103934665603ULL;
	for (unsigned i = 0; i < n; i += 8) {
		uint64_t v;
		memcpy(&v, p + i, 8);
		h ^= v;
		h *= 1099511628211ULL;
		h ^= h >> 29;
	}
	return h | 1; /* 0 marks an empty slot */
}

static void die(errcode_t err, const char *what)
{
	fprintf(stderr, "ext4-dedup: %s: %s\n", what, error_message(err));
	exit(1);
}

struct change { blk64_t lblk, from, to; };

int main(int argc, char **argv)
{
	int mark = 0;
	const char *image;
	if (argc == 3 && !strcmp(argv[1], "--mark")) { mark = 1; image = argv[2]; }
	else if (argc == 2) image = argv[1];
	else { fprintf(stderr, "usage: ext4-dedup [--mark] IMAGE\n"); return 2; }

	ext2_filsys fs;
	errcode_t err = ext2fs_open(image, EXT2_FLAG_RW | EXT2_FLAG_64BITS, 0, 0, unix_io_manager, &fs);
	if (err) die(err, "open");
	if (mark) {
		ext2fs_set_feature_shared_blocks(fs->super);
		ext2fs_mark_super_dirty(fs);
		if ((err = ext2fs_close_free(&fs))) die(err, "close");
		printf("shared_blocks feature set\n");
		return 0;
	}
	if (ext2fs_has_feature_shared_blocks(fs->super)) {
		fprintf(stderr, "ext4-dedup: image already has shared_blocks; run e2fsck -E unshare_blocks first\n");
		return 1;
	}
	if ((err = ext2fs_read_bitmaps(fs))) die(err, "read bitmaps");
	blksz = fs->blocksize;
	if (blksz % 8) { fprintf(stderr, "odd block size\n"); return 1; }
	uint64_t want = ext2fs_blocks_count(fs->super) * 2, cap = 1024;
	while (cap < want) cap <<= 1;
	table = calloc(cap, sizeof(*table));
	table_mask = cap - 1;
	buf = malloc(blksz);
	cmpbuf = malloc(blksz);
	if (!table || !buf || !cmpbuf) { fprintf(stderr, "out of memory\n"); return 1; }

	uint64_t files = 0, scanned = 0, shared = 0, skipped_map = 0;
	struct change *changes = NULL;
	size_t nchanges = 0, capchanges = 0;
	ext2_inode_scan scan;
	if ((err = ext2fs_open_inode_scan(fs, 0, &scan))) die(err, "inode scan");
	for (;;) {
		ext2_ino_t ino;
		struct ext2_inode inode;
		err = ext2fs_get_next_inode(scan, &ino, &inode);
		if (err) die(err, "next inode");
		if (!ino) break;
		if (!inode.i_links_count || !LINUX_S_ISREG(inode.i_mode)) continue;
		if (inode.i_flags & EXT4_INLINE_DATA_FL) continue;
		if (!(inode.i_flags & EXT4_EXTENTS_FL)) { skipped_map++; continue; }
		files++;
		ext2_extent_handle_t h;
		if ((err = ext2fs_extent_open2(fs, ino, &inode, &h))) die(err, "extent open");
		struct ext2fs_extent ext;
		nchanges = 0;
		err = ext2fs_extent_get(h, EXT2_EXTENT_ROOT, &ext);
		while (!err) {
			if ((ext.e_flags & EXT2_EXTENT_FLAGS_LEAF) && !(ext.e_flags & EXT2_EXTENT_FLAGS_UNINIT)
			    && !(ext.e_flags & EXT2_EXTENT_FLAGS_SECOND_VISIT)) {
				for (blk64_t i = 0; i < ext.e_len; i++) {
					blk64_t pb = ext.e_pblk + i;
					if ((err = io_channel_read_blk64(fs->io, pb, 1, buf))) die(err, "read");
					scanned++;
					uint64_t hv = hash_block(buf, blksz);
					uint64_t s = hv & table_mask;
					blk64_t match = 0;
					while (table[s].hash) {
						if (table[s].hash == hv) {
							if ((err = io_channel_read_blk64(fs->io, table[s].blk, 1, cmpbuf))) die(err, "read");
							if (!memcmp(buf, cmpbuf, blksz)) { match = table[s].blk; break; }
						}
						s = (s + 1) & table_mask;
					}
					if (!match) { table[s].hash = hv; table[s].blk = pb; continue; }
					if (nchanges == capchanges) {
						capchanges = capchanges ? capchanges * 2 : 256;
						changes = realloc(changes, capchanges * sizeof(*changes));
						if (!changes) { fprintf(stderr, "out of memory\n"); return 1; }
					}
					changes[nchanges++] = (struct change){ ext.e_lblk + i, pb, match };
				}
			}
			err = ext2fs_extent_get(h, EXT2_EXTENT_NEXT, &ext);
		}
		if (err != EXT2_ET_EXTENT_NO_NEXT) die(err, "extent walk");
		for (size_t c = 0; c < nchanges; c++) {
			/* free the duplicate first: set_bmap may need a block to split the tree */
			ext2fs_block_alloc_stats2(fs, changes[c].from, -1);
			if ((err = ext2fs_extent_set_bmap(h, changes[c].lblk, changes[c].to, 0))) die(err, "set bmap");
			shared++;
		}
		/* i_blocks is unchanged: the inode still references as many blocks */
		ext2fs_extent_free(h);
	}
	ext2fs_close_inode_scan(scan);
	ext2fs_mark_bb_dirty(fs);
	ext2fs_mark_super_dirty(fs);
	if ((err = ext2fs_close_free(&fs))) die(err, "close");
	printf("files %llu, data blocks scanned %llu, blocks shared %llu (%.1f MiB freed), block-mapped files skipped %llu\n",
	       (unsigned long long)files, (unsigned long long)scanned, (unsigned long long)shared,
	       shared * (double)blksz / 1048576.0, (unsigned long long)skipped_map);
	return 0;
}
