#ifndef HARMONY_TOUCH_H
#define HARMONY_TOUCH_H

typedef enum {
    TOUCH_NONE = 0,
    TOUCH_DOWN,
    TOUCH_MOVE,
    TOUCH_UP
} touch_action_t;

typedef struct {
    touch_action_t action;
    int x;
    int y;
} touch_event_t;

int           touch_init(int screen_w, int screen_h);
void          touch_close(void);
touch_event_t touch_poll(int timeout_ms);

#endif
