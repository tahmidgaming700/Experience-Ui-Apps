/*
 * Harmony Boot — custom UEFI bootloader
 * Replaces GRUB for EarthOS S Desktop and Altura OS.
 * Renders a branded graphical menu with keyboard navigation,
 * auto-boot countdown, kernel+initrd loading, and chainload support.
 *
 * Build: make  (requires gnu-efi)
 * Output: BOOTX64.EFI
 */

#include <efi.h>
#include <efilib.h>
#include "config.h"

/* ── embedded 8x16 bitmap font (ASCII 32-126) ── */

static const UINT8 FONT_DATA[95][16] = {
    /* 32 ' ' */ {0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00},
    /* 33 '!' */ {0x00,0x00,0x18,0x3C,0x3C,0x3C,0x18,0x18,0x18,0x00,0x18,0x18,0x00,0x00,0x00,0x00},
    /* 34 '"' */ {0x00,0x66,0x66,0x66,0x24,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00},
    /* 35 '#' */ {0x00,0x00,0x00,0x6C,0x6C,0xFE,0x6C,0x6C,0xFE,0x6C,0x6C,0x00,0x00,0x00,0x00,0x00},
    /* 36 '$' */ {0x18,0x18,0x7C,0xC6,0xC2,0xC0,0x7C,0x06,0x06,0x86,0xC6,0x7C,0x18,0x18,0x00,0x00},
    /* 37 '%' */ {0x00,0x00,0x00,0x00,0xC2,0xC6,0x0C,0x18,0x30,0x60,0xC6,0x86,0x00,0x00,0x00,0x00},
    /* 38 '&' */ {0x00,0x00,0x38,0x6C,0x6C,0x38,0x76,0xDC,0xCC,0xCC,0xCC,0x76,0x00,0x00,0x00,0x00},
    /* 39 ''' */ {0x00,0x30,0x30,0x30,0x60,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00},
    /* 40 '(' */ {0x00,0x00,0x0C,0x18,0x30,0x30,0x30,0x30,0x30,0x30,0x18,0x0C,0x00,0x00,0x00,0x00},
    /* 41 ')' */ {0x00,0x00,0x30,0x18,0x0C,0x0C,0x0C,0x0C,0x0C,0x0C,0x18,0x30,0x00,0x00,0x00,0x00},
    /* 42 '*' */ {0x00,0x00,0x00,0x00,0x00,0x66,0x3C,0xFF,0x3C,0x66,0x00,0x00,0x00,0x00,0x00,0x00},
    /* 43 '+' */ {0x00,0x00,0x00,0x00,0x00,0x18,0x18,0x7E,0x18,0x18,0x00,0x00,0x00,0x00,0x00,0x00},
    /* 44 ',' */ {0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x18,0x18,0x18,0x30,0x00,0x00},
    /* 45 '-' */ {0x00,0x00,0x00,0x00,0x00,0x00,0x00,0xFE,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00},
    /* 46 '.' */ {0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x18,0x18,0x00,0x00,0x00,0x00},
    /* 47 '/' */ {0x00,0x00,0x00,0x00,0x02,0x06,0x0C,0x18,0x30,0x60,0xC0,0x80,0x00,0x00,0x00,0x00},
    /* 48 '0' */ {0x00,0x00,0x3C,0x66,0xC3,0xC3,0xDB,0xDB,0xC3,0xC3,0x66,0x3C,0x00,0x00,0x00,0x00},
    /* 49 '1' */ {0x00,0x00,0x18,0x38,0x78,0x18,0x18,0x18,0x18,0x18,0x18,0x7E,0x00,0x00,0x00,0x00},
    /* 50 '2' */ {0x00,0x00,0x7C,0xC6,0x06,0x0C,0x18,0x30,0x60,0xC0,0xC6,0xFE,0x00,0x00,0x00,0x00},
    /* 51 '3' */ {0x00,0x00,0x7C,0xC6,0x06,0x06,0x3C,0x06,0x06,0x06,0xC6,0x7C,0x00,0x00,0x00,0x00},
    /* 52 '4' */ {0x00,0x00,0x0C,0x1C,0x3C,0x6C,0xCC,0xFE,0x0C,0x0C,0x0C,0x1E,0x00,0x00,0x00,0x00},
    /* 53 '5' */ {0x00,0x00,0xFE,0xC0,0xC0,0xC0,0xFC,0x06,0x06,0x06,0xC6,0x7C,0x00,0x00,0x00,0x00},
    /* 54 '6' */ {0x00,0x00,0x38,0x60,0xC0,0xC0,0xFC,0xC6,0xC6,0xC6,0xC6,0x7C,0x00,0x00,0x00,0x00},
    /* 55 '7' */ {0x00,0x00,0xFE,0xC6,0x06,0x06,0x0C,0x18,0x30,0x30,0x30,0x30,0x00,0x00,0x00,0x00},
    /* 56 '8' */ {0x00,0x00,0x7C,0xC6,0xC6,0xC6,0x7C,0xC6,0xC6,0xC6,0xC6,0x7C,0x00,0x00,0x00,0x00},
    /* 57 '9' */ {0x00,0x00,0x7C,0xC6,0xC6,0xC6,0x7E,0x06,0x06,0x06,0x0C,0x78,0x00,0x00,0x00,0x00},
    /* 58 ':' */ {0x00,0x00,0x00,0x00,0x18,0x18,0x00,0x00,0x00,0x18,0x18,0x00,0x00,0x00,0x00,0x00},
    /* 59 ';' */ {0x00,0x00,0x00,0x00,0x18,0x18,0x00,0x00,0x00,0x18,0x18,0x30,0x00,0x00,0x00,0x00},
    /* 60 '<' */ {0x00,0x00,0x00,0x06,0x0C,0x18,0x30,0x60,0x30,0x18,0x0C,0x06,0x00,0x00,0x00,0x00},
    /* 61 '=' */ {0x00,0x00,0x00,0x00,0x00,0x7E,0x00,0x00,0x7E,0x00,0x00,0x00,0x00,0x00,0x00,0x00},
    /* 62 '>' */ {0x00,0x00,0x00,0x60,0x30,0x18,0x0C,0x06,0x0C,0x18,0x30,0x60,0x00,0x00,0x00,0x00},
    /* 63 '?' */ {0x00,0x00,0x7C,0xC6,0xC6,0x0C,0x18,0x18,0x18,0x00,0x18,0x18,0x00,0x00,0x00,0x00},
    /* 64 '@' */ {0x00,0x00,0x00,0x7C,0xC6,0xC6,0xDE,0xDE,0xDE,0xDC,0xC0,0x7C,0x00,0x00,0x00,0x00},
    /* 65 'A' */ {0x00,0x00,0x10,0x38,0x6C,0xC6,0xC6,0xFE,0xC6,0xC6,0xC6,0xC6,0x00,0x00,0x00,0x00},
    /* 66 'B' */ {0x00,0x00,0xFC,0x66,0x66,0x66,0x7C,0x66,0x66,0x66,0x66,0xFC,0x00,0x00,0x00,0x00},
    /* 67 'C' */ {0x00,0x00,0x3C,0x66,0xC2,0xC0,0xC0,0xC0,0xC0,0xC2,0x66,0x3C,0x00,0x00,0x00,0x00},
    /* 68 'D' */ {0x00,0x00,0xF8,0x6C,0x66,0x66,0x66,0x66,0x66,0x66,0x6C,0xF8,0x00,0x00,0x00,0x00},
    /* 69 'E' */ {0x00,0x00,0xFE,0x66,0x62,0x68,0x78,0x68,0x60,0x62,0x66,0xFE,0x00,0x00,0x00,0x00},
    /* 70 'F' */ {0x00,0x00,0xFE,0x66,0x62,0x68,0x78,0x68,0x60,0x60,0x60,0xF0,0x00,0x00,0x00,0x00},
    /* 71 'G' */ {0x00,0x00,0x3C,0x66,0xC2,0xC0,0xC0,0xDE,0xC6,0xC6,0x66,0x3A,0x00,0x00,0x00,0x00},
    /* 72 'H' */ {0x00,0x00,0xC6,0xC6,0xC6,0xC6,0xFE,0xC6,0xC6,0xC6,0xC6,0xC6,0x00,0x00,0x00,0x00},
    /* 73 'I' */ {0x00,0x00,0x3C,0x18,0x18,0x18,0x18,0x18,0x18,0x18,0x18,0x3C,0x00,0x00,0x00,0x00},
    /* 74 'J' */ {0x00,0x00,0x1E,0x0C,0x0C,0x0C,0x0C,0x0C,0xCC,0xCC,0xCC,0x78,0x00,0x00,0x00,0x00},
    /* 75 'K' */ {0x00,0x00,0xE6,0x66,0x66,0x6C,0x78,0x78,0x6C,0x66,0x66,0xE6,0x00,0x00,0x00,0x00},
    /* 76 'L' */ {0x00,0x00,0xF0,0x60,0x60,0x60,0x60,0x60,0x60,0x62,0x66,0xFE,0x00,0x00,0x00,0x00},
    /* 77 'M' */ {0x00,0x00,0xC6,0xEE,0xFE,0xFE,0xD6,0xC6,0xC6,0xC6,0xC6,0xC6,0x00,0x00,0x00,0x00},
    /* 78 'N' */ {0x00,0x00,0xC6,0xE6,0xF6,0xFE,0xDE,0xCE,0xC6,0xC6,0xC6,0xC6,0x00,0x00,0x00,0x00},
    /* 79 'O' */ {0x00,0x00,0x7C,0xC6,0xC6,0xC6,0xC6,0xC6,0xC6,0xC6,0xC6,0x7C,0x00,0x00,0x00,0x00},
    /* 80 'P' */ {0x00,0x00,0xFC,0x66,0x66,0x66,0x7C,0x60,0x60,0x60,0x60,0xF0,0x00,0x00,0x00,0x00},
    /* 81 'Q' */ {0x00,0x00,0x7C,0xC6,0xC6,0xC6,0xC6,0xC6,0xC6,0xD6,0xDE,0x7C,0x0C,0x0E,0x00,0x00},
    /* 82 'R' */ {0x00,0x00,0xFC,0x66,0x66,0x66,0x7C,0x6C,0x66,0x66,0x66,0xE6,0x00,0x00,0x00,0x00},
    /* 83 'S' */ {0x00,0x00,0x7C,0xC6,0xC6,0x60,0x38,0x0C,0x06,0xC6,0xC6,0x7C,0x00,0x00,0x00,0x00},
    /* 84 'T' */ {0x00,0x00,0xFF,0xDB,0x99,0x18,0x18,0x18,0x18,0x18,0x18,0x3C,0x00,0x00,0x00,0x00},
    /* 85 'U' */ {0x00,0x00,0xC6,0xC6,0xC6,0xC6,0xC6,0xC6,0xC6,0xC6,0xC6,0x7C,0x00,0x00,0x00,0x00},
    /* 86 'V' */ {0x00,0x00,0xC6,0xC6,0xC6,0xC6,0xC6,0xC6,0xC6,0x6C,0x38,0x10,0x00,0x00,0x00,0x00},
    /* 87 'W' */ {0x00,0x00,0xC6,0xC6,0xC6,0xC6,0xD6,0xD6,0xD6,0xFE,0xEE,0x6C,0x00,0x00,0x00,0x00},
    /* 88 'X' */ {0x00,0x00,0xC6,0xC6,0x6C,0x7C,0x38,0x38,0x7C,0x6C,0xC6,0xC6,0x00,0x00,0x00,0x00},
    /* 89 'Y' */ {0x00,0x00,0xC6,0xC6,0xC6,0x6C,0x38,0x18,0x18,0x18,0x18,0x3C,0x00,0x00,0x00,0x00},
    /* 90 'Z' */ {0x00,0x00,0xFE,0xC6,0x86,0x0C,0x18,0x30,0x60,0xC2,0xC6,0xFE,0x00,0x00,0x00,0x00},
    /* 91 '[' */ {0x00,0x00,0x3C,0x30,0x30,0x30,0x30,0x30,0x30,0x30,0x30,0x3C,0x00,0x00,0x00,0x00},
    /* 92 '\' */ {0x00,0x00,0x00,0x80,0xC0,0xE0,0x70,0x38,0x1C,0x0E,0x06,0x02,0x00,0x00,0x00,0x00},
    /* 93 ']' */ {0x00,0x00,0x3C,0x0C,0x0C,0x0C,0x0C,0x0C,0x0C,0x0C,0x0C,0x3C,0x00,0x00,0x00,0x00},
    /* 94 '^' */ {0x10,0x38,0x6C,0xC6,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00},
    /* 95 '_' */ {0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0xFF,0x00,0x00,0x00},
    /* 96 '`' */ {0x00,0x30,0x18,0x0C,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00},
    /* 97 'a' */ {0x00,0x00,0x00,0x00,0x00,0x78,0x0C,0x7C,0xCC,0xCC,0xCC,0x76,0x00,0x00,0x00,0x00},
    /* 98 'b' */ {0x00,0x00,0xE0,0x60,0x60,0x78,0x6C,0x66,0x66,0x66,0x66,0x7C,0x00,0x00,0x00,0x00},
    /* 99 'c' */ {0x00,0x00,0x00,0x00,0x00,0x7C,0xC6,0xC0,0xC0,0xC0,0xC6,0x7C,0x00,0x00,0x00,0x00},
    /*100 'd' */ {0x00,0x00,0x1C,0x0C,0x0C,0x3C,0x6C,0xCC,0xCC,0xCC,0xCC,0x76,0x00,0x00,0x00,0x00},
    /*101 'e' */ {0x00,0x00,0x00,0x00,0x00,0x7C,0xC6,0xFE,0xC0,0xC0,0xC6,0x7C,0x00,0x00,0x00,0x00},
    /*102 'f' */ {0x00,0x00,0x1C,0x36,0x32,0x30,0x78,0x30,0x30,0x30,0x30,0x78,0x00,0x00,0x00,0x00},
    /*103 'g' */ {0x00,0x00,0x00,0x00,0x00,0x76,0xCC,0xCC,0xCC,0xCC,0x7C,0x0C,0xCC,0x78,0x00,0x00},
    /*104 'h' */ {0x00,0x00,0xE0,0x60,0x60,0x6C,0x76,0x66,0x66,0x66,0x66,0xE6,0x00,0x00,0x00,0x00},
    /*105 'i' */ {0x00,0x00,0x18,0x18,0x00,0x38,0x18,0x18,0x18,0x18,0x18,0x3C,0x00,0x00,0x00,0x00},
    /*106 'j' */ {0x00,0x00,0x06,0x06,0x00,0x0E,0x06,0x06,0x06,0x06,0x06,0x06,0x66,0x3C,0x00,0x00},
    /*107 'k' */ {0x00,0x00,0xE0,0x60,0x60,0x66,0x6C,0x78,0x78,0x6C,0x66,0xE6,0x00,0x00,0x00,0x00},
    /*108 'l' */ {0x00,0x00,0x38,0x18,0x18,0x18,0x18,0x18,0x18,0x18,0x18,0x3C,0x00,0x00,0x00,0x00},
    /*109 'm' */ {0x00,0x00,0x00,0x00,0x00,0xE6,0xFF,0xDB,0xDB,0xDB,0xDB,0xDB,0x00,0x00,0x00,0x00},
    /*110 'n' */ {0x00,0x00,0x00,0x00,0x00,0xDC,0x66,0x66,0x66,0x66,0x66,0x66,0x00,0x00,0x00,0x00},
    /*111 'o' */ {0x00,0x00,0x00,0x00,0x00,0x7C,0xC6,0xC6,0xC6,0xC6,0xC6,0x7C,0x00,0x00,0x00,0x00},
    /*112 'p' */ {0x00,0x00,0x00,0x00,0x00,0xDC,0x66,0x66,0x66,0x66,0x7C,0x60,0x60,0xF0,0x00,0x00},
    /*113 'q' */ {0x00,0x00,0x00,0x00,0x00,0x76,0xCC,0xCC,0xCC,0xCC,0x7C,0x0C,0x0C,0x1E,0x00,0x00},
    /*114 'r' */ {0x00,0x00,0x00,0x00,0x00,0xDC,0x76,0x66,0x60,0x60,0x60,0xF0,0x00,0x00,0x00,0x00},
    /*115 's' */ {0x00,0x00,0x00,0x00,0x00,0x7C,0xC6,0x60,0x38,0x0C,0xC6,0x7C,0x00,0x00,0x00,0x00},
    /*116 't' */ {0x00,0x00,0x10,0x30,0x30,0xFC,0x30,0x30,0x30,0x30,0x36,0x1C,0x00,0x00,0x00,0x00},
    /*117 'u' */ {0x00,0x00,0x00,0x00,0x00,0xCC,0xCC,0xCC,0xCC,0xCC,0xCC,0x76,0x00,0x00,0x00,0x00},
    /*118 'v' */ {0x00,0x00,0x00,0x00,0x00,0xC6,0xC6,0xC6,0xC6,0x6C,0x38,0x10,0x00,0x00,0x00,0x00},
    /*119 'w' */ {0x00,0x00,0x00,0x00,0x00,0xC6,0xC6,0xD6,0xD6,0xD6,0xFE,0x6C,0x00,0x00,0x00,0x00},
    /*120 'x' */ {0x00,0x00,0x00,0x00,0x00,0xC6,0x6C,0x38,0x38,0x38,0x6C,0xC6,0x00,0x00,0x00,0x00},
    /*121 'y' */ {0x00,0x00,0x00,0x00,0x00,0xC6,0xC6,0xC6,0xC6,0xC6,0x7E,0x06,0x0C,0xF8,0x00,0x00},
    /*122 'z' */ {0x00,0x00,0x00,0x00,0x00,0xFE,0xCC,0x18,0x30,0x60,0xC6,0xFE,0x00,0x00,0x00,0x00},
    /*123 '{' */ {0x00,0x00,0x0E,0x18,0x18,0x18,0x70,0x18,0x18,0x18,0x18,0x0E,0x00,0x00,0x00,0x00},
    /*124 '|' */ {0x00,0x00,0x18,0x18,0x18,0x18,0x00,0x18,0x18,0x18,0x18,0x18,0x00,0x00,0x00,0x00},
    /*125 '}' */ {0x00,0x00,0x70,0x18,0x18,0x18,0x0E,0x18,0x18,0x18,0x18,0x70,0x00,0x00,0x00,0x00},
    /*126 '~' */ {0x00,0x00,0x76,0xDC,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00},
};

