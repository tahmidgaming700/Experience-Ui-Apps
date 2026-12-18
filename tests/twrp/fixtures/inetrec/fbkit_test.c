/* PC test of twrp/inetrec/apps/fbkit (tests/twrp/test_inetrec.py builds and runs it).
 * Fake devices only: a plain file as the framebuffer and recorded evdev streams. */
#undef _POSIX_C_SOURCE
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <linux/input.h>

#include "fbkit.h"

static struct fbkit k;

static void ev(int dev, int type, int code, int value) { fbkit_feed(&k, dev, type, code, value); }

static struct fbkit_event next(void)
{
	struct fbkit_event e;
	memset(&e, 0, sizeof(e));
	if (k.q_len > 0) {
		e = k.q[k.q_head];
		k.q_head = (k.q_head + 1) % FBKIT_QUEUE;
		k.q_len--;
	}
	return e;
}

static void expect(enum fbkit_event_type t, int x, int y)
{
	struct fbkit_event e = next();
	if (e.type != t || (t != FBKIT_EV_QUIT && t != FBKIT_EV_KEY && (e.x != x || e.y != y))) {
		fprintf(stderr, "want %d %d,%d got %d %d,%d\n", t, x, y, e.type, e.x, e.y);
		exit(1);
	}
}

static void reset(int proto, int minx, int maxx, int miny, int maxy)
{
	int s;
	memset(&k, 0, sizeof(k));
	k.xres = 1080;
	k.yres = 2340;
	k.n_in = 1;
	k.in[0].proto = proto;
	k.in[0].minx = minx;
	k.in[0].maxx = maxx;
	k.in[0].miny = miny;
	k.in[0].maxy = maxy;
	k.in[0].primary_slot = -1;
	for (s = 0; s < 16; s++)
		k.in[0].slot_id[s] = -1;
}

