/* SPDX-License-Identifier: MIT
 *
 * fbkit: framebuffer + evdev touch layer for the Internet Recovery "Recovery Apps".
 * See fbkit.h. Unofficial; not tested on a phone.
 */
/* POSIX.1-2008 (O_CLOEXEC, strtok_r) whatever the including build asks for */
#undef _POSIX_C_SOURCE
#define _POSIX_C_SOURCE 200809L
#ifndef _DEFAULT_SOURCE
#define _DEFAULT_SOURCE 1
#endif
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <linux/input.h>

#include "fbkit.h"

#define BIT_WORDS(n) (((n) + 8 * sizeof(unsigned long) - 1) / (8 * sizeof(unsigned long)))
#define TEST_BIT(a, b) (((a)[(b) / (8 * sizeof(unsigned long))] >> ((b) % (8 * sizeof(unsigned long)))) & 1UL)

static void fail(struct fbkit *k, const char *what)
{
	snprintf(k->error, sizeof(k->error), "%s: %s", what, errno ? strerror(errno) : "invalid");
}

int fbkit_parse_fds(const char *s, int *out, int max)
{
	int n = 0;
	if (s == NULL || *s == '\0')
		return 0;
	while (*s) {
		long v = 0;
		int digits = 0;
		while (*s >= '0' && *s <= '9') {
			v = v * 10 + (*s - '0');
			if (v > 4096)
				return -1;
			s++;
			digits++;
		}
		if (digits == 0 || n >= max)
			return -1;
		out[n++] = (int)v;
		if (*s == ',')
			s++;
		else if (*s != '\0')
			return -1;
	}
	return n;
}

enum fbkit_format fbkit_format_of(const struct fb_var_screeninfo *v)
{
	if (v->bits_per_pixel == 32 && v->green.offset == 8 && v->green.length == 8) {
		if (v->red.offset == 16 && v->blue.offset == 0)
			return FBKIT_FMT_XRGB8888;
		if (v->red.offset == 0 && v->blue.offset == 16)
			return FBKIT_FMT_XBGR8888;
	}
	if (v->bits_per_pixel == 16 && v->red.offset == 11 && v->green.offset == 5 && v->blue.offset == 0)
		return FBKIT_FMT_RGB565;
	return (enum fbkit_format)0;
}

static int env_fd(const char *name)
{
	const char *s = getenv(name);
	int fd;
	if (s == NULL || fbkit_parse_fds(s, &fd, 1) != 1)
		return -1;
	return fd;
}

static int parse_geometry(const char *s, int *w, int *h)
{
	char *end;
	long a, b;
	if (s == NULL)
		return -1;
	a = strtol(s, &end, 10);
	if (*end != 'x')
		return -1;
	b = strtol(end + 1, &end, 10);
	if (*end != '\0' || a < 16 || b < 16 || a > 8192 || b > 8192)
		return -1;
	*w = (int)a;
	*h = (int)b;
	return 0;
}

