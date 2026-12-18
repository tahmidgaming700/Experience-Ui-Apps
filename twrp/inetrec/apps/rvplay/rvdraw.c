/* SPDX-License-Identifier: MIT
 *
 * rvdraw: drawing for rvplay. See rvdraw.h. Unofficial; not tested on a phone.
 */
#include <math.h>
#include <string.h>

#include "rvdraw.h"

static inline uint32_t mix(uint32_t d, uint32_t c, int a)
{
	uint32_t rb, g;
	if (a >= 255)
		return c;
	if (a <= 0)
		return d;
	rb = ((((c & 0xff00ffu) * (uint32_t)a) + ((d & 0xff00ffu) * (uint32_t)(255 - a))) >> 8) & 0xff00ffu;
	g = ((((c & 0x00ff00u) * (uint32_t)a) + ((d & 0x00ff00u) * (uint32_t)(255 - a))) >> 8) & 0x00ff00u;
	return rb | g;
}

static inline void plot(struct rvsurf *s, int x, int y, uint32_t c, int a)
{
	if (x < 0 || y < 0 || x >= s->w || y >= s->h || a <= 0)
		return;
	s->px[(size_t)y * (size_t)s->w + (size_t)x] = mix(s->px[(size_t)y * (size_t)s->w + (size_t)x], c, a);
}

static int clip(const struct rvsurf *s, int *x, int *y, int *w, int *h)
{
	if (*x < 0) {
		*w += *x;
		*x = 0;
	}
	if (*y < 0) {
		*h += *y;
		*y = 0;
	}
	if (*x + *w > s->w)
		*w = s->w - *x;
	if (*y + *h > s->h)
		*h = s->h - *y;
	return *w > 0 && *h > 0;
}

void rv_fill(struct rvsurf *s, int x, int y, int w, int h, uint32_t c)
{
	int i, j;
	if (!clip(s, &x, &y, &w, &h))
		return;
	for (j = y; j < y + h; j++) {
		uint32_t *p = s->px + (size_t)j * (size_t)s->w + (size_t)x;
		for (i = 0; i < w; i++)
			p[i] = c;
	}
}

void rv_shade(struct rvsurf *s, int x, int y, int w, int h, uint32_t c, int alpha)
{
	int i, j;
	if (!clip(s, &x, &y, &w, &h))
		return;
	for (j = y; j < y + h; j++) {
		uint32_t *p = s->px + (size_t)j * (size_t)s->w + (size_t)x;
		for (i = 0; i < w; i++)
			p[i] = mix(p[i], c, alpha);
	}
}

static int cover(double d)
{
	/* d: signed distance outside the shape (pixels); soft edge one pixel wide */
	double v = 0.5 - d;
	if (v <= 0)
		return 0;
	if (v >= 1)
		return 255;
	return (int)(v * 255.0 + 0.5);
}

void rv_round_rect(struct rvsurf *s, int x, int y, int w, int h, int r, uint32_t c, int alpha)
{
	int i, j;
	if (r * 2 > w)
		r = w / 2;
	if (r * 2 > h)
		r = h / 2;
	for (j = y; j < y + h; j++) {
		if (j < 0 || j >= s->h)
			continue;
		for (i = x; i < x + w; i++) {
			double px = i + 0.5, py = j + 0.5, cx, cy, d;
			int a;
			if (i < 0 || i >= s->w)
				continue;
			cx = px < x + r ? x + r : (px > x + w - r ? x + w - r : px);
			cy = py < y + r ? y + r : (py > y + h - r ? y + h - r : py);
			if (cx == px && cy == py) {
				a = alpha;
			} else {
				d = sqrt((px - cx) * (px - cx) + (py - cy) * (py - cy)) - r;
				a = cover(d) * alpha / 255;
			}
			plot(s, i, j, c, a);
		}
	}
}

void rv_circle(struct rvsurf *s, int cx, int cy, int r, uint32_t c, int alpha)
{
	rv_round_rect(s, cx - r, cy - r, 2 * r, 2 * r, r, c, alpha);
}

