#ifndef HARMONY_DEVICES_H
#define HARMONY_DEVICES_H

/* Device profiles and installable ROM targets known to Harmony Recovery.
 *
 * Devices are Huawei Kirin phones (the PC-maker name ban applies only to the
 * Altura PC tree, not to mobile recovery). Each profile names the fstab that
 * carries the device's by-name partition map — including erecovery_ramdisk.
 *
 * ROM targets are the operating systems Harmony signs and this recovery will
 * install: EarthOS Mobile and Altura OS Mobile.
 */

typedef struct {
    const char *codename;  /* androidboot.device value, e.g. "jkm-lx2" */
    const char *model;     /* human name, e.g. "Huawei Y9 2019" */
    const char *fstab;     /* fstab file in the recovery, e.g. "fstab.jkm-lx2" */
} device_profile;

typedef struct {
    const char *name;        /* "EarthOS Mobile" */
    const char *prop_prefix; /* identifying build.prop key prefix */
    const char *signer;      /* who signs its packages */
} rom_target;

/* NULL-terminated tables. */
const device_profile *device_profiles(void);
const rom_target *rom_targets(void);

/* Look up a device profile by codename, or NULL. */
const device_profile *device_by_codename(const char *codename);

/* Detect the running device from /proc/cmdline (androidboot.device=...).
 * Falls back to the first profile if nothing matches. Never returns NULL. */
const device_profile *device_detect(void);

/* Look up a ROM target by name, or NULL. */
const rom_target *rom_by_name(const char *name);

#endif
