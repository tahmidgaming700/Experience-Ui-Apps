#ifndef HARMONY_UI_H
#define HARMONY_UI_H

#include "framebuffer.h"
#include "input.h"
#include "theme.h"

#define UI_MAX_ITEMS 16
#define UI_MAX_LOG 128

/* Back-compat palette aliases mapped onto the Material 3 Expressive roles. */
#define COL_BG_TOP M3_SURFACE
#define COL_BG_BOTTOM M3_SURFACE_DIM
#define COL_CARD M3_SURFACE_CONTAINER_HIGH
#define COL_CARD_SEL M3_PRIMARY_CONTAINER
#define COL_TEXT M3_ON_SURFACE
#define COL_MUTED M3_ON_SURFACE_VARIANT
#define COL_ACCENT M3_PRIMARY
#define COL_OK M3_SUCCESS
#define COL_ERR M3_ERROR

typedef struct {
    framebuffer *fb;
    input_dev *in;
    const char *title;
    const char *status;    /* short status chip text in the header */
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
void ui_set_status(ui_menu *m, const char *status);
void ui_log(ui_menu *m, const char *fmt, ...);
void ui_set_progress(ui_menu *m, float fraction);
void ui_draw(ui_menu *m);

/* Run the menu loop until the user selects an item. Returns the item index, or
 * -1 if the user pressed back at the top level. */
int ui_run(ui_menu *m);

/* Hit-test a touch point against the drawn items; returns index or -1. */
int ui_hit(ui_menu *m, int x, int y);

#endif
