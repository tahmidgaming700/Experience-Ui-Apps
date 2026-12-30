#ifndef HARMONY_UI_H
#define HARMONY_UI_H

#include "framebuffer.h"
#include "input.h"

#define UI_MAX_ITEMS 16
#define UI_MAX_LOG 128

/* Material-ish palette for the recovery. */
#define COL_BG_TOP RGB(0x10, 0x14, 0x22)
#define COL_BG_BOTTOM RGB(0x1b, 0x24, 0x3b)
#define COL_CARD RGB(0x23, 0x2e, 0x47)
#define COL_CARD_SEL RGB(0x2f, 0x6d, 0xf6)
#define COL_TEXT RGB(0xf2, 0xf4, 0xf9)
#define COL_MUTED RGB(0x9a, 0xa4, 0xbd)
#define COL_ACCENT RGB(0x5b, 0x9d, 0xff)
#define COL_OK RGB(0x3f, 0xd0, 0x7a)
#define COL_ERR RGB(0xff, 0x6b, 0x6b)

typedef struct {
    framebuffer *fb;
    input_dev *in;
    const char *title;
    const char *items[UI_MAX_ITEMS];
    int item_count;
    int selected;

    /* geometry computed on draw, used for touch hit-testing */
    int item_x, item_y, item_w, item_h, item_gap;

    char log[UI_MAX_LOG][80];
    int log_count;
    float progress;        /* <0 hides the bar */
} ui_menu;

void ui_init(ui_menu *m, framebuffer *fb, input_dev *in, const char *title);
void ui_set_items(ui_menu *m, const char **items, int count);
void ui_log(ui_menu *m, const char *fmt, ...);
void ui_set_progress(ui_menu *m, float fraction);
void ui_draw(ui_menu *m);

/* Run the menu loop until the user selects an item. Returns the item index, or
 * -1 if the user pressed back at the top level. */
int ui_run(ui_menu *m);

/* Hit-test a touch point against the drawn items; returns index or -1. */
int ui_hit(ui_menu *m, int x, int y);

#endif