static int open_screen(struct fbkit *k)
{
	struct stat st;
	struct fb_fix_screeninfo fix;
	const char *mode = getenv("FBKIT_REFRESH");
	int fd = env_fd("RAPP_FB_FD");

	if (fd < 0 && getenv("FBKIT_FB") != NULL)
		fd = open(getenv("FBKIT_FB"), O_RDWR | O_CLOEXEC);
	if (fd < 0) {
		fail(k, "no framebuffer (RAPP_FB_FD or FBKIT_FB)");
		return -1;
	}
	k->fb_fd = fd;
	if (fstat(fd, &st) != 0) {
		fail(k, "fstat framebuffer");
		return -1;
	}
	if (S_ISREG(st.st_mode)) {
		/* test double: a plain file holding one 32-bit R,G,B,X screen */
		int w, h;
		size_t need;
		if (parse_geometry(getenv("FBKIT_FAKE_GEOMETRY"), &w, &h) != 0) {
			errno = 0;
			fail(k, "a file framebuffer needs FBKIT_FAKE_GEOMETRY=WxH");
			return -1;
		}
		need = (size_t)w * (size_t)h * 4;
		if ((size_t)st.st_size < need && ftruncate(fd, (off_t)need) != 0) {
			fail(k, "size the fake framebuffer");
			return -1;
		}
		k->is_file = 1;
		k->xres = w;
		k->yres = h;
		k->bpp = 32;
		k->line_length = w * 4;
		k->format = FBKIT_FMT_XBGR8888;
		k->refresh = FBKIT_REFRESH_COPY;
		k->map_len = need;
	} else {
		if (ioctl(fd, FBIOGET_FSCREENINFO, &fix) != 0 || ioctl(fd, FBIOGET_VSCREENINFO, &k->var) != 0) {
			fail(k, "framebuffer info");
			return -1;
		}
		k->saved = k->var;
		k->have_saved = 1;
		k->xres = (int)k->var.xres;
		k->yres = (int)k->var.yres;
		k->bpp = (int)k->var.bits_per_pixel;
		k->line_length = (int)fix.line_length;
		k->format = fbkit_format_of(&k->var);
		if (k->format == 0) {
			errno = 0;
			fail(k, "framebuffer pixel format not supported");
			return -1;
		}
		if (k->line_length < k->xres * k->bpp / 8 || fix.smem_len == 0) {
			errno = 0;
			fail(k, "framebuffer geometry");
			return -1;
		}
		k->map_len = fix.smem_len;
		if ((size_t)k->line_length * (k->var.yoffset + k->var.yres) > k->map_len) {
			errno = 0;
			fail(k, "framebuffer offset outside its memory");
			return -1;
		}
		/* TWRP flips by moving yoffset between two screens (FBIOPUT_VSCREENINFO); do the
		 * same when there is room, else write the shown screen and ask the driver to pan */
		if (mode != NULL && strcmp(mode, "copy") == 0)
			k->refresh = FBKIT_REFRESH_COPY;
		else if (mode != NULL && strcmp(mode, "pan") == 0)
			k->refresh = FBKIT_REFRESH_PAN;
		else if ((size_t)k->line_length * k->var.yres * 2 <= k->map_len && k->var.yres_virtual >= 2 * k->var.yres
			 && (mode == NULL || strcmp(mode, "flip") == 0 || strcmp(mode, "auto") == 0))
			k->refresh = FBKIT_REFRESH_FLIP;
		else
			k->refresh = FBKIT_REFRESH_PAN;
		k->shown = (k->var.yoffset >= k->var.yres) ? 1 : 0;
	}
	k->map = mmap(NULL, k->map_len, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
	if (k->map == MAP_FAILED) {
		k->map = NULL;
		fail(k, "mmap framebuffer");
		return -1;
	}
	return 0;
}

static void probe_input(struct fbkit_input *in)
{
	unsigned long ev[BIT_WORDS(EV_MAX + 1)], abs[BIT_WORDS(ABS_MAX + 1)], key[BIT_WORDS(KEY_MAX + 1)];
	struct input_absinfo ax, ay;
	int i;

	memset(ev, 0, sizeof(ev));
	memset(abs, 0, sizeof(abs));
	memset(key, 0, sizeof(key));
	in->primary_slot = -1;
	for (i = 0; i < 16; i++)
		in->slot_id[i] = -1;
	if (ioctl(in->fd, EVIOCGBIT(0, sizeof(ev)), ev) < 0) {
		/* not an evdev node (test FIFO): multi-touch type B in screen coordinates */
		in->proto = 3;
		in->has_keys = 1;
		in->minx = in->miny = 0;
		in->maxx = in->maxy = -1; /* filled in with the screen size */
		return;
	}
	if (TEST_BIT(ev, EV_KEY) && ioctl(in->fd, EVIOCGBIT(EV_KEY, sizeof(key)), key) >= 0)
		in->has_keys = TEST_BIT(key, KEY_POWER) || TEST_BIT(key, KEY_VOLUMEUP) || TEST_BIT(key, KEY_VOLUMEDOWN);
	if (TEST_BIT(ev, EV_ABS) && ioctl(in->fd, EVIOCGBIT(EV_ABS, sizeof(abs)), abs) >= 0) {
		int cx = ABS_X, cy = ABS_Y;
		if (TEST_BIT(abs, ABS_MT_POSITION_X) && TEST_BIT(abs, ABS_MT_POSITION_Y)) {
			cx = ABS_MT_POSITION_X;
			cy = ABS_MT_POSITION_Y;
			in->proto = TEST_BIT(abs, ABS_MT_SLOT) ? 3 : 2;
		} else if (TEST_BIT(abs, ABS_X) && TEST_BIT(abs, ABS_Y)) {
			in->proto = 1;
		}
		if (in->proto && ioctl(in->fd, EVIOCGABS(cx), &ax) == 0 && ioctl(in->fd, EVIOCGABS(cy), &ay) == 0
		    && ax.maximum > ax.minimum && ay.maximum > ay.minimum) {
			in->minx = ax.minimum;
			in->maxx = ax.maximum;
			in->miny = ay.minimum;
			in->maxy = ay.maximum;
		} else {
			in->proto = 0;
		}
	}
}

static int open_inputs(struct fbkit *k)
{
	int fds[FBKIT_MAX_INPUT], n = 0, i;
	const char *s = getenv("RAPP_INPUT_FDS");

	if (s != NULL) {
		n = fbkit_parse_fds(s, fds, FBKIT_MAX_INPUT);
	} else if ((s = getenv("FBKIT_INPUT")) != NULL) {
		char buf[512], *p, *save = NULL;
		n = 0;
		snprintf(buf, sizeof(buf), "%s", s);
		for (p = strtok_r(buf, ",", &save); p && n < FBKIT_MAX_INPUT; p = strtok_r(NULL, ",", &save)) {
			int fd = open(p, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
			if (fd >= 0)
				fds[n++] = fd;
		}
	}
	if (n < 0) {
		errno = 0;
		fail(k, "bad RAPP_INPUT_FDS");
		return -1;
	}
	for (i = 0; i < n; i++) {
		struct fbkit_input *in = &k->in[k->n_in];
		memset(in, 0, sizeof(*in));
		in->fd = fds[i];
		fcntl(in->fd, F_SETFL, fcntl(in->fd, F_GETFL) | O_NONBLOCK);
		probe_input(in);
		if (in->maxx < 0) {
			in->maxx = k->xres - 1;
			in->maxy = k->yres - 1;
		}
		if (in->proto == 0 && !in->has_keys)
			continue;
		if (getenv("FBKIT_GRAB") != NULL && strcmp(getenv("FBKIT_GRAB"), "1") == 0)
			ioctl(in->fd, EVIOCGRAB, 1);
		k->n_in++;
	}
	return 0;
}

int fbkit_open(struct fbkit *k)
{
	memset(k, 0, sizeof(*k));
	k->fb_fd = -1;
	if (open_screen(k) != 0)
		return -1;
	if (open_inputs(k) != 0)
		return -1;
	return 0;
}

static void push(struct fbkit *k, enum fbkit_event_type t, int x, int y, int code, int value)
{
	struct fbkit_event *e;
	if (k->q_len >= FBKIT_QUEUE) {
		/* keep the newest: drop the oldest queued move */
		k->q_head = (k->q_head + 1) % FBKIT_QUEUE;
		k->q_len--;
	}
	e = &k->q[(k->q_head + k->q_len) % FBKIT_QUEUE];
	e->type = t;
	e->x = x;
	e->y = y;
	e->code = code;
	e->value = value;
	k->q_len++;
}

static int scale(int v, int lo, int hi, int size)
{
	long r;
	if (hi <= lo)
		return 0;
	r = ((long)(v - lo) * size) / ((long)hi - lo + 1);
	if (r < 0)
		r = 0;
	if (r >= size)
		r = size - 1;
	return (int)r;
}

/* End of an evdev frame (SYN_REPORT): turn the device state into down/move/up events. */
static void frame(struct fbkit *k, struct fbkit_input *in)
{
	int down = 0, rx = in->cur_x, ry = in->cur_y, x, y;

	switch (in->proto) {
	case 3:
		if (in->primary_slot < 0 || in->slot_id[in->primary_slot] < 0) {
			int s;
			in->primary_slot = -1;
			for (s = 0; s < 16; s++)
				if (in->slot_id[s] >= 0) {
					in->primary_slot = s;
					break;
				}
		}
		if (in->primary_slot >= 0) {
			down = 1;
			rx = in->slot_x[in->primary_slot];
			ry = in->slot_y[in->primary_slot];
		}
		break;
	case 2:
		down = in->frame_contacts > 0 || (in->frame_has_pos && in->btn_touch);
		if (in->frame_has_pos) {
			rx = in->frame_x;
			ry = in->frame_y;
		}
		in->frame_contacts = 0;
		in->frame_has_pos = 0;
		break;
	case 1:
		down = in->btn_touch;
		rx = in->frame_x;
		ry = in->frame_y;
		break;
	default:
		return;
	}
	in->cur_x = rx;
	in->cur_y = ry;
	x = scale(rx, in->minx, in->maxx, k->xres);
	y = scale(ry, in->miny, in->maxy, k->yres);
	if (down && !k->down)
		push(k, FBKIT_EV_TOUCH_DOWN, x, y, 0, 1);
	else if (down && (x != k->x || y != k->y))
		push(k, FBKIT_EV_TOUCH_MOVE, x, y, 0, 1);
	else if (!down && k->down)
		push(k, FBKIT_EV_TOUCH_UP, k->x, k->y, 0, 0);
	k->down = down;
	if (down) {
		k->x = x;
		k->y = y;
	}
}

void fbkit_feed(struct fbkit *k, int i, int type, int code, int value)
{
	struct fbkit_input *in = &k->in[i];

	if (type == EV_KEY) {
		if (code == BTN_TOUCH) {
			in->btn_touch = value != 0;
			return;
		}
		if (code == KEY_POWER && value == 1) {
			push(k, FBKIT_EV_QUIT, 0, 0, code, value);
			return;
		}
		if (value == 0 || value == 1)
			push(k, FBKIT_EV_KEY, 0, 0, code, value);
		return;
	}
	if (type == EV_ABS) {
		switch (code) {
		case ABS_MT_SLOT:
			in->slot = (value >= 0 && value < 16) ? value : -1;
			break;
		case ABS_MT_TRACKING_ID:
			if (in->proto == 3 && in->slot >= 0)
				in->slot_id[in->slot] = value;
			else if (in->proto == 2 && value >= 0)
				in->frame_has_pos = 1;
			break;
		case ABS_MT_POSITION_X:
			if (in->proto == 3 && in->slot >= 0)
				in->slot_x[in->slot] = value;
			else if (in->proto == 2 && in->frame_contacts == 0) {
				in->frame_x = value;
				in->frame_has_pos = 1;
			}
			break;
		case ABS_MT_POSITION_Y:
			if (in->proto == 3 && in->slot >= 0)
				in->slot_y[in->slot] = value;
			else if (in->proto == 2 && in->frame_contacts == 0) {
				in->frame_y = value;
				in->frame_has_pos = 1;
			}
			break;
		case ABS_X:
			if (in->proto == 1)
				in->frame_x = value;
			break;
		case ABS_Y:
			if (in->proto == 1)
				in->frame_y = value;
			break;
		default:
			break;
		}
		return;
	}
	if (type == EV_SYN) {
		if (code == SYN_MT_REPORT && in->proto == 2) {
			if (in->frame_has_pos)
				in->frame_contacts++;
		} else if (code == SYN_REPORT) {
			frame(k, in);
		} else if (code == SYN_DROPPED) {
			/* the kernel dropped events: start over with the next frame */
			int s;
			for (s = 0; s < 16; s++)
				in->slot_id[s] = -1;
			in->primary_slot = -1;
			in->frame_contacts = in->frame_has_pos = 0;
		}
	}
}

static void read_input(struct fbkit *k, int i)
{
	struct input_event ev[64];
	ssize_t n;
	size_t j;

	while ((n = read(k->in[i].fd, ev, sizeof(ev))) > 0) {
		for (j = 0; j < (size_t)n / sizeof(ev[0]); j++)
			fbkit_feed(k, i, ev[j].type, ev[j].code, ev[j].value);
		if ((size_t)n < sizeof(ev))
			break;
	}
}

int fbkit_next_event(struct fbkit *k, struct fbkit_event *ev, int timeout_ms)
{
	struct pollfd p[FBKIT_MAX_INPUT];
	int i, r;

	for (;;) {
		if (k->q_len > 0) {
			*ev = k->q[k->q_head];
			k->q_head = (k->q_head + 1) % FBKIT_QUEUE;
			k->q_len--;
			/* collapse runs of moves: only the last position matters */
			while (ev->type == FBKIT_EV_TOUCH_MOVE && k->q_len > 0
			       && k->q[k->q_head].type == FBKIT_EV_TOUCH_MOVE) {
				*ev = k->q[k->q_head];
				k->q_head = (k->q_head + 1) % FBKIT_QUEUE;
				k->q_len--;
			}
			return 1;
		}
		if (k->n_in == 0) {
			if (timeout_ms != 0)
				poll(NULL, 0, timeout_ms < 0 ? 1000 : timeout_ms);
			return 0;
		}
		for (i = 0; i < k->n_in; i++) {
			p[i].fd = k->in[i].fd;
			p[i].events = POLLIN;
			p[i].revents = 0;
		}
		r = poll(p, (nfds_t)k->n_in, timeout_ms);
		if (r < 0 && errno == EINTR)
			return 0;
		if (r < 0)
			return -1;
		if (r == 0)
			return 0;
		for (i = 0; i < k->n_in; i++)
			if (p[i].revents & POLLIN)
				read_input(k, i);
		if (k->q_len == 0) {
			/* a FIFO whose writer closed keeps reporting POLLHUP: stop polling it */
			for (i = 0; i < k->n_in; i++)
				if ((p[i].revents & POLLHUP) && !(p[i].revents & POLLIN)) {
					k->in[i] = k->in[k->n_in - 1];
					k->n_in--;
					break;
				}
			return 0;
		}
	}
}

static void copy_rows(struct fbkit *k, uint8_t *dst, const uint8_t *src, int src_stride, int y0, int y1)
{
	int row = k->xres * k->bpp / 8, y;
	for (y = y0; y < y1; y++)
		memcpy(dst + (size_t)y * (size_t)k->line_length, src + (size_t)y * (size_t)src_stride, (size_t)row);
}

void fbkit_show(struct fbkit *k, const uint8_t *src, int src_stride, int y0, int y1)
{
	uint8_t *screen;
	size_t xoff;

	if (k->map == NULL)
		return;
	if (y0 < 0)
		y0 = 0;
	if (y1 > k->yres)
		y1 = k->yres;
	if (y0 >= y1)
		return;
	xoff = (size_t)k->var.xoffset * (size_t)(k->bpp / 8);
	if (k->refresh == FBKIT_REFRESH_FLIP) {
		struct fb_var_screeninfo v = k->var;
		unsigned next = 1 - k->shown;
		screen = k->map + (size_t)next * k->var.yres * (size_t)k->line_length + xoff;
		copy_rows(k, screen, src, src_stride, 0, k->yres);
		v.yoffset = next * k->var.yres;
		if (ioctl(k->fb_fd, FBIOPUT_VSCREENINFO, &v) == 0) {
			k->shown = next;
			return;
		}
		/* the driver refused: show by writing the shown screen from now on */
		k->refresh = FBKIT_REFRESH_PAN;
		y0 = 0;
		y1 = k->yres;
	}
	screen = k->map + (size_t)(k->is_file ? 0 : k->shown * k->var.yres) * (size_t)k->line_length + xoff;
	copy_rows(k, screen, src, src_stride, y0, y1);
	if (k->refresh == FBKIT_REFRESH_PAN && !k->pan_failed) {
		struct fb_var_screeninfo v = k->var;
		v.yoffset = k->shown * k->var.yres;
		if (ioctl(k->fb_fd, FBIOPAN_DISPLAY, &v) != 0)
			k->pan_failed = 1;
	}
}

void fbkit_close(struct fbkit *k)
{
	int i;
	if (k->have_saved && k->fb_fd >= 0) {
		struct fb_var_screeninfo now;
		if (ioctl(k->fb_fd, FBIOGET_VSCREENINFO, &now) == 0 && now.yoffset != k->saved.yoffset)
			ioctl(k->fb_fd, FBIOPUT_VSCREENINFO, &k->saved);
	}
	if (k->map != NULL)
		munmap(k->map, k->map_len);
	k->map = NULL;
	if (k->fb_fd >= 0)
		close(k->fb_fd);
	k->fb_fd = -1;
	for (i = 0; i < k->n_in; i++) {
		ioctl(k->in[i].fd, EVIOCGRAB, 0);
		close(k->in[i].fd);
	}
	k->n_in = 0;
}
