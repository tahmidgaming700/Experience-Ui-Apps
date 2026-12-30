/* Host test harness for the OTA command parser. Reads a command file, prints
 * the parsed fields. Lets the Python tests prove command_parse off-device. */
#include "command.h"

#include <stdio.h>

int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: command_test <command-file>\n");
        return 2;
    }
    FILE *f = fopen(argv[1], "r");
    if (!f) {
        perror("open");
        return 2;
    }
    char buf[4096];
    size_t n = fread(buf, 1, sizeof buf - 1, f);
    buf[n] = '\0';
    fclose(f);
    recovery_command c;
    command_parse(buf, &c);
    printf("has_update=%d\n", c.has_update);
    printf("update_package=%s\n", c.update_package);
    printf("wipe_cache=%d\n", c.wipe_cache);
    printf("wipe_data=%d\n", c.wipe_data);
    return 0;
}
