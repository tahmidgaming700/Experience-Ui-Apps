/* Harmony Internet Recovery — the network-enabled, signature-locked variant of
 * Harmony Recovery. Not TWRP-derived: it reuses the Harmony Recovery C engine
 * (framebuffer UI, device profiles, the RSA package verifier, the signed ZIP
 * installer and the signed partition flasher) and adds an "install an OS over
 * the network" flow.
 *
 * It fetches a Harmony-signed EarthOS Mobile or Altura OS Mobile image for the
 * detected device, verifies that image against the embedded Harmony public key
 * BEFORE touching the filesystem, and only then installs or flashes it. A
 * download that is unsigned or signed by a foreign key is refused — the same
 * OEM-style lockdown as the on-disk recovery.
 *
 * This image is small enough to live on the erecovery_ramdisk partition and be
 * flashed there with Harmony Recovery's signed-flash path (see README) — the
 * recovery you reach when fastboot refuses erecovery_ramdisk.
 *
 * Status: compile-only. Never booted or flashed on a device.
 */
#include "devices.h"
#include "flash.h"
#include "framebuffer.h"
#include "input.h"
#include "net.h"
#include "online.h"
#include "package.h"
#include "ui.h"
#include "verify.h"

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define MANIFEST_PATH "/etc/harmony/online-manifest.conf"
#define DOWNLOAD_DEST "/tmp/harmony-online.pkg"

static void install_progress(float frac, const char *status, void *user) {
    ui_menu *m = user;
    ui_set_progress(m, frac);
    if (status && status[0]) ui_log(m, "%s", status);
    ui_draw(m);
}

/* Fetch (os, detected device), verify the Harmony signature, then install or
 * flash. The signature is checked here, up front, before any install attempt. */
static void do_online_install(ui_menu *m, const device_profile *dev,
                              const online_catalog *cat, const char *os) {
    const online_source *src = online_find(cat, os, dev->codename);
    if (!src) {
        ui_log(m, "No %s build listed for %s.", os, dev->model);
        ui_draw(m);
        return;
    }

    ui_log(m, "Bringing up network (USB tether / Wi-Fi)...");
    ui_draw(m);
    int nrc = net_bring_up(NULL, NULL);
    if (nrc == NET_UNAVAILABLE) {
        ui_log(m, "Network unavailable (offline build / no tools).");
        ui_draw(m);
        return;
    }
    if (nrc != NET_OK) {
        ui_log(m, "No network link. Connect USB tether or Wi-Fi and retry.");
        ui_draw(m);
        return;
    }

    ui_log(m, "Downloading %s for %s...", os, dev->model);
    ui_set_progress(m, 0.f);
    ui_draw(m);
    if (net_download(src->url, DOWNLOAD_DEST) != NET_OK) {
        ui_set_progress(m, -1.f);
        ui_log(m, "Download failed.");
        ui_draw(m);
        return;
    }

    /* Signature gate — before install, before flash, before anything. */
    ui_log(m, "Verifying Harmony signature...");
    ui_draw(m);
    uint64_t payload_len = 0;
    int vrc = harmony_verify_file(DOWNLOAD_DEST, &payload_len);
    if (vrc != HARMONY_VERIFY_OK) {
        ui_set_progress(m, -1.f);
        if (vrc == HARMONY_VERIFY_NO_SIGNATURE)
            ui_log(m, "Refused: download is not Harmony-signed.");
        else if (vrc == HARMONY_VERIFY_BAD_SIGNATURE)
            ui_log(m, "Refused: signature does not match the Harmony key.");
        else
            ui_log(m, "Refused: could not read the download.");
        ui_draw(m);
        unlink(DOWNLOAD_DEST);
        return;
    }
    ui_log(m, "Signature OK (%llu bytes). Installing %s...",
           (unsigned long long)payload_len, os);
    ui_draw(m);

    int rc;
    if (src->kind == ONLINE_FLASH_IMAGE) {
        rc = flash_signed_image(DOWNLOAD_DEST, src->label);
        ui_set_progress(m, -1.f);
        if (rc == FLASH_OK)
            ui_log(m, "Flashed %s to %s.", os, src->label);
        else if (rc == FLASH_BAD_SIGNATURE)
            ui_log(m, "Refused: image is not Harmony-signed.");
        else if (rc == FLASH_NOT_ALLOWED)
            ui_log(m, "Refused: %s is not a flashable partition.", src->label);
        else
            ui_log(m, "Flash failed.");
    } else {
        package_ctx ctx = {install_progress, m};
        rc = package_install(DOWNLOAD_DEST, &ctx);
        ui_set_progress(m, -1.f);
        if (rc == PACKAGE_ERR_UNSIGNED)
            ui_log(m, "Refused: not a Harmony-signed package.");
        else if (rc == PACKAGE_ERR_BAD_SIGNATURE)
            ui_log(m, "Refused: signature does not match the Harmony key.");
        else if (rc == 0)
            ui_log(m, "%s installed over the network.", os);
        else
            ui_log(m, "Install failed (code %d).", rc);
    }
    ui_draw(m);
    unlink(DOWNLOAD_DEST);
}

int main(void) {
    const device_profile *dev = device_detect();

    online_catalog cat;
    online_load(MANIFEST_PATH, &cat);
    if (cat.count == 0) online_load(NULL, &cat); /* built-in fallback */

    /* Build the menu: one entry per ROM target, then Reboot / Power off. */
    const rom_target *roms = rom_targets();
    const char *items[UI_MAX_ITEMS];
    int n = 0;
    for (int i = 0; roms[i].name && n < UI_MAX_ITEMS - 2; i++)
        items[n++] = roms[i].name;
    int reboot_idx = n;
    items[n++] = "Reboot system now";
    int power_idx = n;
    items[n++] = "Power off";

    framebuffer fb;
    if (fb_open(&fb) != 0) {
        fprintf(stderr,
                "harmony-inetrec: no framebuffer, running headless (device %s, "
                "%d OS sources, net %s)\n",
                dev->model, cat.count,
                net_offline() ? "offline" : "available");
        /* Headless fallback keeps the binary runnable off-device for CI. */
        return 0;
    }

    input_dev in;
    input_open(&in, fb.width, fb.height);

    ui_menu m;
    ui_init(&m, &fb, &in, "Harmony Internet Recovery");
    ui_set_items(&m, items, n);
    ui_set_status(&m, dev->model);
    ui_log(&m, "Harmony Internet Recovery. Device: %s.", dev->model);
    ui_log(&m, "Pick an OS to download and install over the network.");
    ui_log(&m, "Only Harmony-signed images are installed.");

    for (;;) {
        int choice = ui_run(&m);
        if (choice < 0 || choice == power_idx) {
            ui_log(&m, "Powering off...");
            ui_draw(&m);
            sync();
            if (system("poweroff") != 0) ui_log(&m, "poweroff command failed");
            break;
        } else if (choice == reboot_idx) {
            ui_log(&m, "Rebooting...");
            ui_draw(&m);
            sync();
            if (system("reboot") != 0) ui_log(&m, "reboot command failed");
            break;
        } else if (choice >= 0 && choice < reboot_idx) {
            do_online_install(&m, dev, &cat, items[choice]);
        }
    }

    input_close(&in);
    fb_close(&fb);
    return 0;
}
