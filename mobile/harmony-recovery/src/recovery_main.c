#include "graphics.h"
#include "touch.h"
#include "partition.h"
#include "installer.h"
#include "adb_sideload.h"
#include "backup.h"

#include <dirent.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

#define STATUSBAR_H    40
#define MENU_ITEM_H    64
#define MENU_PAD       16
#define MENU_RADIUS    14
#define BUTTON_H       52
#define MAX_LOG_LINES  200
#define MAX_FILES      256
#define FILE_NAME_LEN  256

typedef enum {
    SCREEN_MAIN,
    SCREEN_INSTALL,
    SCREEN_FILE_BROWSER,
    SCREEN_WIPE,
    SCREEN_BACKUP,
    SCREEN_RESTORE,
    SCREEN_SIDELOAD,
    SCREEN_MOUNT,
    SCREEN_REBOOT,
    SCREEN_CONFIRM,
    SCREEN_LOG
} screen_t;

static screen_t current_screen = SCREEN_MAIN;
static char log_lines[MAX_LOG_LINES][256];
static int log_count;
static int log_scroll;
static int progress_pct = -1;
static char progress_msg[256] = "";

static partition_list_t partitions;
static char file_list[MAX_FILES][FILE_NAME_LEN];
static int file_count;
static char browser_dir[512] = "/sdcard";
static char selected_file[512];

static char confirm_title[128];
static char confirm_detail[256];
static int confirm_action;

static int battery_pct(void) {
    const char *paths[] = {
        "/sys/class/power_supply/battery/capacity",
        "/sys/class/power_supply/Battery/capacity",
        NULL
    };
    for (int i = 0; paths[i]; i++) {
        FILE *fp = fopen(paths[i], "r");
        if (!fp) continue;
        int pct = -1;
        if (fscanf(fp, "%d", &pct) == 1) { fclose(fp); return pct; }
        fclose(fp);
    }
    return -1;
}

static void get_time_str(char *buf, size_t len) {
    time_t now = time(NULL);
    struct tm *tm = localtime(&now);
    snprintf(buf, len, "%02d:%02d", tm->tm_hour, tm->tm_min);
}

static void add_log(const char *msg) {
    if (!msg) return;
    if (log_count < MAX_LOG_LINES) {
        snprintf(log_lines[log_count], 256, "%s", msg);
        log_count++;
    } else {
        for (int i = 1; i < MAX_LOG_LINES; i++)
            memcpy(log_lines[i - 1], log_lines[i], 256);
        snprintf(log_lines[MAX_LOG_LINES - 1], 256, "%s", msg);
    }
}

static void draw_statusbar(void) {
    int w = fb_width();
    fb_fill_rect(0, 0, w, STATUSBAR_H, COLOR_STATUSBAR);

    fb_draw_text(MENU_PAD, 12, "Harmony Recovery", COLOR_ACCENT, 1);

    char time_str[16];
    get_time_str(time_str, sizeof(time_str));
    int tw = fb_text_width(time_str, 1);
    fb_draw_text(w / 2 - tw / 2, 12, time_str, COLOR_WHITE, 1);

    int batt = battery_pct();
    if (batt >= 0) {
        char batt_str[16];
        snprintf(batt_str, sizeof(batt_str), "%d%%", batt);
        int bw = fb_text_width(batt_str, 1);
        hr_color_t bc = batt < 20 ? COLOR_RED : (batt < 50 ? COLOR_ORANGE : COLOR_GREEN);
        fb_draw_text(w - bw - MENU_PAD, 12, batt_str, bc, 1);
    }

    fb_draw_hline(0, STATUSBAR_H - 1, w, COLOR_DIVIDER);
}

static void draw_title(const char *title) {
    fb_draw_text(MENU_PAD, STATUSBAR_H + 12, title, COLOR_WHITE, 2);
}

