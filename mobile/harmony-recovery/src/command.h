#ifndef HARMONY_COMMAND_H
#define HARMONY_COMMAND_H

/* Boot-time OTA command, so an updater app can queue an install and reboot to
 * recovery (the classic AOSP /cache/recovery/command mechanism). The Experience
 * Updater writes this with root; Harmony Recovery applies it on boot and clears
 * it. Compile-only; never booted on a device (boot_tested=false). */

#define HARMONY_CMD_PATH "/cache/recovery/command"
#define HARMONY_CMD_PATH_DATA "/data/cache/recovery/command"

typedef struct {
    int has_update;              /* --update_package= was present */
    char update_package[512];    /* the queued package path */
    int wipe_cache;              /* --wipe_cache present */
    int wipe_data;               /* --wipe_data present */
} recovery_command;

/* Parse AOSP-style recovery args (one per line) from a NUL-terminated buffer.
 * Pure and side-effect free, so it is unit-tested off-device. */
void command_parse(const char *text, recovery_command *cmd);

/* Load the queued command from HARMONY_CMD_PATH, then HARMONY_CMD_PATH_DATA
 * (phones without a /cache partition). Returns 1 if a command file was read. */
int command_load(recovery_command *cmd);

/* Remove both command files so the OTA is not re-applied on the next boot. */
int command_clear(void);

#endif
