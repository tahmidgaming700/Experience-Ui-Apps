/* SPDX-License-Identifier: MIT
 *
 * fbprobe: screen and touch check for the Internet Recovery "Recovery Apps" (JKM-LX2,
 * unofficial). Started like the browser (rapp-run fbprobe, as uid 10000). Draws colour bars
 * and a dot where the screen is touched, prints the framebuffer format and every touch/key
 * event on stdout (the engine keeps it in /tmp/inetrec/app.log), and ends on Power or after
 * 60 seconds. It answers "does fbkit's drawing reach the panel, and do touches arrive?" on a
 * real phone without starting the browser.
 */
/* POSIX.1-2008 (O_CLOEXEC, strtok_r), whatever the including build asks for */
#undef _POSIX_C_SOURCE
#define _POSIX_C_SOURCE 200809L
#ifndef _DEFAULT_SOURCE
#define _DEFAULT_SOURCE 1
#endif
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "fbkit.h"

static void put(const struct fbkit *k, uint8_t *buf, int x, int y, unsigned r, unsigned g, unsigned b)
{
	uint8_t *p;
	if (x < 0 || y < 0 || x >= k->xres || y >= k->yres)
		return;
	if (k->format == FBKIT_FMT_RGB565) {
		unsigned v = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3);
		p = buf + ((size_t)y * (size_t)k->xres + (size_t)x) * 2;
		p[0] = (uint8_t)(v & 0xff);
		p[1] = (uint8_t)(v >> 8);
		return;
	}
	p = buf + ((size_t)y * (size_t)k->xres + (size_t)x) * 4;
	if (k->format == FBKIT_FMT_XRGB8888) {
		p[0] = (uint8_t)b;
		p[1] = (uint8_t)g;
		p[2] = (uint8_t)r;
	} else {
		p[0] = (uint8_t)r;
		p[1] = (uint8_t)g;
		p[2] = (uint8_t)b;
	}
	p[3] = 0xff;
}

static void bars(const struct fbkit *k, uint8_t *buf)
{
	static const unsigned c[8][3] = { { 255, 255, 255 }, { 255, 255, 0 }, { 0, 255, 255 }, { 0, 255, 0 },
					  { 255, 0, 255 }, { 255, 0, 0 }, { 0, 0, 255 }, { 0, 0, 0 } };
	int x, y;
	for (y = 0; y < k->yres; y++)
		for (x = 0; x < k->xres; x++) {
			int i = x * 8 / k->xres;
			if (y > k->yres * 3 / 4) /* grey ramp */
				put(k, buf, x, y, (unsigned)(x * 255 / k->xres), (unsigned)(x * 255 / k->xres),
				    (unsigned)(x * 255 / k->xres));
			else
				put(k, buf, x, y, c[i][0], c[i][1], c[i][2]);
		}
}

static void dot(const struct fbkit *k, uint8_t *buf, int cx, int cy)
{
	int x, y;
	for (y = cy - 24; y <= cy + 24; y++)
		for (x = cx - 24; x <= cx + 24; x++)
			if ((x - cx) * (x - cx) + (y - cy) * (y - cy) <= 24 * 24)
				put(k, buf, x, y, 255, 64, 0);
}

int main(void)
{
	struct fbkit k;
	struct fbkit_event ev;
	uint8_t *buf;
	int stride, quit = 0;
	time_t end = time(NULL) + 60;

	if (fbkit_open(&k) != 0) {
		fprintf(stderr, "fbprobe: %s\n", k.error);
		return 1;
	}
	printf("fbprobe: %dx%d, %d bpp, line %d bytes, format %d, refresh %d, %d input device(s)\n",
	       k.xres, k.yres, k.bpp, k.line_length, (int)k.format, (int)k.refresh, k.n_in);
	stride = k.xres * k.bpp / 8;
	buf = calloc((size_t)k.yres, (size_t)stride);
	if (buf == NULL)
		return 1;
	bars(&k, buf);
	fbkit_show(&k, buf, stride, 0, k.yres);
	while (!quit && time(NULL) < end) {
		int r = fbkit_next_event(&k, &ev, 500);
		if (r <= 0)
			continue;
		switch (ev.type) {
		case FBKIT_EV_TOUCH_DOWN:
		case FBKIT_EV_TOUCH_MOVE:
			printf("touch %s %d %d\n", ev.type == FBKIT_EV_TOUCH_DOWN ? "down" : "move", ev.x, ev.y);
			dot(&k, buf, ev.x, ev.y);
			fbkit_show(&k, buf, stride, ev.y - 24, ev.y + 25);
			break;
		case FBKIT_EV_TOUCH_UP:
			printf("touch up %d %d\n", ev.x, ev.y);
			break;
		case FBKIT_EV_KEY:
			printf("key %d %d\n", ev.code, ev.value);
			break;
		case FBKIT_EV_QUIT:
			printf("power: quit\n");
			quit = 1;
			break;
		default:
			break;
		}
		fflush(stdout);
	}
	fbkit_close(&k);
	free(buf);
	return 0;
}
