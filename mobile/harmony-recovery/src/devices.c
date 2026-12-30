#include "devices.h"

#include <stdio.h>
#include <string.h>

static const device_profile DEVICES[] = {
    {"jkm-lx2", "Huawei Y9 2019", "fstab.jkm-lx2"},
    {"wine", "Huawei Wine", "fstab.wine"},
    {NULL, NULL, NULL},
};

static const rom_target ROMS[] = {
    {"EarthOS Mobile", "ro.earthos.", "Harmony"},
    {"Altura OS Mobile", "ro.altura.", "Harmony"},
    {NULL, NULL, NULL},
};

const device_profile *device_profiles(void) { return DEVICES; }
const rom_target *rom_targets(void) { return ROMS; }

const device_profile *device_by_codename(const char *codename) {
    if (!codename) return NULL;
    for (int i = 0; DEVICES[i].codename; i++)
        if (strcmp(DEVICES[i].codename, codename) == 0) return &DEVICES[i];
    return NULL;
}

const rom_target *rom_by_name(const char *name) {
    if (!name) return NULL;
    for (int i = 0; ROMS[i].name; i++)
        if (strcmp(ROMS[i].name, name) == 0) return &ROMS[i];
    return NULL;
}

const device_profile *device_detect(void) {
    FILE *f = fopen("/proc/cmdline", "r");
    if (f) {
        char line[2048];
        if (fgets(line, sizeof line, f)) {
            const char *key = "androidboot.device=";
            char *p = strstr(line, key);
            if (p) {
                p += strlen(key);
                char code[64];
                int n = 0;
                while (p[n] && p[n] != ' ' && p[n] != '\n' &&
                       n < (int)sizeof code - 1) {
                    code[n] = p[n];
                    n++;
                }
                code[n] = '\0';
                const device_profile *d = device_by_codename(code);
                if (d) {
                    fclose(f);
                    return d;
                }
            }
        }
        fclose(f);
    }
    return &DEVICES[0]; /* default: Huawei Y9 2019 */
}
