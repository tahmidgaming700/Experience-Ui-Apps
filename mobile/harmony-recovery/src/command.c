#include "command.h"

#include <stdio.h>
#include <string.h>
#include <unistd.h>

void command_parse(const char *text, recovery_command *cmd) {
    memset(cmd, 0, sizeof *cmd);
    if (!text) return;
    const char *p = text;
    while (*p) {
        const char *nl = strchr(p, '\n');
        size_t len = nl ? (size_t)(nl - p) : strlen(p);
        while (len && (p[len - 1] == '\r' || p[len - 1] == ' ' ||
                       p[len - 1] == '\t'))
            len--;
        static const char PKG[] = "--update_package=";
        size_t pkglen = sizeof PKG - 1;
        if (len > pkglen && strncmp(p, PKG, pkglen) == 0) {
            size_t vlen = len - pkglen;
            if (vlen >= sizeof cmd->update_package)
                vlen = sizeof cmd->update_package - 1;
            memcpy(cmd->update_package, p + pkglen, vlen);
            cmd->update_package[vlen] = '\0';
            cmd->has_update = 1;
        } else if (len == 12 && strncmp(p, "--wipe_cache", 12) == 0) {
            cmd->wipe_cache = 1;
        } else if (len == 11 && strncmp(p, "--wipe_data", 11) == 0) {
            cmd->wipe_data = 1;
        }
        if (!nl) break;
        p = nl + 1;
    }
}

static int read_file(const char *path, char *buf, size_t n) {
    FILE *f = fopen(path, "r");
    if (!f) return 0;
    size_t got = fread(buf, 1, n - 1, f);
    fclose(f);
    buf[got] = '\0';
    return 1;
}

int command_load(recovery_command *cmd) {
    char buf[2048];
    memset(cmd, 0, sizeof *cmd);
    if (read_file(HARMONY_CMD_PATH, buf, sizeof buf) ||
        read_file(HARMONY_CMD_PATH_DATA, buf, sizeof buf)) {
        command_parse(buf, cmd);
        return 1;
    }
    return 0;
}

int command_clear(void) {
    unlink(HARMONY_CMD_PATH);
    unlink(HARMONY_CMD_PATH_DATA);
    return 0;
}