static int draw_menu_item(int idx, const char *text, const char *detail, int selected) {
    int w = fb_width();
    int y = STATUSBAR_H + 56 + idx * (MENU_ITEM_H + 8);

    hr_color_t bg = selected ? COLOR_SELECTED : COLOR_CARD;
    fb_fill_rounded_rect(MENU_PAD, y, w - 2 * MENU_PAD, MENU_ITEM_H, MENU_RADIUS, bg);

    fb_draw_text(MENU_PAD + 20, y + 14, text, COLOR_WHITE, 1);
    if (detail)
        fb_draw_text(MENU_PAD + 20, y + 36, detail, COLOR_GRAY, 1);

    int arrow_x = w - MENU_PAD - 24;
    fb_draw_text(arrow_x, y + 20, ">", COLOR_GRAY, 1);

    return y;
}

static int hit_menu_item(int touch_y, int count) {
    for (int i = 0; i < count; i++) {
        int y = STATUSBAR_H + 56 + i * (MENU_ITEM_H + 8);
        if (touch_y >= y && touch_y < y + MENU_ITEM_H)
            return i;
    }
    return -1;
}

static void draw_bottom_button(const char *text, hr_color_t color) {
    int w = fb_width();
    int h = fb_height();
    fb_draw_button(MENU_PAD, h - BUTTON_H - MENU_PAD,
                   w - 2 * MENU_PAD, BUTTON_H, text, color, 0);
}

static int hit_bottom_button(int touch_y) {
    int h = fb_height();
    return touch_y >= h - BUTTON_H - MENU_PAD && touch_y < h - MENU_PAD;
}

static void draw_progress_bar(void) {
    if (progress_pct < 0) return;
    int w = fb_width();
    int h = fb_height();
    int bar_y = h - BUTTON_H - MENU_PAD - 40;
    fb_draw_progress(MENU_PAD, bar_y, w - 2 * MENU_PAD, 16,
                     progress_pct, COLOR_ACCENT, COLOR_CARD);
    if (progress_msg[0])
        fb_draw_text(MENU_PAD, bar_y - 22, progress_msg, COLOR_GRAY, 1);
}

static void progress_cb(int pct, const char *msg) {
    if (pct >= 0) progress_pct = pct;
    if (msg) {
        snprintf(progress_msg, sizeof(progress_msg), "%s", msg);
        add_log(msg);
    }
}

static void scan_directory(const char *dir) {
    file_count = 0;

    if (strcmp(dir, "/") != 0) {
        snprintf(file_list[file_count++], FILE_NAME_LEN, "..");
    }

    DIR *d = opendir(dir);
    if (!d) {
        add_log("Cannot open directory");
        return;
    }

    struct dirent *ent;
    while ((ent = readdir(d)) != NULL && file_count < MAX_FILES) {
        if (ent->d_name[0] == '.') continue;

        char fullpath[768];
        snprintf(fullpath, sizeof(fullpath), "%s/%s", dir, ent->d_name);
        struct stat st;
        if (stat(fullpath, &st) != 0) continue;

        if (S_ISDIR(st.st_mode)) {
            snprintf(file_list[file_count++], FILE_NAME_LEN, "%s/", ent->d_name);
        } else {
            size_t nlen = strlen(ent->d_name);
            if (nlen > 4 && strcmp(ent->d_name + nlen - 4, ".zip") == 0)
                snprintf(file_list[file_count++], FILE_NAME_LEN, "%s", ent->d_name);
        }
    }
    closedir(d);
}

static void draw_main_screen(void) {
    fb_clear(COLOR_BG);
    draw_statusbar();
    draw_title("Harmony Recovery");

    draw_menu_item(0, "Install ZIP",    "Flash a ZIP from storage",     0);
    draw_menu_item(1, "Wipe",           "Data, cache, dalvik-cache",    0);
    draw_menu_item(2, "Backup",         "Save partition images",        0);
    draw_menu_item(3, "Restore",        "Restore from backup",          0);
    draw_menu_item(4, "ADB Sideload",   "Receive ZIP over USB",         0);
    draw_menu_item(5, "Mount",          "Mount/unmount partitions",     0);
    draw_menu_item(6, "Reboot",         "System, recovery, bootloader", 0);

    draw_bottom_button("View Log", COLOR_CARD);
    fb_flip();
}