/* ── globals ── */

static EFI_SYSTEM_TABLE      *gST;
static EFI_BOOT_SERVICES     *gBS;
static EFI_RUNTIME_SERVICES  *gRS;

static EFI_GRAPHICS_OUTPUT_PROTOCOL *gGOP;
static UINT32  gScreenW, gScreenH;
static UINT32 *gFramebuf;
static UINTN   gPixelsPerLine;

static BootConfig gConfig;

/* ── pixel helpers ── */

static inline UINT8 r_(UINT32 c) { return (c >> 16) & 0xFF; }
static inline UINT8 g_(UINT32 c) { return (c >>  8) & 0xFF; }
static inline UINT8 b_(UINT32 c) { return  c        & 0xFF; }

static inline UINT32 rgb(UINT8 r, UINT8 g, UINT8 b) {
    return ((UINT32)r << 16) | ((UINT32)g << 8) | b;
}

static inline UINT32 lerp_color(UINT32 a, UINT32 ca, UINT32 cb) {
    UINT32 inv = 255 - a;
    return rgb(
        (UINT8)((r_(ca) * inv + r_(cb) * a) / 255),
        (UINT8)((g_(ca) * inv + g_(cb) * a) / 255),
        (UINT8)((b_(ca) * inv + b_(cb) * a) / 255)
    );
}

