#include "ui.h"

#include <stdarg.h>
#include <stdio.h>
#include <string.h>

void ui_init(ui_menu *m, framebuffer *fb, input_dev *in, const char *title) {
    memset(m, 0, sizeof *m);
    m->fb = fb;
    m->in = in;
    m->title = title;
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

void ui_set_progress(ui_menu *m, float fraction) {
    m->progress = fraction;
}

int ui_hit(ui_menu *m, int x, int y) {
    for (int i = 0; i < m->item_count; i++) {
        int iy = m->item_y + i * (m->item_h + m->item_gap);
        if (x >= m->item_x && x < m->item_x + m->item_w && y >= iy &&
            y < iy + m->item_h)
            return i;
    }
    return -1;
}

void ui_draw(ui_menu *m) {
    framebuffer *fb = m->fb;
    fb_vgradient(fb, 0, 0, fb->width, fb->height, COL_BG_TOP, COL_BG_BOTTOM);

    int pad = fb->width / 16;
    int header_h = 72;
    fb_text_scaled(fb, pad, 28, "HARMONY RECOVERY", COL_TEXT, 2);
    if (m->title)
        fb_text(fb, pad, 28 + 20, m->title, COL_MUTED);

    m->item_x = pad;
    m->item_y = header_h + 24;
    m->item_w = fb->width - pad * 2;
    m->item_h = 56;
    m->item_gap = 12;

    for (int i = 0; i < m->item_count; i++) {
        int iy = m->item_y + i * (m->item_h + m->item_gap);
        fb_color bg = (i == m->selected) ? COL_CARD_SEL : COL_CARD;
        fb_color fg = COL_TEXT;
        fb_rounded_rect(fb, m->item_x, iy, m->item_w, m->item_h, 14, bg);
        fb_text(fb, m->item_x + 20, iy + m->item_h / 2 - 8, m->items[i], fg);
    }

    /* progress bar */
    if (m->progress >= 0.f) {
        int by = fb->height - 150;
        int bw = fb->width - pad * 2;
        fb_rounded_rect(fb, pad, by, bw, 14, 7, COL_CARD);
        int fwid = (int)(bw * (m->progress > 1 ? 1 : m->progress));
        if (fwid > 0)
            fb_rounded_rect(fb, pad, by, fwid, 14, 7, COL_ACCENT);
    }

    /* last few log lines at the bottom */
    int ly = fb->height - 120;
    int first = m->log_count > 6 ? m->log_count - 6 : 0;
    for (int i = first; i < m->log_count; i++) {
        fb_text(fb, pad, ly, m->log[i], COL_MUTED);
        ly += 18;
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
