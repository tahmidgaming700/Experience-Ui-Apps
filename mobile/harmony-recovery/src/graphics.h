#ifndef HARMONY_GRAPHICS_H
#define HARMONY_GRAPHICS_H

#include <stdint.h>

typedef struct {
    uint8_t r, g, b, a;
} hr_color_t;

#define HR_COLOR(r, g, b) ((hr_color_t){(r), (g), (b), 255})

#define COLOR_BG        HR_COLOR(0x12, 0x12, 0x12)
#define COLOR_CARD       HR_COLOR(0x1E, 0x1E, 0x2A)
#define COLOR_ACCENT     HR_COLOR(0x00, 0x7D, 0xFF)
#define COLOR_WHITE      HR_COLOR(0xFF, 0xFF, 0xFF)
#define COLOR_GRAY       HR_COLOR(0x88, 0x88, 0x98)
#define COLOR_RED        HR_COLOR(0xE0, 0x40, 0x40)
#define COLOR_GREEN      HR_COLOR(0x00, 0xC8, 0x50)
#define COLOR_ORANGE     HR_COLOR(0xF0, 0xA0, 0x00)
#define COLOR_STATUSBAR  HR_COLOR(0x0A, 0x0A, 0x0A)
#define COLOR_DIVIDER    HR_COLOR(0x30, 0x30, 0x40)
#define COLOR_SELECTED   HR_COLOR(0x00, 0x50, 0xB0)
#define COLOR_PRESSED    HR_COLOR(0x00, 0x3A, 0x80)
#define COLOR_TRANS      ((hr_color_t){0, 0, 0, 0})

int  fb_init(void);
void fb_close(void);
int  fb_width(void);
int  fb_height(void);

void fb_clear(hr_color_t color);
void fb_fill_rect(int x, int y, int w, int h, hr_color_t color);
void fb_fill_rounded_rect(int x, int y, int w, int h, int radius, hr_color_t color);
void fb_draw_hline(int x, int y, int w, hr_color_t color);

void fb_draw_char(int x, int y, char c, hr_color_t color, int scale);
void fb_draw_text(int x, int y, const char *text, hr_color_t color, int scale);
int  fb_text_width(const char *text, int scale);

void fb_draw_progress(int x, int y, int w, int h, int percent,
                      hr_color_t fg, hr_color_t bg);
void fb_draw_button(int x, int y, int w, int h, const char *text,
                    hr_color_t color, int pressed);

void fb_flip(void);

#endif
