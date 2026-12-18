/* SPDX-License-Identifier: MIT
 *
 * rvdraw: the small drawing layer of rvplay (Internet Recovery video player, JKM-LX2,
 * unofficial): filled and rounded rectangles, circles, lines and convex polygons with soft
 * edges, and text from the glyph bitmaps that rvfont-gen made at build time. Everything draws
 * into a plain 32-bit surface (0x00RRGGBB); rv_convert turns rows of it into the framebuffer's
 * pixel format.
 */
#ifndef RVDRAW_H
#define RVDRAW_H 1

#include <stdint.h>

struct rvsurf {
	uint32_t *px;          /* w * h pixels, 0x00RRGGBB, row after row */
	int w, h;
};

struct rvglyph {
	int off, w, h, left, top, adv;
};

struct rvfont {
	const unsigned char *px;
	const struct rvglyph *g;
	int ascent, descent, height;
};

/* the fonts of rvfont.h (generated): small, body, title */
extern const struct rvfont rvf_small, rvf_body, rvf_title;

#define RV_RGB(r, g, b) ((uint32_t)(((r) << 16) | ((g) << 8) | (b)))

void rv_fill(struct rvsurf *s, int x, int y, int w, int h, uint32_t c);
/* blends c over the area with alpha 0..255 */
void rv_shade(struct rvsurf *s, int x, int y, int w, int h, uint32_t c, int alpha);
void rv_round_rect(struct rvsurf *s, int x, int y, int w, int h, int r, uint32_t c, int alpha);
void rv_circle(struct rvsurf *s, int cx, int cy, int r, uint32_t c, int alpha);
void rv_ring(struct rvsurf *s, int cx, int cy, int r, int width, uint32_t c, int alpha);
void rv_line(struct rvsurf *s, int x0, int y0, int x1, int y1, int width, uint32_t c, int alpha);
/* convex polygon, points as x0,y0,x1,y1,... (n points, 3..8), either winding */
void rv_poly(struct rvsurf *s, const int *pts, int n, uint32_t c, int alpha);

/* UTF-8 text; unknown characters draw as '?'. Width in pixels. */
int rv_text_width(const struct rvfont *f, const char *t);
/* draws t with its baseline at y; when max_w > 0 the text is cut to fit and ends in an
 * ellipsis. Returns the width drawn. */
int rv_text(struct rvsurf *s, const struct rvfont *f, int x, int y, const char *t, uint32_t c, int max_w);
/* centred on cx */
int rv_text_c(struct rvsurf *s, const struct rvfont *f, int cx, int y, const char *t, uint32_t c, int max_w);

/* pixel formats of rv_convert (= enum fbkit_format) */
#define RV_FMT_XRGB8888 1
#define RV_FMT_XBGR8888 2
#define RV_FMT_RGB565 3
/* rows y0..y1-1 of s into dst (dst_stride bytes per row) in format fmt */
void rv_convert(const struct rvsurf *s, uint8_t *dst, int dst_stride, int fmt, int y0, int y1);

#endif