static void put_pixel(UINT32 x, UINT32 y, UINT32 color) {
    if (x < gScreenW && y < gScreenH)
        gFramebuf[y * gPixelsPerLine + x] = color;
}

static void fill_rect(UINT32 x, UINT32 y, UINT32 w, UINT32 h, UINT32 color) {
    for (UINT32 dy = 0; dy < h; dy++)
        for (UINT32 dx = 0; dx < w; dx++)
            put_pixel(x + dx, y + dy, color);
}

static void fill_rounded_rect(UINT32 x, UINT32 y, UINT32 w, UINT32 h,
                               UINT32 r, UINT32 color) {
    for (UINT32 dy = 0; dy < h; dy++) {
        for (UINT32 dx = 0; dx < w; dx++) {
            UINT32 cx, cy;
            BOOLEAN corner = FALSE;
            if (dx < r && dy < r)         { cx = r; cy = r; corner = TRUE; }
            else if (dx >= w-r && dy < r) { cx = w-r; cy = r; corner = TRUE; }
            else if (dx < r && dy >= h-r) { cx = r; cy = h-r; corner = TRUE; }
            else if (dx >= w-r && dy >= h-r) { cx = w-r; cy = h-r; corner = TRUE; }

            if (corner) {
                INTN ddx = (INTN)dx - (INTN)cx;
                INTN ddy = (INTN)dy - (INTN)cy;
                if ((UINTN)(ddx*ddx + ddy*ddy) > (UINTN)(r*r))
                    continue;
            }
            put_pixel(x + dx, y + dy, color);
        }
    }
}