static void draw_wipe_screen(void) {
    fb_clear(COLOR_BG);
    draw_statusbar();
    draw_title("Wipe");

    draw_menu_item(0, "Wipe Data / Factory Reset", "Formats /data", 0);
    draw_menu_item(1, "Wipe Cache",                "Formats /cache", 0);
    draw_menu_item(2, "Wipe Dalvik Cache",         "Clears dalvik-cache", 0);

    draw_bottom_button("Back", COLOR_CARD);
    fb_flip();
}

static void draw_reboot_screen(void) {
    fb_clear(COLOR_BG);
    draw_statusbar();
    draw_title("Reboot");

    draw_menu_item(0, "Reboot System",     "Boot to Android", 0);
    draw_menu_item(1, "Reboot Recovery",   "Restart recovery", 0);
    draw_menu_item(2, "Reboot Bootloader", "Enter fastboot mode", 0);
    draw_menu_item(3, "Power Off",         "Shut down the device", 0);

    draw_bottom_button("Back", COLOR_CARD);
    fb_flip();
}

static void draw_file_browser(void) {
    fb_clear(COLOR_BG);
    draw_statusbar();

    char title[128];
    snprintf(title, sizeof(title), "Select ZIP: %s", browser_dir);
    int tw = fb_text_width(title, 1);
    int w = fb_width();
    if (tw > w - 2 * MENU_PAD) {
        const char *short_dir = browser_dir + strlen(browser_dir) - 30;
        snprintf(title, sizeof(title), "...%s", short_dir);
    }
    fb_draw_text(MENU_PAD, STATUSBAR_H + 8, title, COLOR_ACCENT, 1);

    int y = STATUSBAR_H + 36;
    int max_visible = (fb_height() - y - BUTTON_H - MENU_PAD - 16) / 28;

    for (int i = 0; i < file_count && i < max_visible; i++) {
        int is_dir = (file_list[i][strlen(file_list[i]) - 1] == '/' ||
                      strcmp(file_list[i], "..") == 0);
        hr_color_t color = is_dir ? COLOR_ACCENT : COLOR_WHITE;
        fb_draw_text(MENU_PAD + 8, y + i * 28, file_list[i], color, 1);
    }

    draw_bottom_button("Back", COLOR_CARD);
    fb_flip();
}

static void draw_confirm_screen(void) {
    fb_clear(COLOR_BG);
    draw_statusbar();
    draw_title(confirm_title);

    int w = fb_width();
    int cy = fb_height() / 2 - 60;
    fb_fill_rounded_rect(MENU_PAD, cy, w - 2 * MENU_PAD, 120, MENU_RADIUS, COLOR_CARD);
    fb_draw_text(MENU_PAD + 20, cy + 20, confirm_detail, COLOR_WHITE, 1);
    fb_draw_text(MENU_PAD + 20, cy + 60, "This cannot be undone!", COLOR_RED, 1);

    int btn_w = (w - 3 * MENU_PAD) / 2;
    int btn_y = cy + 140;
    fb_draw_button(MENU_PAD, btn_y, btn_w, BUTTON_H, "Cancel", COLOR_CARD, 0);
    fb_draw_button(MENU_PAD + btn_w + MENU_PAD, btn_y, btn_w, BUTTON_H,
                   "Confirm", COLOR_RED, 0);

    fb_flip();
}

