#include "input.h"

#include <dirent.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/select.h>
#include <unistd.h>
#include <linux/input.h>

#ifndef KEY_VOLUMEUP
#define KEY_VOLUMEUP 115
#endif
#ifndef KEY_VOLUMEDOWN
#define KEY_VOLUMEDOWN 114
#endif

static int test_bit(const unsigned long *arr, int bit) {
    return (arr[bit / (8 * sizeof(long))] >> (bit % (8 * sizeof(long)))) & 1;
}

int input_open(input_dev *in, int screen_w, int screen_h) {
    memset(in, 0, sizeof *in);
    in->screen_w = screen_w;
    in->screen_h = screen_h;
    in->cur_x = screen_w / 2;
    in->cur_y = screen_h / 2;
    in->raw_max_x = screen_w;
    in->raw_max_y = screen_h;

    DIR *d = opendir("/dev/input");
    if (!d) return -1;
    struct dirent *de;
    while ((de = readdir(d)) && in->nfds < INPUT_MAX_DEVICES) {
        if (strncmp(de->d_name, "event", 5) != 0) continue;
        char path[300];
        snprintf(path, sizeof path, "/dev/input/%s", de->d_name);
        int fd = open(path, O_RDONLY | O_NONBLOCK);
        if (fd < 0) continue;

        unsigned long evbit[(EV_MAX + 8 * sizeof(long)) / (8 * sizeof(long))];
        memset(evbit, 0, sizeof evbit);
        ioctl(fd, EVIOCGBIT(0, sizeof evbit), evbit);
        int wanted = test_bit(evbit, EV_ABS) || test_bit(evbit, EV_KEY);
        if (!wanted) {
            close(fd);
            continue;
        }
        if (test_bit(evbit, EV_ABS)) {
            struct input_absinfo abs;
            if (ioctl(fd, EVIOCGABS(ABS_MT_POSITION_X), &abs) == 0 &&
                abs.maximum > abs.minimum) {
                in->raw_min_x = abs.minimum;
                in->raw_max_x = abs.maximum;
            }
            if (ioctl(fd, EVIOCGABS(ABS_MT_POSITION_Y), &abs) == 0 &&
                abs.maximum > abs.minimum) {
                in->raw_min_y = abs.minimum;
                in->raw_max_y = abs.maximum;
            }
        }
        in->fds[in->nfds++] = fd;
    }
    closedir(d);
    return in->nfds > 0 ? 0 : -1;
}

void input_close(input_dev *in) {
    for (int i = 0; i < in->nfds; i++) close(in->fds[i]);
    in->nfds = 0;
}

static int scale_x(input_dev *in, int raw) {
    int span = in->raw_max_x - in->raw_min_x;
    if (span <= 0) return raw;
    long v = (long)(raw - in->raw_min_x) * in->screen_w / span;
    if (v < 0) v = 0;
    if (v >= in->screen_w) v = in->screen_w - 1;
    return (int)v;
}

static int scale_y(input_dev *in, int raw) {
    int span = in->raw_max_y - in->raw_min_y;
    if (span <= 0) return raw;
    long v = (long)(raw - in->raw_min_y) * in->screen_h / span;
    if (v < 0) v = 0;
    if (v >= in->screen_h) v = in->screen_h - 1;
    return (int)v;
}

/* Translate one raw kernel event into a touch_event. Returns 1 if ev was set. */
static int translate(input_dev *in, const struct input_event *e,
                     touch_event *ev) {
    if (e->type == EV_ABS) {
        if (e->code == ABS_MT_POSITION_X || e->code == ABS_X) {
            in->cur_x = scale_x(in, e->value);
        } else if (e->code == ABS_MT_POSITION_Y || e->code == ABS_Y) {
            in->cur_y = scale_y(in, e->value);
        } else if (e->code == ABS_MT_TRACKING_ID) {
            if (e->value == -1) {
                if (in->tracking) {
                    in->tracking = 0;
                    ev->kind = TOUCH_UP;
                    ev->x = in->cur_x;
                    ev->y = in->cur_y;
                    return 1;
                }
            } else if (!in->tracking) {
                in->tracking = 1;
                ev->kind = TOUCH_DOWN;
                ev->x = in->cur_x;
                ev->y = in->cur_y;
                return 1;
            }
        }
        return 0;
    }
    if (e->type == EV_KEY) {
        if (e->code == BTN_TOUCH) {
            in->tracking = e->value ? 1 : 0;
            ev->kind = e->value ? TOUCH_DOWN : TOUCH_UP;
            ev->x = in->cur_x;
            ev->y = in->cur_y;
            return 1;
        }
        if (e->value != 1) return 0; /* key press only */
        switch (e->code) {
            case KEY_VOLUMEUP:
            case KEY_UP:
                ev->kind = TOUCH_KEY_UP;
                return 1;
            case KEY_VOLUMEDOWN:
            case KEY_DOWN:
                ev->kind = TOUCH_KEY_DOWN;
                return 1;
            case KEY_POWER:
            case KEY_ENTER:
                ev->kind = TOUCH_KEY_SELECT;
                return 1;
            case KEY_BACK:
            case KEY_ESC:
                ev->kind = TOUCH_KEY_BACK;
                return 1;
            default:
                return 0;
        }
    }
    return 0;
}

int input_poll(input_dev *in, touch_event *ev, int timeout_ms) {
    fd_set set;
    FD_ZERO(&set);
    int maxfd = -1;
    for (int i = 0; i < in->nfds; i++) {
        FD_SET(in->fds[i], &set);
        if (in->fds[i] > maxfd) maxfd = in->fds[i];
    }
    if (maxfd < 0) return -1;

    struct timeval tv, *ptv = NULL;
    if (timeout_ms >= 0) {
        tv.tv_sec = timeout_ms / 1000;
        tv.tv_usec = (timeout_ms % 1000) * 1000;
        ptv = &tv;
    }
    int r = select(maxfd + 1, &set, NULL, NULL, ptv);
    if (r <= 0) return r == 0 ? 0 : -1;

    for (int i = 0; i < in->nfds; i++) {
        if (!FD_ISSET(in->fds[i], &set)) continue;
        struct input_event e;
        ssize_t n;
        while ((n = read(in->fds[i], &e, sizeof e)) == (ssize_t)sizeof e) {
            if (translate(in, &e, ev)) return 1;
        }
    }
    return 0;
}
