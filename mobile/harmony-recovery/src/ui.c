/* Harmony Recovery UI — Material 3 Expressive, rendered on a raw framebuffer.
 *
 * Header: large title + a status chip. Body: a scrolling column of rounded
 * M3 cards with simulated elevation; the selected item is a filled primary-
 * container pill. Footer: a tonal action area with a rounded progress track
 * and the recent log. Shapes and colors follow theme.h.
 */
#include "ui.h"

#include <stdarg.h>
#include <stdio.h>
#include <string.h>

void ui_init(ui_menu *m, framebuffer *fb, input_dev *in, const char *title) {
    memset(m, 0, sizeof *m);
    m->fb = fb;
    m->in = in;
    m->title = title;
    m->status = NULL;
    m->selected = 0;
    m->progress = -1.f;
}

void ui_set_items(ui_menu *m, const char **items, int count) {
    if (count > UI_MAX_ITEMS) count = UI_MAX_ITEMS;
    for (int i = 0; i < count; i++) m->items[i] = items[i];
    m->item_count = count;
    if (m->selected >= count) m->selected = count - 1;
    if (m->selected < 0) m->selected = 0;
}

void ui_set_status(ui_menu *m, const char *status) { m->status = status; }

void ui_log(ui_menu *m, const char *fmt, ...) {
    if (m->log_count >= UI_MAX_LOG) {
        memmove(m->log[0], m->log[1], sizeof m->log[0] * (UI_MAX_LOG - 1));
        m->log_count = UI_MAX_LOG - 1;
    }
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(m->log[m->log_count], sizeof m->log[0], fmt, ap);
    va_end(ap);
    m->log_count++;
}

void ui_set_progress(ui_menu *m, float fraction) { m->progress = fraction; }

int ui_hit(ui_menu *m, int x, int y) {
    for (int i = 0; i < m->item_count; i++) {
        int iy = m->item_y + i * (m->item_h + m->item_gap);
        if (x >= m->item_x && x < m->item_x + m->item_w && y >= iy &&
            y < iy + m->item_h)
            return i;
    }
    return -1;
}

/* A filled, fully-rounded status chip in the header (M3 Expressive). */
static void draw_status_chip(framebuffer *fb, int x, int y, const char *text) {
    if (!text || !text[0]) return;
    int pad = 14;
    int w = fb_text_width(text, 1) + pad * 2;
    int h = 30;
    fb_rounded_rect(fb, x, y, w, h, h / 2, M3_SECONDARY_CONTAINER);
    fb_text(fb, x + pad, y + h / 2 - 8, text, M3_ON_SECONDARY_CONTAINER);
}

void ui_draw(ui_menu *m) {
    framebuffer *fb = m->fb;
    int pad = fb->width / 16;
    if (pad < 20) pad = 20;

    /* Base surface. */
    fb_clear(fb, M3_SURFACE);

    /* Header: large title + status chip, on a slightly raised container. */
    int header_h = 96;
    fb_rect(fb, 0, 0, fb->width, header_h, M3_SURFACE_CONTAINER_LOW);
    fb_text_scaled(fb, pad, 24, "Harmony Recovery", M3_PRIMARY, 2);
    if (m->title) fb_text(fb, pad, 24 + 36, m->title, M3_ON_SURFACE_VARIANT);
    if (m->status) {
        int chip_w = fb_text_width(m->status, 1) + 28;
        draw_status_chip(fb, fb->width - pad - chip_w, 28, m->status);
    }

    /* Body cards. */
    m->item_x = pad;
    m->item_y = header_h + 24;
    m->item_w = fb->width - pad * 2;
    m->item_h = 64;
    m->item_gap = 14;

    for (int i = 0; i < m->item_count; i++) {
        int iy = m->item_y + i * (m->item_h + m->item_gap);
        int selected = (i == m->selected);
        int radius = selected ? m->item_h / 2 /* pill */ : M3_CORNER_MEDIUM;
        if (selected) m3_elevation(fb, m->item_x, iy, m->item_w, m->item_h,
                                   radius, 2);
        fb_color bg = selected ? M3_PRIMARY_CONTAINER : M3_SURFACE_CONTAINER_HIGH;
        fb_color fg = selected ? M3_ON_PRIMARY_CONTAINER : M3_ON_SURFACE;
        fb_rounded_rect(fb, m->item_x, iy, m->item_w, m->item_h, radius, bg);
        /* leading accent dot for the selected item */
        if (selected)
            fb_rounded_rect(fb, m->item_x + 18, iy + m->item_h / 2 - 5, 10, 10,
                            5, M3_PRIMARY);
        int tx = m->item_x + (selected ? 42 : 24);
        fb_text(fb, tx, iy + m->item_h / 2 - 8, m->items[i], fg);
    }

    /* Footer action area: tonal panel with progress + log. */
    int footer_h = 150;
    int fy = fb->height - footer_h;
    fb_rect(fb, 0, fy, fb->width, footer_h, M3_SURFACE_CONTAINER);

    if (m->progress >= 0.f) {
        int by = fy + 18;
        int bw = fb->width - pad * 2;
        int bh = 14;
        fb_rounded_rect(fb, pad, by, bw, bh, bh / 2, M3_SURFACE_CONTAINER_HIGHEST);
        float p = m->progress > 1 ? 1 : m->progress;
        int fwid = (int)(bw * p);
        if (fwid > bh)
            fb_rounded_rect(fb, pad, by, fwid, bh, bh / 2, M3_PRIMARY);
    }

    int ly = fy + (m->progress >= 0.f ? 48 : 18);
    int first = m->log_count > 5 ? m->log_count - 5 : 0;
    for (int i = first; i < m->log_count; i++) {
        fb_text(fb, pad, ly, m->log[i], M3_ON_SURFACE_VARIANT);
        ly += 20;
    }

    fb_flip(fb);
}

int ui_run(ui_menu *m) {
    ui_draw(m);
    touch_event ev;
    for (;;) {
        int r = input_poll(m->in, &ev, -1);
        if (r <= 0) continue;
        switch (ev.kind) {
            case TOUCH_KEY_UP:
                m->selected = (m->selected - 1 + m->item_count) % m->item_count;
                ui_draw(m);
                break;
            case TOUCH_KEY_DOWN:
                m->selected = (m->selected + 1) % m->item_count;
                ui_draw(m);
                break;
            case TOUCH_KEY_SELECT:
                return m->selected;
            case TOUCH_KEY_BACK:
                return -1;
            case TOUCH_DOWN: {
                int hit = ui_hit(m, ev.x, ev.y);
                if (hit >= 0) {
                    m->selected = hit;
                    ui_draw(m);
                }
                break;
            }
            case TOUCH_UP: {
                int hit = ui_hit(m, ev.x, ev.y);
                if (hit >= 0 && hit == m->selected) return hit;
                break;
            }
            default:
                break;
        }
    }
}