/* ── gradient background ── */

static void draw_background(void) {
    for (UINT32 y = 0; y < gScreenH; y++) {
        UINT32 alpha = (y * 255) / (gScreenH > 1 ? gScreenH - 1 : 1);
        UINT32 c = lerp_color(alpha, COLOR_BG_TOP, COLOR_BG_BOTTOM);
        for (UINT32 x = 0; x < gScreenW; x++)
            gFramebuf[y * gPixelsPerLine + x] = c;
    }
}

/* ── text rendering ── */

static void draw_char(UINT32 x, UINT32 y, char ch, UINT32 color, UINT32 scale) {
    if (ch < 32 || ch > 126) ch = '?';
    const UINT8 *glyph = FONT_DATA[ch - 32];
    for (UINT32 row = 0; row < 16; row++) {
        UINT8 bits = glyph[row];
        for (UINT32 col = 0; col < 8; col++) {
            if (bits & (0x80 >> col)) {
                for (UINT32 sy = 0; sy < scale; sy++)
                    for (UINT32 sx = 0; sx < scale; sx++)
                        put_pixel(x + col*scale + sx, y + row*scale + sy, color);
            }
        }
    }
}

static void draw_string(UINT32 x, UINT32 y, const char *s, UINT32 color, UINT32 scale) {
    while (*s) {
        draw_char(x, y, *s, color, scale);
        x += 8 * scale;
        s++;
    }
}

static UINTN string_pixel_width(const char *s, UINT32 scale) {
    UINTN len = 0;
    while (s[len]) len++;
    return len * 8 * scale;
}

static void draw_string_centered(UINT32 y, const char *s, UINT32 color, UINT32 scale) {
    UINTN w = string_pixel_width(s, scale);
    UINT32 x = (gScreenW > w) ? (gScreenW - (UINT32)w) / 2 : 0;
    draw_string(x, y, s, color, scale);
}

/* ── wide-char to ASCII helper ── */

static void w2a(char *dst, const CHAR16 *src, UINTN max) {
    UINTN i;
    for (i = 0; i < max - 1 && src[i]; i++)
        dst[i] = (char)(src[i] & 0x7F);
    dst[i] = '\0';
}

/* ── config parser ── */

static BOOLEAN w_starts(const CHAR16 *line, const CHAR16 *prefix) {
    while (*prefix) {
        if (*line != *prefix) return FALSE;
        line++; prefix++;
    }
    return TRUE;
}

static void w_copy(CHAR16 *dst, const CHAR16 *src, UINTN max) {
    UINTN i;
    for (i = 0; i < max - 1 && src[i] && src[i] != '\n' && src[i] != '\r'; i++)
        dst[i] = src[i];
    dst[i] = 0;
}

static const CHAR16 *w_after_eq(const CHAR16 *line) {
    while (*line && *line != '=') line++;
    if (*line == '=') line++;
    return line;
}

static UINTN w_to_num(const CHAR16 *s) {
    UINTN val = 0;
    while (*s >= '0' && *s <= '9') {
        val = val * 10 + (*s - '0');
        s++;
    }
    return val;
}

