#include "touch.h"

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/input.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define MAX_INPUTS 8

static int input_fds[MAX_INPUTS];
static int input_count;
static int screen_width, screen_height;

static int raw_x, raw_y;
static int abs_x_min, abs_x_max;
static int abs_y_min, abs_y_max;
static int tracking_id = -1;
static int touch_down;

static int is_touch_device(int fd) {
    unsigned long evbits[2] = {0};
    if (ioctl(fd, EVIOCGBIT(0, sizeof(evbits)), evbits) < 0)
        return 0;
    if (!(evbits[0] & (1 << EV_ABS)))
        return 0;

    unsigned long absbits[4] = {0};
    if (ioctl(fd, EVIOCGBIT(EV_ABS, sizeof(absbits)), absbits) < 0)
        return 0;
    int mt_bit = ABS_MT_POSITION_X;
    if (!(absbits[mt_bit / (8 * sizeof(unsigned long))] &
          (1UL << (mt_bit % (8 * sizeof(unsigned long))))))
        return 0;
    return 1;
}

int touch_init(int sw, int sh) {
    screen_width = sw;
    screen_height = sh;
    input_count = 0;
    memset(input_fds, -1, sizeof(input_fds));

    DIR *dir = opendir("/dev/input");
    if (!dir) {
        fprintf(stderr, "touch_init: cannot open /dev/input: %s\n", strerror(errno));
        return -1;
    }

    struct dirent *ent;
    while ((ent = readdir(dir)) != NULL && input_count < MAX_INPUTS) {
        if (strncmp(ent->d_name, "event", 5) != 0) continue;
        char path[128];
        snprintf(path, sizeof(path), "/dev/input/%s", ent->d_name);
        int fd = open(path, O_RDONLY | O_NONBLOCK);
        if (fd < 0) continue;

        if (!is_touch_device(fd)) {
            close(fd);
            continue;
        }

        struct input_absinfo info;
        if (ioctl(fd, EVIOCGABS(ABS_MT_POSITION_X), &info) == 0) {
            abs_x_min = info.minimum;
            abs_x_max = info.maximum;
        }
        if (ioctl(fd, EVIOCGABS(ABS_MT_POSITION_Y), &info) == 0) {
            abs_y_min = info.minimum;
            abs_y_max = info.maximum;
        }

        input_fds[input_count++] = fd;
    }
    closedir(dir);

    if (input_count == 0) {
        fprintf(stderr, "touch_init: no touch devices found\n");
        return -1;
    }
    return 0;
}

void touch_close(void) {
    for (int i = 0; i < input_count; i++) {
        if (input_fds[i] >= 0) close(input_fds[i]);
        input_fds[i] = -1;
    }
    input_count = 0;
}

static int scale_x(int raw) {
    if (abs_x_max <= abs_x_min) return raw;
    return (raw - abs_x_min) * screen_width / (abs_x_max - abs_x_min);
}

static int scale_y(int raw) {
    if (abs_y_max <= abs_y_min) return raw;
    return (raw - abs_y_min) * screen_height / (abs_y_max - abs_y_min);
}

touch_event_t touch_poll(int timeout_ms) {
    touch_event_t ev = {TOUCH_NONE, 0, 0};
    struct pollfd pfd[MAX_INPUTS];
    int nfds = 0;

    for (int i = 0; i < input_count; i++) {
        pfd[nfds].fd = input_fds[i];
        pfd[nfds].events = POLLIN;
        nfds++;
    }

    int ret = poll(pfd, nfds, timeout_ms);
    if (ret <= 0) return ev;

    for (int i = 0; i < nfds; i++) {
        if (!(pfd[i].revents & POLLIN)) continue;

        struct input_event ie;
        while (read(pfd[i].fd, &ie, sizeof(ie)) == (ssize_t)sizeof(ie)) {
            if (ie.type == EV_ABS) {
                switch (ie.code) {
                case ABS_MT_TRACKING_ID:
                    if (ie.value >= 0 && tracking_id < 0) {
                        tracking_id = ie.value;
                        touch_down = 1;
                    } else if (ie.value < 0 && tracking_id >= 0) {
                        tracking_id = -1;
                        touch_down = 0;
                        ev.action = TOUCH_UP;
                        ev.x = scale_x(raw_x);
                        ev.y = scale_y(raw_y);
                        return ev;
                    }
                    break;
                case ABS_MT_POSITION_X:
                    if (tracking_id >= 0 || touch_down)
                        raw_x = ie.value;
                    break;
                case ABS_MT_POSITION_Y:
                    if (tracking_id >= 0 || touch_down)
                        raw_y = ie.value;
                    break;
                case ABS_X:
                    raw_x = ie.value;
                    break;
                case ABS_Y:
                    raw_y = ie.value;
                    break;
                }
            } else if (ie.type == EV_KEY && ie.code == BTN_TOUCH) {
                if (ie.value == 1) {
                    touch_down = 1;
                    tracking_id = 0;
                } else {
                    touch_down = 0;
                    tracking_id = -1;
                    ev.action = TOUCH_UP;
                    ev.x = scale_x(raw_x);
                    ev.y = scale_y(raw_y);
                    return ev;
                }
            } else if (ie.type == EV_SYN && ie.code == SYN_REPORT) {
                if (touch_down) {
                    ev.x = scale_x(raw_x);
                    ev.y = scale_y(raw_y);
                    ev.action = (ev.action == TOUCH_NONE) ? TOUCH_DOWN : TOUCH_MOVE;
                    return ev;
                }
            }
        }
    }
    return ev;
}
