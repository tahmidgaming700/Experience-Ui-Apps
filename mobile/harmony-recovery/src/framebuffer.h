#ifndef HARMONY_FRAMEBUFFER_H
#define HARMONY_FRAMEBUFFER_H

#include <stdint.h>

/* 32-bit ARGB colour. Alpha is ignored by the framebuffer but kept so the
 * UI layer can describe translucent overlays before compositing. */
typedef uint32_t fb_color;

#define RGB(r, g, b) ((fb_color)(0xff000000u | ((r) << 16) | ((g) << 8) | (b)))

typedef struct {
    int fd;
    int width;
    int height;
    int stride;        /* bytes per row of the mapped device */
    int bpp;           /* bits per pixel reported by the device */
    uint32_t *back;    /* off-screen buffer we draw into */
    uint8_t *mem;      /* mmapped device memory */
    long mem_size;
} framebuffer;

/* Open /dev/graphics/fb0 (falling back to /dev/fb0) and allocate the back
 * buffer. Returns 0 on success. */
int fb_open(framebuffer *fb);
void fb_close(framebuffer *fb);

void fb_clear(framebuffer *fb, fb_color c);
void fb_pixel(framebuffer *fb, int x, int y, fb_color c);
void fb_rect(framebuffer *fb, int x, int y, int w, int h, fb_color c);
void fb_rounded_rect(framebuffer *fb, int x, int y, int w, int h, int radius,
                     fb_color c);
void fb_vgradient(framebuffer *fb, int x, int y, int w, int h, fb_color top,
                  fb_color bottom);

/* 8x16 embedded font. fb_text returns the pixel width drawn. */
int fb_text(framebuffer *fb, int x, int y, const char *s, fb_color c);
int fb_text_scaled(framebuffer *fb, int x, int y, const char *s, fb_color c,
                   int scale);
int fb_text_width(const char *s, int scale);

/* Push the back buffer to the device. */
void fb_flip(framebuffer *fb);

#endif