static void trim_trailing(CHAR16 *s) {
    INTN i;
    for (i = 0; s[i]; i++) {}
    i--;
    while (i >= 0 && (s[i] == ' ' || s[i] == '\t' || s[i] == '\r' || s[i] == '\n'))
        s[i--] = 0;
}

static EFI_STATUS load_config(EFI_HANDLE image) {
    EFI_STATUS status;
    EFI_LOADED_IMAGE *loaded_image;
    EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *fs;
    EFI_FILE_PROTOCOL *root_dir, *cfg_file;
    CHAR8  *buf;
    CHAR16 *wbuf;
    UINTN  size;

    gConfig.timeout = DEFAULT_TIMEOUT;
    gConfig.default_entry = 0;
    gConfig.entry_count = 0;

    status = uefi_call_wrapper(gBS->HandleProtocol, 3,
        image, &LoadedImageProtocol, (VOID**)&loaded_image);
    if (EFI_ERROR(status)) return status;

    status = uefi_call_wrapper(gBS->HandleProtocol, 3,
        loaded_image->DeviceHandle, &FileSystemProtocol, (VOID**)&fs);
    if (EFI_ERROR(status)) return status;

    status = uefi_call_wrapper(fs->OpenVolume, 2, fs, &root_dir);
    if (EFI_ERROR(status)) return status;

    status = uefi_call_wrapper(root_dir->Open, 5,
        root_dir, &cfg_file, CONFIG_PATH, EFI_FILE_MODE_READ, 0);
    if (EFI_ERROR(status)) {
        uefi_call_wrapper(root_dir->Close, 1, root_dir);
        return status;
    }

    EFI_FILE_INFO *info;
    UINTN info_size = sizeof(EFI_FILE_INFO) + 256 * sizeof(CHAR16);
    status = uefi_call_wrapper(gBS->AllocatePool, 3,
        EfiLoaderData, info_size, (VOID**)&info);
    if (EFI_ERROR(status)) goto close;

    status = uefi_call_wrapper(cfg_file->GetInfo, 4,
        cfg_file, &GenericFileInfo, &info_size, info);
    if (EFI_ERROR(status)) {
        uefi_call_wrapper(gBS->FreePool, 1, info);
        goto close;
    }

    size = (UINTN)info->FileSize;
    uefi_call_wrapper(gBS->FreePool, 1, info);

    status = uefi_call_wrapper(gBS->AllocatePool, 3,
        EfiLoaderData, size + 2, (VOID**)&buf);
    if (EFI_ERROR(status)) goto close;

    status = uefi_call_wrapper(cfg_file->Read, 3, cfg_file, &size, buf);
    if (EFI_ERROR(status)) {
        uefi_call_wrapper(gBS->FreePool, 1, buf);
        goto close;
    }
    buf[size] = 0;

    /* convert ASCII to CHAR16 for parsing */
    status = uefi_call_wrapper(gBS->AllocatePool, 3,
        EfiLoaderData, (size + 1) * sizeof(CHAR16), (VOID**)&wbuf);
    if (EFI_ERROR(status)) {
        uefi_call_wrapper(gBS->FreePool, 1, buf);
        goto close;
    }
    for (UINTN i = 0; i <= size; i++)
        wbuf[i] = (CHAR16)(UINT8)buf[i];
    uefi_call_wrapper(gBS->FreePool, 1, buf);

    /* parse line by line */
    CHAR16 *p = wbuf;
    BootEntry *cur = NULL;

    while (*p) {
        CHAR16 line[MAX_LINE_LEN];
        UINTN li = 0;
        while (*p && *p != '\n' && li < MAX_LINE_LEN - 1)
            line[li++] = *p++;
        line[li] = 0;
        if (*p == '\n') p++;

        trim_trailing(line);
        if (line[0] == '#' || line[0] == 0) continue;

        if (w_starts(line, L"timeout=")) {
            gConfig.timeout = w_to_num(w_after_eq(line));
        } else if (w_starts(line, L"default=")) {
            gConfig.default_entry = w_to_num(w_after_eq(line));
        } else if (w_starts(line, L"[entry]")) {
            if (gConfig.entry_count < MAX_ENTRIES) {
                cur = &gConfig.entries[gConfig.entry_count++];
                cur->title[0] = 0;
                cur->kernel[0] = 0;
                cur->initrd[0] = 0;
                cur->cmdline[0] = 0;
                cur->chainload[0] = 0;
                cur->type = ENTRY_KERNEL;
            } else {
                cur = NULL;
            }
        } else if (cur) {
            if (w_starts(line, L"title=")) {
                w_copy(cur->title, w_after_eq(line), MAX_TITLE_LEN);
            } else if (w_starts(line, L"kernel=")) {
                w_copy(cur->kernel, w_after_eq(line), MAX_PATH_LEN);
            } else if (w_starts(line, L"initrd=")) {
                w_copy(cur->initrd, w_after_eq(line), MAX_PATH_LEN);
            } else if (w_starts(line, L"cmdline=")) {
                w_copy(cur->cmdline, w_after_eq(line), MAX_CMDLINE_LEN);
            } else if (w_starts(line, L"chainload=")) {
                w_copy(cur->chainload, w_after_eq(line), MAX_PATH_LEN);
                cur->type = ENTRY_CHAINLOAD;
            } else if (w_starts(line, L"action=reboot")) {
                cur->type = ENTRY_REBOOT;
            } else if (w_starts(line, L"action=shutdown")) {
                cur->type = ENTRY_SHUTDOWN;
            } else if (w_starts(line, L"action=firmware")) {
                cur->type = ENTRY_FIRMWARE;
            }
        }
    }

    uefi_call_wrapper(gBS->FreePool, 1, wbuf);

close:
    uefi_call_wrapper(cfg_file->Close, 1, cfg_file);
    uefi_call_wrapper(root_dir->Close, 1, root_dir);
    return EFI_SUCCESS;
}

/* ── menu drawing ── */

#define MENU_X_PAD   80
#define MENU_Y_START_FRAC  35   /* percent from top */
#define ENTRY_HEIGHT 48
#define ENTRY_GAP    4
#define CARD_RADIUS  12

