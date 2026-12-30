#ifndef HARMONY_ONLINE_H
#define HARMONY_ONLINE_H

/* Harmony Internet Recovery — the catalogue of OSes it can fetch and install
 * over the network, per device. Every entry points at a Harmony-signed image;
 * the online flow verifies that signature (verify.c) before installing.
 *
 * The default source is the project's GitHub releases:
 *   https://github.com/tahmidgaming700/Experience-Ui-Apps/releases
 * These URLs are honest placeholders for the signed per-device artifacts; swap
 * the base by editing online-manifest.conf, which online_load() reads at run
 * time (falling back to the built-in table below if the file is absent).
 */

enum {
    ONLINE_INSTALL_ZIP = 0, /* a signed flashable ZIP -> package_install */
    ONLINE_FLASH_IMAGE = 1  /* a signed raw image -> flash_signed_image(label) */
};

typedef struct {
    const char *os;      /* "EarthOS Mobile" / "Altura OS Mobile" */
    const char *device;  /* device codename: "jkm-lx2" / "wine" */
    const char *url;     /* signed artifact URL */
    int kind;            /* ONLINE_INSTALL_ZIP or ONLINE_FLASH_IMAGE */
    const char *label;   /* by-name partition for ONLINE_FLASH_IMAGE, else "" */
} online_source;

#define ONLINE_MAX 32

typedef struct {
    online_source items[ONLINE_MAX];
    int count;
} online_catalog;

/* Load the catalog from online-manifest.conf if present, else the built-in
 * table. Never fails: returns a non-empty catalog. */
void online_load(const char *manifest_path, online_catalog *out);

/* The built-in default base URL (also the prefix used in the data manifest). */
const char *online_default_base(void);

/* Find the source for (os, device) in a loaded catalog, or NULL. */
const online_source *online_find(const online_catalog *c, const char *os,
                                 const char *device);

#endif
