/* SPDX-License-Identifier: MIT
 *
 * fbkit: the small screen + touch layer of the Internet Recovery "Recovery Apps" (JKM-LX2,
 * unofficial; twrp/inetrec/apps). Used by the libnsfb "linux" surface (NetSurf) and fbprobe.
 *
 * Screen: the Linux framebuffer that TWRP draws on. fbkit never changes the mode (xres, yres,
 * bits per pixel); at most it moves yoffset between the two halves of a double-buffered
 * framebuffer, exactly like TWRP's own flip, and it puts the saved var info back on close.
 * TWRP's runapp action (patches/0004) also restores the var info it saved before the app
 * started, so a crashed or killed app cannot leave the screen in a state TWRP does not expect.
 *
 * Input: evdev touch screens (multi-touch protocol A or B, or single-touch ABS_X/ABS_Y) and
 * keys. Power (KEY_POWER) pressed = FBKIT_EV_QUIT. No EVIOCGRAB unless FBKIT_GRAB=1.
 *
 * Where the devices come from:
 *   RAPP_FB_FD=<n>, RAPP_INPUT_FDS=<n>,<n>...  file descriptors opened by rapp-run (as root,
 *                                              before it dropped privileges): the normal case;
 *   FBKIT_FB=<path>, FBKIT_INPUT=<path>,...    paths (PC tests and fbprobe run by hand).
 * A regular file or FIFO is a fake device for tests: FBKIT_FAKE_GEOMETRY=WxH (32 bpp, bytes
 * R,G,B,X) gives the screen size; fake input is multi-touch protocol B in screen coordinates.
 * FBKIT_REFRESH=auto|flip|pan|copy: how a frame is shown (auto: flip when the framebuffer has
 * room for two screens, else copy + FBIOPAN_DISPLAY).
 */
#ifndef FBKIT_H
#define FBKIT_H 1

#include <stddef.h>
#include <stdint.h>
#include <linux/fb.h>

#define FBKIT_MAX_INPUT 8
#define FBKIT_QUEUE 64

enum fbkit_format {
	FBKIT_FMT_XRGB8888 = 1, /* uint32 0xXXRRGGBB: bytes B,G,R,X (red.offset 16) */
	FBKIT_FMT_XBGR8888 = 2, /* uint32 0xXXBBGGRR: bytes R,G,B,X (red.offset 0) */
	FBKIT_FMT_RGB565 = 3
};

enum fbkit_refresh { FBKIT_REFRESH_COPY = 0, FBKIT_REFRESH_PAN = 1, FBKIT_REFRESH_FLIP = 2 };

enum fbkit_event_type {
	FBKIT_EV_NONE = 0,
	FBKIT_EV_TOUCH_DOWN,   /* x, y */
	FBKIT_EV_TOUCH_MOVE,   /* x, y */
	FBKIT_EV_TOUCH_UP,     /* x, y (last position) */
	FBKIT_EV_KEY,          /* code (linux KEY_*), value 1 down / 0 up */
	FBKIT_EV_QUIT          /* Power pressed */
};

struct fbkit_event {
	enum fbkit_event_type type;
	int x, y;
	int code, value;
};

struct fbkit_input {
	int fd;
	int proto;            /* 0 none, 1 single touch, 2 MT type A, 3 MT type B */
	int has_keys;
	int minx, maxx, miny, maxy;
	/* type B */
	int slot, primary_slot;
	int slot_id[16], slot_x[16], slot_y[16];
	/* type A / single */
	int frame_x, frame_y, frame_contacts, frame_has_pos, btn_touch;
	int cur_x, cur_y;
};

struct fbkit {
	int fb_fd;
	int is_file;
	uint8_t *map;
	size_t map_len;
	int xres, yres, bpp, line_length;
	enum fbkit_format format;
	enum fbkit_refresh refresh;
	struct fb_var_screeninfo var, saved;
	int have_saved, pan_failed;
	unsigned shown;        /* flip mode: buffer on screen (0 or 1) */

	struct fbkit_input in[FBKIT_MAX_INPUT];
	int n_in;
	int down, x, y;        /* touch state seen by the app */
	struct fbkit_event q[FBKIT_QUEUE];
	int q_head, q_len;
	char error[160];
};

/* 0 ok, -1 error (k->error says why). */
int fbkit_open(struct fbkit *k);
/* Shows the frame: src is the whole screen (xres x yres, k->format, src_stride bytes per row);
 * only rows y0..y1-1 changed (whole frame is copied in flip mode). */
void fbkit_show(struct fbkit *k, const uint8_t *src, int src_stride, int y0, int y1);
/* 1 = event in *ev, 0 = timeout, -1 = error. timeout_ms < 0 waits. */
int fbkit_next_event(struct fbkit *k, struct fbkit_event *ev, int timeout_ms);
/* Puts the saved var info back (best effort) and closes everything. */
void fbkit_close(struct fbkit *k);

/* Exposed for tests: feed one evdev event of input device i into the touch state machine. */
void fbkit_feed(struct fbkit *k, int i, int type, int code, int value);
/* Parses "3,4,5" (at most max numbers >= 0). -> count, or -1 on a bad list. */
int fbkit_parse_fds(const char *s, int *out, int max);
/* Format of a framebuffer from its var info; 0 if not supported. */
enum fbkit_format fbkit_format_of(const struct fb_var_screeninfo *v);

#endif