void rv_ring(struct rvsurf *s, int cx, int cy, int r, int width, uint32_t c, int alpha)
{
	int i, j;
	for (j = cy - r - 1; j <= cy + r + 1; j++)
		for (i = cx - r - 1; i <= cx + r + 1; i++) {
			double d = sqrt((i + 0.5 - cx) * (i + 0.5 - cx) + (j + 0.5 - cy) * (j + 0.5 - cy));
			double out = d - r, in = (r - width) - d;
			int a = cover(out > in ? out : in);
			plot(s, i, j, c, a * alpha / 255);
		}
}

void rv_line(struct rvsurf *s, int x0, int y0, int x1, int y1, int width, uint32_t c, int alpha)
{
	double dx = x1 - x0, dy = y1 - y0, len2 = dx * dx + dy * dy, hw = width / 2.0;
	int minx = (x0 < x1 ? x0 : x1) - width, maxx = (x0 > x1 ? x0 : x1) + width;
	int miny = (y0 < y1 ? y0 : y1) - width, maxy = (y0 > y1 ? y0 : y1) + width;
	int i, j;
	for (j = miny; j <= maxy; j++)
		for (i = minx; i <= maxx; i++) {
			double px = i + 0.5 - x0, py = j + 0.5 - y0, t = len2 > 0 ? (px * dx + py * dy) / len2 : 0, ex, ey;
			if (t < 0)
				t = 0;
			if (t > 1)
				t = 1;
			ex = px - t * dx;
			ey = py - t * dy;
			plot(s, i, j, c, cover(sqrt(ex * ex + ey * ey) - hw) * alpha / 255);
		}
}

void rv_poly(struct rvsurf *s, const int *pts, int n, uint32_t c, int alpha)
{
	int minx = pts[0], maxx = pts[0], miny = pts[1], maxy = pts[1], i, j, k;
	double area = 0, sign;
	if (n < 3 || n > 8)
		return;
	for (k = 0; k < n; k++) {
		int x = pts[2 * k], y = pts[2 * k + 1], x2 = pts[2 * ((k + 1) % n)], y2 = pts[2 * ((k + 1) % n) + 1];
		if (x < minx)
			minx = x;
		if (x > maxx)
			maxx = x;
		if (y < miny)
			miny = y;
		if (y > maxy)
			maxy = y;
		area += (double)x * y2 - (double)x2 * y;
	}
	sign = area >= 0 ? 1.0 : -1.0;
	for (j = miny - 1; j <= maxy + 1; j++)
		for (i = minx - 1; i <= maxx + 1; i++) {
			double px = i + 0.5, py = j + 0.5, worst = -1e9;
			for (k = 0; k < n; k++) {
				double ax = pts[2 * k], ay = pts[2 * k + 1];
				double bx = pts[2 * ((k + 1) % n)], by = pts[2 * ((k + 1) % n) + 1];
				double ex = bx - ax, ey = by - ay, l = sqrt(ex * ex + ey * ey), d;
				if (l == 0)
					continue;
				/* distance outside this edge (positive = outside) */
				d = -sign * (ex * (py - ay) - ey * (px - ax)) / l;
				if (d > worst)
					worst = d;
			}
			plot(s, i, j, c, cover(worst) * alpha / 255);
		}
}

/* UTF-8 -> glyph index (0..96), advancing *t */
static int next_glyph(const char **t)
{
	const unsigned char *p = (const unsigned char *)*t;
	unsigned long cp;
	int n = 0;
	if (*p < 0x80) {
		cp = *p;
		n = 1;
	} else if ((*p & 0xe0) == 0xc0 && (p[1] & 0xc0) == 0x80) {
		cp = ((unsigned long)(*p & 0x1f) << 6) | (p[1] & 0x3f);
		n = 2;
	} else if ((*p & 0xf0) == 0xe0 && (p[1] & 0xc0) == 0x80 && (p[2] & 0xc0) == 0x80) {
		cp = ((unsigned long)(*p & 0x0f) << 12) | ((unsigned long)(p[1] & 0x3f) << 6) | (p[2] & 0x3f);
		n = 3;
	} else {
		cp = '?';
		n = 1;
		while ((p[n] & 0xc0) == 0x80)
			n++;
	}
	*t += n;
	if (cp >= 32 && cp <= 126)
		return (int)cp - 32;
	if (cp == 0x2026)
		return 95;
	if (cp == 0xb7)
		return 96;
	return '?' - 32;
}

