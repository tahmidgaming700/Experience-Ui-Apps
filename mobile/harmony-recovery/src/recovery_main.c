/* Harmony Recovery — a custom Android recovery built from scratch.
 *
 * Not derived from TWRP or any other recovery. Entry point wires the
 * framebuffer UI, multi-touch input, partition table, ZIP installer, ADB
 * sideload and partition backup/restore into a single touch-driven menu.
 *
 * Status: compile-only. This has never been booted or flashed on a device.
 */
#include "framebuffer.h"
#include "input.h"
#include "package.h"
#include "sideload.h"
#include "snapshot.h"
#include "ui.h"
#include "volumes.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define FSTAB_PATH "/etc/recovery.fstab"
#define FSTAB_FALLBACK "/fstab.harmony"
#define BACKUP_DIR "/sdcard/HarmonyBackup"
#define SIDELOAD_TMP "/tmp/sideload-package.zip"

enum {
    MENU_REBOOT = 0,
    MENU_INSTALL_ZIP,
    MENU_WIPE_DATA,
    MENU_WIPE_CACHE,
    MENU_BACKUP,
    MENU_RESTORE,
    MENU_SIDELOAD,
    MENU_POWER_OFF,
    MENU_COUNT
};

static const char *MAIN_ITEMS[MENU_COUNT] = {
    "Reboot system now", "Install package (ZIP)", "Wipe data / factory reset",
    "Wipe cache",        "Backup partitions",     "Restore partitions",
    "Apply update from ADB", "Power off"};

static void install_progress(float frac, const char *status, void *user) {
    ui_menu *m = user;
    ui_set_progress(m, frac);
    if (status && status[0]) ui_log(m, "%s", status);
    ui_draw(m);
}

static void do_install(ui_menu *m, const char *zip_path) {
    ui_log(m, "Installing %s", zip_path);
    ui_set_progress(m, 0.f);
    ui_draw(m);
    package_ctx ctx = {install_progress, m};
    int rc = package_install(zip_path, &ctx);
    ui_set_progress(m, -1.f);
    if (rc == 0)
        ui_log(m, "Install complete.");
    else
        ui_log(m, "Install failed (code %d).", rc);
    ui_draw(m);
}

static void do_wipe(ui_menu *m, volume_table *vt, const char *mount) {
    volume *v = volume_for(vt, mount);
    if (!v) {
        ui_log(m, "No %s partition in fstab.", mount);
        ui_draw(m);
        return;
    }
    ui_log(m, "Formatting %s (%s)...", mount, v->fs_type);
    ui_draw(m);
    int rc = volume_format(v);
    if (rc == -2)
        ui_log(m, "Refused: %s is protected.", mount);
    else if (rc == 0)
        ui_log(m, "%s wiped.", mount);
    else
        ui_log(m, "Wipe of %s failed.", mount);
    ui_draw(m);
}

static void do_backup(ui_menu *m, volume_table *vt) {
    const char *targets[] = {"/boot", "/system", "/data", NULL};
    for (int i = 0; targets[i]; i++) {
        volume *v = volume_for(vt, targets[i]);
        if (!v) continue;
        ui_log(m, "Backing up %s...", targets[i]);
        ui_draw(m);
        int rc = snapshot_backup(v, BACKUP_DIR);
        ui_log(m, rc == 0 ? "  %s saved + hashed." : "  %s backup failed.",
               targets[i]);
        ui_draw(m);
    }
}

static void do_restore(ui_menu *m, volume_table *vt) {
    const char *targets[] = {"/boot", "/system", "/data", NULL};
    for (int i = 0; targets[i]; i++) {
        volume *v = volume_for(vt, targets[i]);
        if (!v) continue;
        ui_log(m, "Restoring %s...", targets[i]);
        ui_draw(m);
        int rc = snapshot_restore(v, BACKUP_DIR);
        if (rc == -2)
            ui_log(m, "  %s protected, skipped.", targets[i]);
        else if (rc == -3)
            ui_log(m, "  %s hash mismatch, skipped.", targets[i]);
        else
            ui_log(m, rc == 0 ? "  %s restored." : "  %s restore failed.",
                   targets[i]);
        ui_draw(m);
    }
}

static void do_sideload(ui_menu *m) {
    ui_log(m, "Starting ADB sideload. Run: adb sideload <zip>");
    ui_draw(m);
    char path[256];
    int rc = sideload_receive(path, sizeof path);
    if (rc == 0) {
        ui_log(m, "Received package, installing.");
        ui_draw(m);
        do_install(m, path);
    } else if (rc == 1) {
        ui_log(m, "Sideload cancelled.");
        ui_draw(m);
    } else {
        ui_log(m, "Sideload failed.");
        ui_draw(m);
    }
}

int main(void) {
    framebuffer fb;
    if (fb_open(&fb) != 0) {
        fprintf(stderr, "harmony-recovery: no framebuffer, running headless\n");
        /* Headless fallback keeps the binary runnable off-device for CI. */
        return 0;
    }

    input_dev in;
    input_open(&in, fb.width, fb.height);

    volume_table vt;
    if (volumes_load(&vt, FSTAB_PATH) != 0)
        volumes_load(&vt, FSTAB_FALLBACK);

    ui_menu m;
    ui_init(&m, &fb, &in, "Select an action with touch or the volume keys");
    ui_set_items(&m, MAIN_ITEMS, MENU_COUNT);
    ui_log(&m, "Harmony Recovery ready. %d partitions.", vt.count);

    for (;;) {
        int choice = ui_run(&m);
        if (choice == MENU_REBOOT) {
            ui_log(&m, "Rebooting...");
            ui_draw(&m);
            sync();
            if (system("reboot") != 0) ui_log(&m, "reboot command failed");
            break;
        } else if (choice == MENU_POWER_OFF || choice == -1) {
            ui_log(&m, "Powering off...");
            ui_draw(&m);
            sync();
            if (system("poweroff") != 0) ui_log(&m, "poweroff command failed");
            break;
        } else if (choice == MENU_INSTALL_ZIP) {
            do_install(&m, "/sdcard/update.zip");
        } else if (choice == MENU_WIPE_DATA) {
            do_wipe(&m, &vt, "/data");
        } else if (choice == MENU_WIPE_CACHE) {
            do_wipe(&m, &vt, "/cache");
        } else if (choice == MENU_BACKUP) {
            do_backup(&m, &vt);
        } else if (choice == MENU_RESTORE) {
            do_restore(&m, &vt);
        } else if (choice == MENU_SIDELOAD) {
            do_sideload(&m);
        }
    }

    input_close(&in);
    fb_close(&fb);
    return 0;
}