int main(int argc, char **argv)
{
	int fds[8];
	struct fb_var_screeninfo v;

	/* fd lists from rapp-run */
	assert(fbkit_parse_fds("3,4,5", fds, 8) == 3 && fds[0] == 3 && fds[2] == 5);
	assert(fbkit_parse_fds("", fds, 8) == 0);
	assert(fbkit_parse_fds("3,,4", fds, 8) == -1);
	assert(fbkit_parse_fds("3;rm", fds, 8) == -1);
	assert(fbkit_parse_fds("99999", fds, 8) == -1);
	assert(fbkit_parse_fds("1,2,3", fds, 2) == -1);

	/* pixel formats: never guess */
	memset(&v, 0, sizeof(v));
	v.bits_per_pixel = 32;
	v.green.offset = 8;
	v.green.length = 8;
	v.red.offset = 16;
	assert(fbkit_format_of(&v) == FBKIT_FMT_XRGB8888);
	v.red.offset = 0;
	v.blue.offset = 16;
	assert(fbkit_format_of(&v) == FBKIT_FMT_XBGR8888);
	v.bits_per_pixel = 24;
	assert(fbkit_format_of(&v) == 0);

	/* multi-touch type B, panel range = screen range */
	reset(3, 0, 1079, 0, 2339);
	ev(0, EV_ABS, ABS_MT_SLOT, 0);
	ev(0, EV_ABS, ABS_MT_TRACKING_ID, 7);
	ev(0, EV_ABS, ABS_MT_POSITION_X, 100);
	ev(0, EV_ABS, ABS_MT_POSITION_Y, 200);
	ev(0, EV_KEY, BTN_TOUCH, 1);
	ev(0, EV_SYN, SYN_REPORT, 0);
	expect(FBKIT_EV_TOUCH_DOWN, 100, 200);
	ev(0, EV_ABS, ABS_MT_POSITION_Y, 260);
	ev(0, EV_SYN, SYN_REPORT, 0);
	expect(FBKIT_EV_TOUCH_MOVE, 100, 260);
	/* a second finger does not move the pointer */
	ev(0, EV_ABS, ABS_MT_SLOT, 1);
	ev(0, EV_ABS, ABS_MT_TRACKING_ID, 8);
	ev(0, EV_ABS, ABS_MT_POSITION_X, 900);
	ev(0, EV_ABS, ABS_MT_POSITION_Y, 900);
	ev(0, EV_SYN, SYN_REPORT, 0);
	assert(k.q_len == 0);
	ev(0, EV_ABS, ABS_MT_SLOT, 1);
	ev(0, EV_ABS, ABS_MT_TRACKING_ID, -1);
	ev(0, EV_ABS, ABS_MT_SLOT, 0);
	ev(0, EV_ABS, ABS_MT_TRACKING_ID, -1);
	ev(0, EV_KEY, BTN_TOUCH, 0);
	ev(0, EV_SYN, SYN_REPORT, 0);
	expect(FBKIT_EV_TOUCH_UP, 100, 260);

	/* panel coordinates twice the screen's: scaled */
	reset(3, 0, 2159, 0, 4679);
	ev(0, EV_ABS, ABS_MT_SLOT, 0);
	ev(0, EV_ABS, ABS_MT_TRACKING_ID, 1);
	ev(0, EV_ABS, ABS_MT_POSITION_X, 2158);
	ev(0, EV_ABS, ABS_MT_POSITION_Y, 1000);
	ev(0, EV_SYN, SYN_REPORT, 0);
	expect(FBKIT_EV_TOUCH_DOWN, 1079, 500);
	/* events lost by the kernel: the contact ends, nothing sticks */
	ev(0, EV_SYN, SYN_DROPPED, 0);
	ev(0, EV_SYN, SYN_REPORT, 0);
	expect(FBKIT_EV_TOUCH_UP, 1079, 500);

	/* multi-touch type A */
	reset(2, 0, 1079, 0, 2339);
	ev(0, EV_ABS, ABS_MT_POSITION_X, 50);
	ev(0, EV_ABS, ABS_MT_POSITION_Y, 60);
	ev(0, EV_SYN, SYN_MT_REPORT, 0);
	ev(0, EV_ABS, ABS_MT_POSITION_X, 500);
	ev(0, EV_ABS, ABS_MT_POSITION_Y, 600);
	ev(0, EV_SYN, SYN_MT_REPORT, 0);
	ev(0, EV_SYN, SYN_REPORT, 0);
	expect(FBKIT_EV_TOUCH_DOWN, 50, 60);
	ev(0, EV_SYN, SYN_MT_REPORT, 0);
	ev(0, EV_SYN, SYN_REPORT, 0);
	expect(FBKIT_EV_TOUCH_UP, 50, 60);

	/* single touch */
	reset(1, 0, 1079, 0, 2339);
	ev(0, EV_ABS, ABS_X, 10);
	ev(0, EV_ABS, ABS_Y, 20);
	ev(0, EV_KEY, BTN_TOUCH, 1);
	ev(0, EV_SYN, SYN_REPORT, 0);
	expect(FBKIT_EV_TOUCH_DOWN, 10, 20);
	ev(0, EV_KEY, BTN_TOUCH, 0);
	ev(0, EV_SYN, SYN_REPORT, 0);
	expect(FBKIT_EV_TOUCH_UP, 10, 20);

	/* keys: Power quits, volume is a key, auto-repeat is ignored */
	ev(0, EV_KEY, KEY_VOLUMEDOWN, 1);
	ev(0, EV_KEY, KEY_VOLUMEDOWN, 2);
	ev(0, EV_KEY, KEY_VOLUMEDOWN, 0);
	ev(0, EV_KEY, KEY_POWER, 1);
	expect(FBKIT_EV_KEY, 0, 0);
	expect(FBKIT_EV_KEY, 0, 0);
	expect(FBKIT_EV_QUIT, 0, 0);
	assert(k.q_len == 0);

	/* the queue keeps the newest events when it overflows */
	{
		int i;
		reset(3, 0, 1079, 0, 2339);
		for (i = 0; i < FBKIT_QUEUE + 10; i++)
			ev(0, EV_KEY, KEY_VOLUMEUP, i & 1);
		assert(k.q_len == FBKIT_QUEUE);
	}

	/* a plain file as the screen: what is shown lands in it, nothing else changes */
	if (argc == 2) {
		uint8_t frame[64 * 32 * 4];
		uint8_t back[64 * 32 * 4];
		int fd, i;
		struct fbkit_event e;
		setenv("FBKIT_FB", argv[1], 1);
		unsetenv("RAPP_FB_FD");
		unsetenv("RAPP_INPUT_FDS");
		unsetenv("FBKIT_INPUT");
		unsetenv("FBKIT_FAKE_GEOMETRY");
		assert(fbkit_open(&k) == -1 && strstr(k.error, "FBKIT_FAKE_GEOMETRY"));
		fbkit_close(&k);
		setenv("FBKIT_FAKE_GEOMETRY", "64x32", 1);
		assert(fbkit_open(&k) == 0);
		assert(k.xres == 64 && k.yres == 32 && k.format == FBKIT_FMT_XBGR8888 && k.n_in == 0);
		for (i = 0; i < (int)sizeof(frame); i++)
			frame[i] = (uint8_t)i;
		fbkit_show(&k, frame, 64 * 4, 4, 8);
		assert(fbkit_next_event(&k, &e, 0) == 0);
		fbkit_close(&k);
		fd = open(argv[1], O_RDONLY);
		assert(read(fd, back, sizeof(back)) == (ssize_t)sizeof(back));
		close(fd);
		for (i = 0; i < (int)sizeof(back); i++) {
			int row = i / (64 * 4);
			assert(back[i] == ((row >= 4 && row < 8) ? frame[i] : 0));
		}
	}
	puts("ok");
	return 0;
}
