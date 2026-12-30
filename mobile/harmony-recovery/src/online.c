#include "online.h"

#include <stdio.h>
#include <string.h>

#define BASE \
    "https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download"

/* Built-in fallback catalog: EarthOS Mobile and Altura OS Mobile, each for the
 * Huawei Y9 2019 (jkm-lx2) and Huawei Wine (wine). Signed ZIPs install through
 * package.c; the signature is checked first either way. */
static const online_source BUILTIN[] = {
    {"EarthOS Mobile", "jkm-lx2",
     BASE "/earthos-s-1.0/EarthOSMobile-jkm-lx2-signed.zip",
     ONLINE_INSTALL_ZIP, ""},
    {"EarthOS Mobile", "wine",
     BASE "/earthos-s-1.0/EarthOSMobile-wine-signed.zip", ONLINE_INSTALL_ZIP,
     ""},
    {"Altura OS Mobile", "jkm-lx2",
     BASE "/altura-os-y9-1.0/AlturaOSMobile-jkm-lx2-signed.zip",
     ONLINE_INSTALL_ZIP, ""},
    {"Altura OS Mobile", "wine",
     BASE "/altura-os-y9-1.0/AlturaOSMobile-wine-signed.zip",
     ONLINE_INSTALL_ZIP, ""},
};
#define BUILTIN_COUNT ((int)(sizeof BUILTIN / sizeof BUILTIN[0]))

const char *online_default_base(void) { return BASE; }

static void load_builtin(online_catalog *out) {
    out->count = 0;
    for (int i = 0; i < BUILTIN_COUNT && out->count < ONLINE_MAX; i++)
        out->items[out->count++] = BUILTIN[i];
}

/* The manifest is pipe-delimited: os|device|url[|kind|label]
 * kind is "zip" (default) or "image"; label is the by-name target for images.
 * Lines beginning with '#' and blank lines are ignored. Parsed strings are kept
 * in a static arena so the online_source const char* pointers stay valid. */
static char arena[8192];
static size_t arena_used;

static const char *dup_arena(const char *s, size_t n) {
    if (arena_used + n + 1 > sizeof arena) return NULL;
    char *p = arena + arena_used;
    memcpy(p, s, n);
    p[n] = '\0';
    arena_used += n + 1;
    return p;
}

void online_load(const char *manifest_path, online_catalog *out) {
    out->count = 0;
    arena_used = 0;

    FILE *f = manifest_path ? fopen(manifest_path, "r") : NULL;
    if (!f) {
        load_builtin(out);
        return;
    }

    char line[1024];
    while (fgets(line, sizeof line, f) && out->count < ONLINE_MAX) {
        char *s = line;
        while (*s == ' ' || *s == '\t') s++;
        if (*s == '#' || *s == '\n' || *s == '\0') continue;

        char *nl = strpbrk(s, "\r\n");
        if (nl) *nl = '\0';

        char *fields[5] = {0};
        int nf = 0;
        char *tok = s;
        for (char *p = s;; p++) {
            if (*p == '|' || *p == '\0') {
                int last = (*p == '\0');
                *p = '\0';
                if (nf < 5) fields[nf++] = tok;
                tok = p + 1;
                if (last) break;
            }
        }
        if (nf < 3 || !fields[0][0] || !fields[1][0] || !fields[2][0]) continue;

        online_source src;
        src.os = dup_arena(fields[0], strlen(fields[0]));
        src.device = dup_arena(fields[1], strlen(fields[1]));
        src.url = dup_arena(fields[2], strlen(fields[2]));
        src.kind = (nf >= 4 && strcmp(fields[3], "image") == 0)
                       ? ONLINE_FLASH_IMAGE
                       : ONLINE_INSTALL_ZIP;
        src.label = (nf >= 5) ? dup_arena(fields[4], strlen(fields[4])) : "";
        if (!src.os || !src.device || !src.url || !src.label) break; /* arena full */
        out->items[out->count++] = src;
    }
    fclose(f);

    if (out->count == 0) load_builtin(out);
}

const online_source *online_find(const online_catalog *c, const char *os,
                                 const char *device) {
    if (!c || !os || !device) return NULL;
    for (int i = 0; i < c->count; i++)
        if (strcmp(c->items[i].os, os) == 0 &&
            strcmp(c->items[i].device, device) == 0)
            return &c->items[i];
    return NULL;
}