static void draw_sideload_screen(void) {
    fb_clear(COLOR_BG);
    draw_statusbar();
    draw_title("ADB Sideload");

    int w = fb_width();
    int cy = fb_height() / 2 - 80;
    fb_fill_rounded_rect(MENU_PAD, cy, w - 2 * MENU_PAD, 160, MENU_RADIUS, COLOR_CARD);
    fb_draw_text(MENU_PAD + 20, cy + 20, "Waiting for connection...", COLOR_ACCENT, 1);
    fb_draw_text(MENU_PAD + 20, cy + 50, "On your PC, run:", COLOR_WHITE, 1);
    fb_draw_text(MENU_PAD + 20, cy + 80, "  adb sideload <file.zip>", COLOR_GREEN, 1);
    fb_draw_text(MENU_PAD + 20, cy + 120, "Timeout: 5 minutes", COLOR_GRAY, 1);

    draw_progress_bar();
    draw_bottom_button("Cancel", COLOR_RED);
    fb_flip();
}

static void draw_backup_screen(void) {
    fb_clear(COLOR_BG);
    draw_statusbar();
    draw_title("Backup");

    draw_menu_item(0, "Backup Boot",     "boot partition",     0);
    draw_menu_item(1, "Backup Recovery",  "recovery partition", 0);
    draw_menu_item(2, "Backup System",    "system partition",   0);

    draw_progress_bar();
    draw_bottom_button("Back", COLOR_CARD);
    fb_flip();
}

static void draw_restore_screen(void) {
    fb_clear(COLOR_BG);
    draw_statusbar();
    draw_title("Restore");

    char names[32][128];
    int count = backup_list_available(BACKUP_DIR, names, 32);

    if (count == 0) {
        fb_draw_text(MENU_PAD, STATUSBAR_H + 80, "No backups found in", COLOR_GRAY, 1);
        fb_draw_text(MENU_PAD, STATUSBAR_H + 100, BACKUP_DIR, COLOR_ACCENT, 1);
    } else {
        int y = STATUSBAR_H + 56;
        for (int i = 0; i < count && i < 8; i++) {
            fb_fill_rounded_rect(MENU_PAD, y, fb_width() - 2 * MENU_PAD,
                                 36, 8, COLOR_CARD);
            fb_draw_text(MENU_PAD + 12, y + 10, names[i], COLOR_WHITE, 1);
            y += 44;
        }
    }

    draw_progress_bar();
    draw_bottom_button("Back", COLOR_CARD);
    fb_flip();
}

static void draw_mount_screen(void) {
    fb_clear(COLOR_BG);
    draw_statusbar();
    draw_title("Mount");

    int y = STATUSBAR_H + 56;
    int shown = 0;
    for (int i = 0; i < partitions.count && shown < 8; i++) {
        partition_t *p = &partitions.parts[i];
        if (p->name[0] == '\0') continue;

        char detail[256];
        if (p->mounted)
            snprintf(detail, sizeof(detail), "Mounted: %s (%s)", p->mount_point, p->fs_type);
        else
            snprintf(detail, sizeof(detail), "Not mounted (%s)", p->device);

        hr_color_t bg = p->mounted ? COLOR_SELECTED : COLOR_CARD;
        fb_fill_rounded_rect(MENU_PAD, y, fb_width() - 2 * MENU_PAD,
                             MENU_ITEM_H, MENU_RADIUS, bg);
        fb_draw_text(MENU_PAD + 20, y + 14, p->name, COLOR_WHITE, 1);
        fb_draw_text(MENU_PAD + 20, y + 36, detail, COLOR_GRAY, 1);
        y += MENU_ITEM_H + 8;
        shown++;
    }

    draw_bottom_button("Back", COLOR_CARD);
    fb_flip();
}

static void draw_log_screen(void) {
    fb_clear(COLOR_BG);
    draw_statusbar();
    draw_title("System Log");

    int y = STATUSBAR_H + 56;
    int h = fb_height();
    int max_lines = (h - y - BUTTON_H - MENU_PAD - 16) / 18;
    int start = log_count - max_lines - log_scroll;
    if (start < 0) start = 0;

    for (int i = start; i < log_count && (y + (i - start) * 18) < h - BUTTON_H - 32; i++) {
        fb_draw_text(MENU_PAD, y + (i - start) * 18, log_lines[i], COLOR_GREEN, 1);
    }

    draw_bottom_button("Back", COLOR_CARD);
    fb_flip();
}

