#include "framebuffer.h"
#include "font8x16.h"

#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>
#include <linux/fb.h>

static const char *FB_DEVICES[] = {"/dev/graphics/fb0", "/dev/fb0", NULL};

int fb_open(framebuffer *fb) {
    memset(fb, 0, sizeof *fb);
    fb->fd = -1;
    for (int i = 0; FB_DEVICES[i]; i++) {
        fb->fd = open(FB_DEVICES[i], O_RDWR);
        if (fb->fd >= 0) break;
    }
    if (fb->fd < 0) return -1;

    struct fb_var_screeninfo var;
    struct fb_fix_screeninfo fix;
    if (ioctl(fb->fd, FBIOGET_VSCREENINFO, &var) < 0 ||
        ioctl(fb->fd, FBIOGET_FSCREENINFO, &fix) < 0) {
        close(fb->fd);
        fb->fd = -1;
        return -1;
    }

    fb->width = (int)var.xres;
    fb->height = (int)var.yres;
    fb->bpp = (int)var.bits_per_pixel;
    fb->stride = (int)fix.line_length;
    fb->mem_size = (long)fix.smem_len;
    if (fb->mem_size <= 0)
        fb->mem_size = (long)fb->stride * fb->height;

    fb->mem = mmap(NULL, fb->mem_size, PROT_READ | PROT_WRITE, MAP_SHARED,
                   fb->fd, 0);
    if (fb->mem == MAP_FAILED) {
        close(fb->fd);
        fb->fd = -1;
        return -1;
    }

    fb->back = calloc((size_t)fb->width * fb->height, sizeof(uint32_t));
    if (!fb->back) {
        munmap(fb->mem, fb->mem_size);
        close(fb->fd);
        fb->fd = -1;
        return -1;
    }
    return 0;
}

void fb_close(framebuffer *fb) {
    if (fb->back) free(fb->back);
    if (fb->mem && fb->mem != MAP_FAILED) munmap(fb->mem, fb->mem_size);
    if (fb->fd >= 0) close(fb->fd);
    fb->back = NULL;
    fb->mem = NULL;
    fb->fd = -1;
}

void fb_pixel(framebuffer *fb, int x, int y, fb_color c) {
    if (x < 0 || y < 0 || x >= fb->width || y >= fb->height) return;
    fb->back[(size_t)y * fb->width + x] = c;
}

void fb_clear(framebuffer *fb, fb_color c) {
    size_t n = (size_t)fb->width * fb->height;
    for (size_t i = 0; i < n; i++) fb->back[i] = c;
}

void fb_rect(framebuffer *fb, int x, int y, int w, int h, fb_color c) {
    for (int j = 0; j < h; j++)
        for (int i = 0; i < w; i++) fb_pixel(fb, x + i, y + j, c);
}

void fb_rounded_rect(framebuffer *fb, int x, int y, int w, int h, int radius,
                     fb_color c) {
    if (radius * 2 > w) radius = w / 2;
    if (radius * 2 > h) radius = h / 2;
    for (int j = 0; j < h; j++) {
        int dy = 0;
        if (j < radius) dy = radius - 1 - j;
        else if (j >= h - radius) dy = j - (h - radius);
        int inset = 0;
        if (dy > 0) {
            int rr = radius * radius;
            while (inset < radius &&
                   (radius - 1 - inset) * (radius - 1 - inset) + dy * dy > rr)
                inset++;
        }
        for (int i = inset; i < w - inset; i++) fb_pixel(fb, x + i, y + j, c);
    }
}

void fb_vgradient(framebuffer *fb, int x, int y, int w, int h, fb_color top,
                  fb_color bottom) {
    int tr = (top >> 16) & 0xff, tg = (top >> 8) & 0xff, tb = top & 0xff;
    int br = (bottom >> 16) & 0xff, bg = (bottom >> 8) & 0xff, bb = bottom & 0xff;
    for (int j = 0; j < h; j++) {
        int num = (h <= 1) ? 0 : j;
        int den = (h <= 1) ? 1 : h - 1;
        int r = tr + (br - tr) * num / den;
        int g = tg + (bg - tg) * num / den;
        int b = tb + (bb - tb) * num / den;
        fb_color c = RGB(r, g, b);
        for (int i = 0; i < w; i++) fb_pixel(fb, x + i, y + j, c);
    }
}

static int draw_glyph(framebuffer *fb, int x, int y, char ch, fb_color c,
                      int scale) {
    unsigned char uc = (unsigned char)ch;
    if (uc < FONT_FIRST || uc > FONT_LAST) uc = '?';
    const uint8_t *g = font8x16[uc - FONT_FIRST];
    for (int row = 0; row < FONT_H; row++) {
        uint8_t bits = g[row];
        for (int col = 0; col < FONT_W; col++) {
            if (bits & (0x80 >> col)) {
                if (scale == 1) {
                    fb_pixel(fb, x + col, y + row, c);
                } else {
                    fb_rect(fb, x + col * scale, y + row * scale, scale, scale,
                            c);
                }
            }
        }
    }
    return FONT_W * scale;
}

int fb_text_scaled(framebuffer *fb, int x, int y, const char *s, fb_color c,
                   int scale) {
    if (scale < 1) scale = 1;
    int cx = x;
    for (const char *p = s; *p; p++) {
        cx += draw_glyph(fb, cx, y, *p, c, scale);
    }
    return cx - x;
}

int fb_text(framebuffer *fb, int x, int y, const char *s, fb_color c) {
    return fb_text_scaled(fb, x, y, s, c, 1);
}

int fb_text_width(const char *s, int scale) {
    if (scale < 1) scale = 1;
    return (int)strlen(s) * FONT_W * scale;
}

void fb_flip(framebuffer *fb) {
    if (fb->bpp == 32 && fb->stride == fb->width * 4) {
        memcpy(fb->mem, fb->back, (size_t)fb->width * fb->height * 4);
        return;
    }
    for (int y = 0; y < fb->height; y++) {
        uint8_t *row = fb->mem + (size_t)y * fb->stride;
        uint32_t *src = fb->back + (size_t)y * fb->width;
        if (fb->bpp == 32) {
            memcpy(row, src, (size_t)fb->width * 4);
        } else if (fb->bpp == 16) {
            uint16_t *dst = (uint16_t *)row;
            for (int x = 0; x < fb->width; x++) {
                uint32_t p = src[x];
                int r = (p >> 16) & 0xff, g = (p >> 8) & 0xff, b = p & 0xff;
                dst[x] = (uint16_t)(((r >> 3) << 11) | ((g >> 2) << 5) |
                                    (b >> 3));
            }
        }
    }
}