int rv_text_width(const struct rvfont *f, const char *t)
{
	int w = 0;
	while (*t)
		w += f->g[next_glyph(&t)].adv;
	return w;
}

static void glyph(struct rvsurf *s, const struct rvfont *f, int gi, int x, int y, uint32_t c)
{
	const struct rvglyph *g = &f->g[gi];
	const unsigned char *b = f->px + g->off;
	int i, j;
	for (j = 0; j < g->h; j++)
		for (i = 0; i < g->w; i++)
			plot(s, x + g->left + i, y - g->top + j, c, b[j * g->w + i]);
}

int rv_text(struct rvsurf *s, const struct rvfont *f, int x, int y, const char *t, uint32_t c, int max_w)
{
	int x0 = x, ell = f->g[95].adv;
	const char *p = t;
	if (max_w > 0 && rv_text_width(f, t) > max_w) {
		/* as many characters as fit before the ellipsis */
		while (*p) {
			const char *q = p;
			int gi = next_glyph(&q);
			if (x - x0 + f->g[gi].adv + ell > max_w)
				break;
			glyph(s, f, gi, x, y, c);
			x += f->g[gi].adv;
			p = q;
		}
		glyph(s, f, 95, x, y, c);
		return x - x0 + ell;
	}
	while (*p) {
		int gi = next_glyph(&p);
		glyph(s, f, gi, x, y, c);
		x += f->g[gi].adv;
	}
	return x - x0;
}

int rv_text_c(struct rvsurf *s, const struct rvfont *f, int cx, int y, const char *t, uint32_t c, int max_w)
{
	int w = rv_text_width(f, t);
	if (max_w > 0 && w > max_w)
		w = max_w;
	return rv_text(s, f, cx - w / 2, y, t, c, max_w);
}

void rv_convert(const struct rvsurf *s, uint8_t *dst, int dst_stride, int fmt, int y0, int y1)
{
	int x, y;
	if (y0 < 0)
		y0 = 0;
	if (y1 > s->h)
		y1 = s->h;
	for (y = y0; y < y1; y++) {
		const uint32_t *p = s->px + (size_t)y * (size_t)s->w;
		uint8_t *d = dst + (size_t)y * (size_t)dst_stride;
		switch (fmt) {
		case RV_FMT_XRGB8888: /* bytes B,G,R,X = the surface on a little-endian CPU */
			for (x = 0; x < s->w; x++) {
				d[4 * x] = (uint8_t)p[x];
				d[4 * x + 1] = (uint8_t)(p[x] >> 8);
				d[4 * x + 2] = (uint8_t)(p[x] >> 16);
				d[4 * x + 3] = 0xff;
			}
			break;
		case RV_FMT_XBGR8888: /* bytes R,G,B,X */
			for (x = 0; x < s->w; x++) {
				d[4 * x] = (uint8_t)(p[x] >> 16);
				d[4 * x + 1] = (uint8_t)(p[x] >> 8);
				d[4 * x + 2] = (uint8_t)p[x];
				d[4 * x + 3] = 0xff;
			}
			break;
		default: /* RGB565 */
			for (x = 0; x < s->w; x++) {
				uint32_t v = p[x];
				uint16_t o = (uint16_t)(((v >> 8) & 0xf800) | ((v >> 5) & 0x07e0) | ((v >> 3) & 0x001f));
				d[2 * x] = (uint8_t)o;
				d[2 * x + 1] = (uint8_t)(o >> 8);
			}
			break;
		}
	}
}