static void handle_main_touch(int item) {
    switch (item) {
    case 0:
        scan_directory(browser_dir);
        current_screen = SCREEN_FILE_BROWSER;
        break;
    case 1: current_screen = SCREEN_WIPE; break;
    case 2: current_screen = SCREEN_BACKUP; break;
    case 3: current_screen = SCREEN_RESTORE; break;
    case 4: current_screen = SCREEN_SIDELOAD; break;
    case 5: current_screen = SCREEN_MOUNT; break;
    case 6: current_screen = SCREEN_REBOOT; break;
    }
}

static void handle_wipe_touch(int item) {
    switch (item) {
    case 0:
        snprintf(confirm_title, sizeof(confirm_title), "Wipe Data");
        snprintf(confirm_detail, sizeof(confirm_detail), "Format /data (factory reset)?");
        confirm_action = 1;
        current_screen = SCREEN_CONFIRM;
        break;
    case 1:
        snprintf(confirm_title, sizeof(confirm_title), "Wipe Cache");
        snprintf(confirm_detail, sizeof(confirm_detail), "Format /cache partition?");
        confirm_action = 2;
        current_screen = SCREEN_CONFIRM;
        break;
    case 2:
        add_log("Wiping dalvik-cache...");
        part_wipe_dalvik();
        add_log("Dalvik cache wiped.");
        break;
    }
}

static void handle_confirm_touch(int tx) {
    int w = fb_width();
    int btn_w = (w - 3 * MENU_PAD) / 2;

    if (tx < MENU_PAD + btn_w) {
        current_screen = SCREEN_MAIN;
        return;
    }

    if (tx > MENU_PAD + btn_w + MENU_PAD) {
        switch (confirm_action) {
        case 1:
            add_log("Wiping data...");
            if (part_wipe_data(&partitions) == 0)
                add_log("Data wiped successfully.");
            else
                add_log("Data wipe failed!");
            break;
        case 2:
            add_log("Wiping cache...");
            if (part_wipe_cache(&partitions) == 0)
                add_log("Cache wiped successfully.");
            else
                add_log("Cache wipe failed!");
            break;
        }
        current_screen = SCREEN_MAIN;
    }
}

static void handle_reboot_touch(int item) {
    switch (item) {
    case 0:
        add_log("Rebooting system...");
        sync();
        reboot(0x01234567);  /* RB_AUTOBOOT */
        break;
    case 1:
        add_log("Rebooting to recovery...");
        sync();
        syscall(SYS_reboot, 0xfee1dead, 0x28121969, 0xA1B2C3D4, "recovery");
        break;
    case 2:
        add_log("Rebooting to bootloader...");
        sync();
        syscall(SYS_reboot, 0xfee1dead, 0x28121969, 0xA1B2C3D4, "bootloader");
        break;
    case 3:
        add_log("Powering off...");
        sync();
        reboot(0x4321fedc);  /* RB_POWER_OFF */
        break;
    }
}

static void handle_browser_touch(int touch_y) {
    int y_start = STATUSBAR_H + 36;
    int idx = (touch_y - y_start) / 28;
    if (idx < 0 || idx >= file_count) return;

    if (strcmp(file_list[idx], "..") == 0) {
        char *slash = strrchr(browser_dir, '/');
        if (slash && slash != browser_dir) *slash = '\0';
        else snprintf(browser_dir, sizeof(browser_dir), "/");
        scan_directory(browser_dir);
        return;
    }

    size_t flen = strlen(file_list[idx]);
    if (flen > 0 && file_list[idx][flen - 1] == '/') {
        file_list[idx][flen - 1] = '\0';
        char new_dir[512];
        snprintf(new_dir, sizeof(new_dir), "%s/%s", browser_dir, file_list[idx]);
        snprintf(browser_dir, sizeof(browser_dir), "%s", new_dir);
        scan_directory(browser_dir);
        return;
    }

    snprintf(selected_file, sizeof(selected_file), "%s/%s",
             browser_dir, file_list[idx]);
    add_log("Installing: ");
    add_log(selected_file);
    progress_pct = 0;
    install_zip(selected_file, progress_cb);
    progress_pct = -1;
    current_screen = SCREEN_MAIN;
}

