#ifndef HARMONY_FONT8X16_H
#define HARMONY_FONT8X16_H

#include <stdint.h>

/* A compact 8x16 bitmap font covering printable ASCII (0x20..0x7e). Each glyph
 * is 16 bytes; bit 7 of each byte is the leftmost pixel. Rows past the visible
 * cap height are blank so descenders and the baseline sit where the UI expects.
 * The shapes are intentionally simple — a recovery console, not a typeface. */

#define FONT_W 8
#define FONT_H 16
#define FONT_FIRST 0x20
#define FONT_LAST 0x7e

extern const uint8_t font8x16[(FONT_LAST - FONT_FIRST + 1)][FONT_H];

#endif