static void draw_menu(UINTN selected) {
    draw_background();

    /* header: "HARMONY" */
    UINT32 header_y = gScreenH / 10;
    draw_string_centered(header_y, "H A R M O N Y", COLOR_ACCENT, 4);
    draw_string_centered(header_y + 70, "Boot Manager", COLOR_TEXT_DIM, 2);

    /* version */
    draw_string(gScreenW - 160, gScreenH - 30, "Harmony Boot v1.0", COLOR_TEXT_DIM, 1);

    /* menu entries */
    UINT32 menu_x = MENU_X_PAD;
    UINT32 menu_w = gScreenW - 2 * MENU_X_PAD;
    UINT32 menu_y = (gScreenH * MENU_Y_START_FRAC) / 100;

    for (UINTN i = 0; i < gConfig.entry_count; i++) {
        UINT32 ey = menu_y + (UINT32)(i * (ENTRY_HEIGHT + ENTRY_GAP));
        UINT32 bg_color;
        UINT32 txt_color;

        if (i == selected) {
            bg_color = COLOR_HIGHLIGHT;
            txt_color = COLOR_TEXT_BRIGHT;
        } else {
            bg_color = 0x00142238;
            txt_color = COLOR_TEXT_NORMAL;
        }

        fill_rounded_rect(menu_x, ey, menu_w, ENTRY_HEIGHT, CARD_RADIUS, bg_color);

        if (i == selected) {
            /* accent bar on the left */
            fill_rect(menu_x, ey + 8, 4, ENTRY_HEIGHT - 16, COLOR_ACCENT);
        }

        /* entry icon indicator */
        char icon = ' ';
        switch (gConfig.entries[i].type) {
            case ENTRY_KERNEL:    icon = '>'; break;
            case ENTRY_CHAINLOAD: icon = '#'; break;
            case ENTRY_REBOOT:    icon = 'R'; break;
            case ENTRY_SHUTDOWN:  icon = 'P'; break;
            case ENTRY_FIRMWARE:  icon = 'F'; break;
        }
        char icon_str[2] = {icon, 0};
        draw_string(menu_x + 20, ey + 16, icon_str, COLOR_ACCENT, 2);

        /* title text */
        char title_a[MAX_TITLE_LEN];
        w2a(title_a, gConfig.entries[i].title, MAX_TITLE_LEN);
        draw_string(menu_x + 52, ey + 16, title_a, txt_color, 2);
    }
}

static void draw_countdown(UINTN seconds_left) {
    char buf[48];
    UINT32 by = gScreenH - 60;
    /* clear previous countdown area */
    fill_rect(0, by, gScreenW, 24, 0);
    /* redraw background strip */
    for (UINT32 x = 0; x < gScreenW; x++) {
        UINT32 alpha = (by * 255) / (gScreenH > 1 ? gScreenH - 1 : 1);
        UINT32 c = lerp_color(alpha, COLOR_BG_TOP, COLOR_BG_BOTTOM);
        for (UINT32 dy = 0; dy < 24; dy++)
            put_pixel(x, by + dy, c);
    }

    char *p = buf;
    const char *prefix = "Auto-boot in ";
    while (*prefix) *p++ = *prefix++;
    *p++ = '0' + (char)(seconds_left % 10);
    if (seconds_left >= 10) {
        char tens = '0' + (char)(seconds_left / 10);
        /* shift the digit */
        p[-1] = p[-1]; /* units stays */
        char tmp = p[-1];
        p[-1] = tens;
        *p++ = tmp;
    }
    *p++ = 's';
    *p = '\0';

    draw_string_centered(by, buf, COLOR_TEXT_DIM, 1);
}

static void draw_error(const char *msg) {
    UINT32 ey = gScreenH - 100;
    UINT32 w = (UINT32)string_pixel_width(msg, 2) + 40;
    UINT32 x = (gScreenW > w) ? (gScreenW - w) / 2 : 0;
    fill_rounded_rect(x, ey, w, 36, 8, 0x00400000);
    draw_string(x + 20, ey + 10, msg, COLOR_ERROR, 2);
}

/* ── boot actions ── */

static EFI_STATUS load_file(EFI_HANDLE image, const CHAR16 *path,
                             VOID **buffer, UINTN *buf_size) {
    EFI_STATUS status;
    EFI_LOADED_IMAGE *loaded_image;
    EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *fs;
    EFI_FILE_PROTOCOL *root_dir, *file;

    status = uefi_call_wrapper(gBS->HandleProtocol, 3,
        image, &LoadedImageProtocol, (VOID**)&loaded_image);
    if (EFI_ERROR(status)) return status;

    status = uefi_call_wrapper(gBS->HandleProtocol, 3,
        loaded_image->DeviceHandle, &FileSystemProtocol, (VOID**)&fs);
    if (EFI_ERROR(status)) return status;

    status = uefi_call_wrapper(fs->OpenVolume, 2, fs, &root_dir);
    if (EFI_ERROR(status)) return status;

    status = uefi_call_wrapper(root_dir->Open, 5,
        root_dir, &file, (CHAR16*)path, EFI_FILE_MODE_READ, 0);
    if (EFI_ERROR(status)) {
        uefi_call_wrapper(root_dir->Close, 1, root_dir);
        return status;
    }

    EFI_FILE_INFO *info;
    UINTN info_size = sizeof(EFI_FILE_INFO) + 256 * sizeof(CHAR16);
    status = uefi_call_wrapper(gBS->AllocatePool, 3,
        EfiLoaderData, info_size, (VOID**)&info);
    if (EFI_ERROR(status)) goto close;

    status = uefi_call_wrapper(file->GetInfo, 4,
        file, &GenericFileInfo, &info_size, info);
    if (EFI_ERROR(status)) {
        uefi_call_wrapper(gBS->FreePool, 1, info);
        goto close;
    }

    *buf_size = (UINTN)info->FileSize;
    uefi_call_wrapper(gBS->FreePool, 1, info);

    status = uefi_call_wrapper(gBS->AllocatePool, 3,
        EfiLoaderData, *buf_size, buffer);
    if (EFI_ERROR(status)) goto close;

    status = uefi_call_wrapper(file->Read, 3, file, buf_size, *buffer);
    if (EFI_ERROR(status)) {
        uefi_call_wrapper(gBS->FreePool, 1, *buffer);
        *buffer = NULL;
    }

close:
    uefi_call_wrapper(file->Close, 1, file);
    uefi_call_wrapper(root_dir->Close, 1, root_dir);
    return status;
}

