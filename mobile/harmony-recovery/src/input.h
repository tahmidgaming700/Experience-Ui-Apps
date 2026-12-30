#ifndef HARMONY_INPUT_H
#define HARMONY_INPUT_H

#define INPUT_MAX_DEVICES 16

typedef enum {
    TOUCH_NONE = 0,
    TOUCH_DOWN,
    TOUCH_MOVE,
    TOUCH_UP,
    TOUCH_KEY_UP,     /* volume-up / nav-up key */
    TOUCH_KEY_DOWN,   /* volume-down / nav-down key */
    TOUCH_KEY_SELECT, /* power / enter key */
    TOUCH_KEY_BACK,
} touch_kind;

typedef struct {
    touch_kind kind;
    int x;
    int y;
} touch_event;

typedef struct input_dev {
    int fds[INPUT_MAX_DEVICES];
    int nfds;
    int cur_x, cur_y;
    int tracking;     /* a contact is currently down */
    int screen_w, screen_h;
    int raw_min_x, raw_max_x, raw_min_y, raw_max_y;
} input_dev;

/* Scan /dev/input/event* and open every device that reports touch or keys.
 * screen_w/h let the reader scale raw ABS coordinates to pixels. */
int input_open(input_dev *in, int screen_w, int screen_h);
void input_close(input_dev *in);

/* Block up to timeout_ms for an event. Returns 1 if *ev was filled, 0 on
 * timeout, -1 on error. timeout_ms < 0 blocks indefinitely. */
int input_poll(input_dev *in, touch_event *ev, int timeout_ms);

#endif