static void handle_backup_touch(int item) {
    const char *names[] = {"boot", "recovery", "system"};
    if (item < 0 || item > 2) return;

    const char *dev = part_find_device(&partitions, names[item]);
    if (!dev) {
        char msg[128];
        snprintf(msg, sizeof(msg), "Partition '%s' not found", names[item]);
        add_log(msg);
        return;
    }

    progress_pct = 0;
    backup_partition(dev, names[item], BACKUP_DIR, progress_cb);
    progress_pct = -1;
}

int main(int argc, char **argv) {
    (void)argc;
    (void)argv;

    add_log("Harmony Recovery starting...");

    if (fb_init() != 0) {
        fprintf(stderr, "Failed to initialize framebuffer\n");
        return 1;
    }

    int sw = fb_width();
    int sh = fb_height();
    add_log("Framebuffer initialized");

    char res_msg[64];
    snprintf(res_msg, sizeof(res_msg), "Display: %dx%d", sw, sh);
    add_log(res_msg);

    if (touch_init(sw, sh) != 0) {
        add_log("No touch device, using keys only");
    } else {
        add_log("Touch input ready");
    }

    part_scan(&partitions);
    char part_msg[64];
    snprintf(part_msg, sizeof(part_msg), "Found %d partitions", partitions.count);
    add_log(part_msg);

    add_log("Ready.");

    for (;;) {
        switch (current_screen) {
        case SCREEN_MAIN:         draw_main_screen();     break;
        case SCREEN_WIPE:         draw_wipe_screen();     break;
        case SCREEN_REBOOT:       draw_reboot_screen();   break;
        case SCREEN_FILE_BROWSER: draw_file_browser();    break;
        case SCREEN_CONFIRM:      draw_confirm_screen();  break;
        case SCREEN_SIDELOAD:     draw_sideload_screen(); break;
        case SCREEN_BACKUP:       draw_backup_screen();   break;
        case SCREEN_RESTORE:      draw_restore_screen();  break;
        case SCREEN_MOUNT:        draw_mount_screen();    break;
        case SCREEN_LOG:          draw_log_screen();      break;
        default:                  draw_main_screen();     break;
        case SCREEN_INSTALL:      draw_main_screen();     break;
        }

        touch_event_t ev = touch_poll(100);
        if (ev.action != TOUCH_UP) continue;

        int tx = ev.x, ty = ev.y;

        if (hit_bottom_button(ty)) {
            if (current_screen == SCREEN_MAIN) {
                current_screen = SCREEN_LOG;
            } else if (current_screen == SCREEN_SIDELOAD) {
                stop_sideload();
                current_screen = SCREEN_MAIN;
            } else {
                current_screen = SCREEN_MAIN;
            }
            continue;
        }

        switch (current_screen) {
        case SCREEN_MAIN: {
            int item = hit_menu_item(ty, 7);
            if (item >= 0) handle_main_touch(item);
            break;
        }
        case SCREEN_WIPE: {
            int item = hit_menu_item(ty, 3);
            if (item >= 0) handle_wipe_touch(item);
            break;
        }
        case SCREEN_REBOOT: {
            int item = hit_menu_item(ty, 4);
            if (item >= 0) handle_reboot_touch(item);
            break;
        }
        case SCREEN_FILE_BROWSER:
            handle_browser_touch(ty);
            break;
        case SCREEN_CONFIRM:
            handle_confirm_touch(tx);
            break;
        case SCREEN_SIDELOAD:
            break;
        case SCREEN_BACKUP: {
            int item = hit_menu_item(ty, 3);
            if (item >= 0) handle_backup_touch(item);
            break;
        }
        default:
            break;
        }
    }

    touch_close();
    fb_close();
    return 0;
}