static EFI_STATUS boot_chainload(EFI_HANDLE image, BootEntry *entry) {
    EFI_STATUS status;
    EFI_LOADED_IMAGE *loaded_image;
    EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *fs;
    EFI_DEVICE_PATH_PROTOCOL *dp;
    EFI_HANDLE child;

    status = uefi_call_wrapper(gBS->HandleProtocol, 3,
        image, &LoadedImageProtocol, (VOID**)&loaded_image);
    if (EFI_ERROR(status)) return status;

    dp = FileDevicePath(loaded_image->DeviceHandle, entry->chainload);
    if (!dp) return EFI_NOT_FOUND;

    status = uefi_call_wrapper(gBS->LoadImage, 6,
        FALSE, image, dp, NULL, 0, &child);
    FreePool(dp);
    if (EFI_ERROR(status)) return status;

    return uefi_call_wrapper(gBS->StartImage, 3, child, NULL, NULL);
}

static EFI_STATUS boot_kernel(EFI_HANDLE image, BootEntry *entry) {
    EFI_STATUS status;
    EFI_LOADED_IMAGE *loaded_image;
    EFI_DEVICE_PATH_PROTOCOL *dp;
    EFI_HANDLE child;

    status = uefi_call_wrapper(gBS->HandleProtocol, 3,
        image, &LoadedImageProtocol, (VOID**)&loaded_image);
    if (EFI_ERROR(status)) return status;

    /* load kernel as EFI application (EFI stub kernel) */
    dp = FileDevicePath(loaded_image->DeviceHandle, entry->kernel);
    if (!dp) return EFI_NOT_FOUND;

    status = uefi_call_wrapper(gBS->LoadImage, 6,
        FALSE, image, dp, NULL, 0, &child);
    FreePool(dp);
    if (EFI_ERROR(status)) return status;

    /* set command line on the loaded image */
    EFI_LOADED_IMAGE *child_image;
    status = uefi_call_wrapper(gBS->HandleProtocol, 3,
        child, &LoadedImageProtocol, (VOID**)&child_image);
    if (!EFI_ERROR(status) && entry->cmdline[0]) {
        /* build cmdline: "kernel_path cmdline_args" */
        UINTN klen = 0, clen = 0;
        while (entry->kernel[klen]) klen++;
        while (entry->cmdline[clen]) clen++;

        UINTN total = klen + 1 + clen + 1;
        CHAR16 *opts;
        status = uefi_call_wrapper(gBS->AllocatePool, 3,
            EfiLoaderData, total * sizeof(CHAR16), (VOID**)&opts);
        if (!EFI_ERROR(status)) {
            UINTN oi = 0;
            for (UINTN i = 0; i < klen; i++) opts[oi++] = entry->kernel[i];
            opts[oi++] = ' ';
            for (UINTN i = 0; i < clen; i++) opts[oi++] = entry->cmdline[i];
            opts[oi] = 0;

            /* append initrd if present */
            if (entry->initrd[0]) {
                UINTN ilen = 0;
                while (entry->initrd[ilen]) ilen++;
                UINTN new_total = oi + 9 + ilen + 1; /* " initrd=" + path */
                CHAR16 *new_opts;
                status = uefi_call_wrapper(gBS->AllocatePool, 3,
                    EfiLoaderData, new_total * sizeof(CHAR16), (VOID**)&new_opts);
                if (!EFI_ERROR(status)) {
                    UINTN ni = 0;
                    for (UINTN i = 0; i < oi; i++) new_opts[ni++] = opts[i];
                    const CHAR16 *initrd_pfx = L" initrd=";
                    while (*initrd_pfx) new_opts[ni++] = *initrd_pfx++;
                    for (UINTN i = 0; i < ilen; i++) new_opts[ni++] = entry->initrd[i];
                    new_opts[ni] = 0;
                    uefi_call_wrapper(gBS->FreePool, 1, opts);
                    opts = new_opts;
                    oi = ni;
                }
            }

            child_image->LoadOptions = opts;
            child_image->LoadOptionsSize = (UINT32)((oi + 1) * sizeof(CHAR16));
        }
    }

    return uefi_call_wrapper(gBS->StartImage, 3, child, NULL, NULL);
}

static void do_reboot(void) {
    uefi_call_wrapper(gRS->ResetSystem, 4, EfiResetCold, EFI_SUCCESS, 0, NULL);
}

static void do_shutdown(void) {
    uefi_call_wrapper(gRS->ResetSystem, 4, EfiResetShutdown, EFI_SUCCESS, 0, NULL);
}

static void do_firmware(void) {
    UINT64 os_indication = EFI_OS_INDICATIONS_BOOT_TO_FW_UI;
    UINTN size = sizeof(os_indication);
    uefi_call_wrapper(gRS->SetVariable, 5,
        L"OsIndications", &GlobalVariable,
        EFI_VARIABLE_NON_VOLATILE | EFI_VARIABLE_BOOTSERVICE_ACCESS |
        EFI_VARIABLE_RUNTIME_ACCESS,
        size, &os_indication);
    do_reboot();
}

static EFI_STATUS boot_entry(EFI_HANDLE image, UINTN idx) {
    if (idx >= gConfig.entry_count) return EFI_INVALID_PARAMETER;
    BootEntry *e = &gConfig.entries[idx];

    switch (e->type) {
        case ENTRY_REBOOT:    do_reboot();  return EFI_SUCCESS;
        case ENTRY_SHUTDOWN:  do_shutdown(); return EFI_SUCCESS;
        case ENTRY_FIRMWARE:  do_firmware(); return EFI_SUCCESS;
        case ENTRY_CHAINLOAD: return boot_chainload(image, e);
        case ENTRY_KERNEL:    return boot_kernel(image, e);
    }
    return EFI_UNSUPPORTED;
}

/* ── input handling ── */

