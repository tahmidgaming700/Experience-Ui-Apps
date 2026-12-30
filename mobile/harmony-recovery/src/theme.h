#ifndef HARMONY_THEME_H
#define HARMONY_THEME_H

#include "framebuffer.h"

/* Material 3 Expressive theme for Harmony Recovery (dark scheme).
 *
 * A framebuffer translation of M3's tonal color-role system: surfaces at
 * several container tones for elevation, a vivid expressive primary, and
 * secondary/tertiary accents. Shapes follow M3 Expressive — large rounded
 * cards and fully-rounded (pill) selection — and are applied in ui.c.
 */

/* ── Surface roles (elevation by tone) ─────────────────────────────────── */
#define M3_SURFACE RGB(0x12, 0x13, 0x18)
#define M3_SURFACE_DIM RGB(0x0d, 0x0e, 0x12)
#define M3_SURFACE_CONTAINER_LOW RGB(0x1c, 0x1b, 0x20)
#define M3_SURFACE_CONTAINER RGB(0x20, 0x1f, 0x25)
#define M3_SURFACE_CONTAINER_HIGH RGB(0x2b, 0x29, 0x30)
#define M3_SURFACE_CONTAINER_HIGHEST RGB(0x36, 0x34, 0x3b)
#define M3_ON_SURFACE RGB(0xe5, 0xe1, 0xe9)
#define M3_ON_SURFACE_VARIANT RGB(0xc9, 0xc5, 0xd0)
#define M3_OUTLINE RGB(0x93, 0x8f, 0x99)
#define M3_OUTLINE_VARIANT RGB(0x49, 0x45, 0x4f)

/* ── Primary (vivid expressive accent) ─────────────────────────────────── */
#define M3_PRIMARY RGB(0xcf, 0xbc, 0xff)
#define M3_ON_PRIMARY RGB(0x38, 0x1e, 0x72)
#define M3_PRIMARY_CONTAINER RGB(0x4f, 0x37, 0x8b)
#define M3_ON_PRIMARY_CONTAINER RGB(0xea, 0xdd, 0xff)

/* ── Secondary / tertiary (expressive color pops) ──────────────────────── */
#define M3_SECONDARY_CONTAINER RGB(0x4a, 0x44, 0x58)
#define M3_ON_SECONDARY_CONTAINER RGB(0xe8, 0xde, 0xf8)
#define M3_TERTIARY RGB(0xef, 0xb8, 0xc8)
#define M3_TERTIARY_CONTAINER RGB(0x63, 0x3b, 0x48)

/* ── Status roles ──────────────────────────────────────────────────────── */
#define M3_ERROR RGB(0xff, 0xb4, 0xab)
#define M3_ON_ERROR RGB(0x69, 0x00, 0x05)
#define M3_ERROR_CONTAINER RGB(0x93, 0x00, 0x0a)
#define M3_SUCCESS RGB(0x7d, 0xd9, 0x90)
#define M3_SCRIM RGB(0x00, 0x00, 0x00)

/* ── Shape tokens (M3 Expressive: generous corners) ────────────────────── */
#define M3_CORNER_LARGE 28
#define M3_CORNER_MEDIUM 20
#define M3_CORNER_SMALL 12

/* Blend two colors by t/255 (t=0 -> a, 255 -> b). Used for elevation tints
 * and pressed/hover states. */
fb_color m3_blend(fb_color a, fb_color b, int t);

/* Draw a soft simulated elevation shadow under a rounded card. */
void m3_elevation(framebuffer *fb, int x, int y, int w, int h, int radius,
                  int level);

#endif
