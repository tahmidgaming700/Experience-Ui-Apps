#include "theme.h"

fb_color m3_blend(fb_color a, fb_color b, int t) {
    if (t < 0) t = 0;
    if (t > 255) t = 255;
    int ar = (a >> 16) & 0xff, ag = (a >> 8) & 0xff, ab = a & 0xff;
    int br = (b >> 16) & 0xff, bg = (b >> 8) & 0xff, bb = b & 0xff;
    int r = ar + (br - ar) * t / 255;
    int g = ag + (bg - ag) * t / 255;
    int bl = ab + (bb - ab) * t / 255;
    return RGB(r, g, bl);
}

/* Simulated elevation: a few concentric translucent-looking rounded rects,
 * offset downward and darkened, approximate the soft shadow M3 casts under a
 * raised surface. Purely cosmetic; drawn before the card itself. */
void m3_elevation(framebuffer *fb, int x, int y, int w, int h, int radius,
                  int level) {
    if (level < 1) return;
    for (int i = level; i >= 1; i--) {
        int spread = i * 3;
        int oy = i * 2;
        /* darker shadow tone blended toward the dim surface */
        fb_color sh = m3_blend(M3_SURFACE, M3_SCRIM, 40 / i + 20);
        fb_rounded_rect(fb, x - spread / 2, y + oy, w + spread, h,
                        radius + spread / 2, sh);
    }
}