typedef enum { KEY_NONE, KEY_UP, KEY_DOWN, KEY_ENTER, KEY_OTHER } KeyAction;

static KeyAction read_key(void) {
    EFI_INPUT_KEY key;
    EFI_STATUS status;

    status = uefi_call_wrapper(gST->ConIn->ReadKeyStroke, 2, gST->ConIn, &key);
    if (EFI_ERROR(status)) return KEY_NONE;

    if (key.ScanCode == SCAN_UP)   return KEY_UP;
    if (key.ScanCode == SCAN_DOWN) return KEY_DOWN;
    if (key.UnicodeChar == CHAR_CARRIAGE_RETURN || key.UnicodeChar == CHAR_LINEFEED)
        return KEY_ENTER;
    return KEY_OTHER;
}

/* ── wait with timeout (1-second granularity) ── */

static KeyAction wait_key_timeout(UINTN timeout_secs) {
    EFI_EVENT timer;
    EFI_STATUS status;

    status = uefi_call_wrapper(gBS->CreateEvent, 5,
        EVT_TIMER, 0, NULL, NULL, &timer);
    if (EFI_ERROR(status)) return KEY_NONE;

    /* one-second period */
    uefi_call_wrapper(gBS->SetTimer, 3,
        timer, TimerPeriodic, 10000000ULL); /* 1 second in 100ns units */

    for (UINTN remaining = timeout_secs; remaining > 0; ) {
        draw_countdown(remaining);

        EFI_EVENT events[2];
        events[0] = gST->ConIn->WaitForKey;
        events[1] = timer;
        UINTN index;

        status = uefi_call_wrapper(gBS->WaitForEvent, 3, 2, events, &index);
        if (EFI_ERROR(status)) break;

        if (index == 0) {
            /* key pressed — cancel timer and return */
            uefi_call_wrapper(gBS->CloseEvent, 1, timer);
            return read_key();
        }
        /* timer tick */
        remaining--;
    }

    uefi_call_wrapper(gBS->CloseEvent, 1, timer);
    return KEY_NONE; /* timeout expired */
}

/* ── init framebuffer ── */

static EFI_STATUS init_gop(void) {
    EFI_STATUS status;
    EFI_GUID gop_guid = EFI_GRAPHICS_OUTPUT_PROTOCOL_GUID;

    status = uefi_call_wrapper(gBS->LocateProtocol, 3,
        &gop_guid, NULL, (VOID**)&gGOP);
    if (EFI_ERROR(status)) return status;

    gScreenW = gGOP->Mode->Info->HorizontalResolution;
    gScreenH = gGOP->Mode->Info->VerticalResolution;
    gPixelsPerLine = gGOP->Mode->Info->PixelsPerScanLine;
    gFramebuf = (UINT32*)(UINTN)gGOP->Mode->FrameBufferBase;

    return EFI_SUCCESS;
}

/* ── entry point ── */

EFI_STATUS EFIAPI efi_main(EFI_HANDLE image, EFI_SYSTEM_TABLE *systab) {
    EFI_STATUS status;

    InitializeLib(image, systab);
    gST = systab;
    gBS = systab->BootServices;
    gRS = systab->RuntimeServices;

    /* hide firmware cursor */
    uefi_call_wrapper(gST->ConOut->EnableCursor, 2, gST->ConOut, FALSE);

    status = init_gop();
    if (EFI_ERROR(status)) {
        Print(L"Harmony Boot: no framebuffer (%r)\n", status);
        Print(L"Press any key...\n");
        uefi_call_wrapper(gBS->WaitForEvent, 3, 1,
            &gST->ConIn->WaitForKey, &(UINTN){0});
        return status;
    }

    status = load_config(image);
    if (EFI_ERROR(status) || gConfig.entry_count == 0) {
        draw_background();
        draw_string_centered(gScreenH / 2 - 20,
            "Harmony Boot: no boot.cfg found", COLOR_ERROR, 2);
        draw_string_centered(gScreenH / 2 + 20,
            "Place boot.cfg at \\EFI\\harmony\\boot.cfg", COLOR_TEXT_DIM, 1);
        uefi_call_wrapper(gBS->WaitForEvent, 3, 1,
            &gST->ConIn->WaitForKey, &(UINTN){0});
        return EFI_NOT_FOUND;
    }

    UINTN selected = gConfig.default_entry;
    if (selected >= gConfig.entry_count) selected = 0;

    /* initial draw + countdown */
    draw_menu(selected);
    KeyAction first_key = wait_key_timeout(gConfig.timeout);

    if (first_key == KEY_NONE) {
        /* timeout: auto-boot default */
        status = boot_entry(image, selected);
        if (EFI_ERROR(status)) {
            draw_error("Boot failed");
            uefi_call_wrapper(gBS->Stall, 1, 3000000);
        }
        return status;
    }

    /* process the first keypress */
    if (first_key == KEY_UP && selected > 0) selected--;
    else if (first_key == KEY_DOWN && selected < gConfig.entry_count - 1) selected++;
    else if (first_key == KEY_ENTER) {
        status = boot_entry(image, selected);
        if (EFI_ERROR(status)) {
            draw_menu(selected);
            draw_error("Boot failed — press a key");
            uefi_call_wrapper(gBS->WaitForEvent, 3, 1,
                &gST->ConIn->WaitForKey, &(UINTN){0});
            read_key();
        }
    }

    /* interactive loop (no more timeout) */
    for (;;) {
        draw_menu(selected);

        uefi_call_wrapper(gBS->WaitForEvent, 3, 1,
            &gST->ConIn->WaitForKey, &(UINTN){0});
        KeyAction k = read_key();

        if (k == KEY_UP && selected > 0) {
            selected--;
        } else if (k == KEY_DOWN && selected < gConfig.entry_count - 1) {
            selected++;
        } else if (k == KEY_ENTER) {
            status = boot_entry(image, selected);
            if (EFI_ERROR(status)) {
                draw_menu(selected);
                draw_error("Boot failed — press a key");
                uefi_call_wrapper(gBS->WaitForEvent, 3, 1,
                    &gST->ConIn->WaitForKey, &(UINTN){0});
                read_key();
            }
        }
    }

    return EFI_SUCCESS;
}
