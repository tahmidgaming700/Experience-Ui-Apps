/*
 * altura-brandglass - Altura OS brand-aware glass boot splash renderer.
 *
 * Reads the boot logo that the PC's own firmware published in the ACPI BGRT table
 * (/sys/firmware/acpi/bgrt/image, a BMP) and the DMI identity strings, and renders the
 * pieces of the "altura-glass" Plymouth theme:
 *
 *   <out>/plymouth/background.png      full-screen dark gradient, tinted by the logo colour
 *   <out>/plymouth/card.png            frosted glass card with edge light and drop shadow
 *   <out>/plymouth/logo.png            firmware logo (background keyed out) or the Altura OS mark
 *   <out>/plymouth/sheen-NN.png        light sweep frames, masked to the card
 *   <out>/plymouth/entry.png, bullet.png, progress-track.png, progress-fill.png
 *   <out>/brand.json                   what was found (vendor, product, logo source, ...)
 *
 * Altura OS ships no logo of any other company: the logo comes from the running PC's own
 * firmware at boot. Everything read from firmware is treated as untrusted input.
 *
 * Only libc and libm. PNG output uses a small LZ77 + fixed-Huffman deflate written here;
 * PNG input (for the fallback mark) uses a small inflate written here.
 *
 * SPDX-License-Identifier: GPL-2.0-or-later
 */
#define _GNU_SOURCE
#include <ctype.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <math.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define BG_VERSION "1.0"
#define MAX_DIM 4096                       /* absurd-size limit for firmware images */
#define MAX_PIXELS ((uint64_t)3840 * 2400) /* largest logo decoded (a full-screen 4K BGRT fits) */
#define BYTES_PER_PIXEL_PEAK 16            /* measured peak memory per decoded pixel (float RGBA) */
#define MAX_FILE ((size_t)72 << 20)        /* largest file we are willing to read */
#define MAX_RENDER_W 1920
#define MAX_RENDER_H 1080
#define DEFAULT_FRAMES 24
#define DEFAULT_BUDGET_MS 1500 /* slow CPU: fewer sheen frames so that the whole run stays about this long */
#define MIN_ADAPTED_FRAMES 4
#define MAX_FRAMES 60

/* ------------------------------------------------------------------------------------------ */
/* small helpers                                                                              */
/* ------------------------------------------------------------------------------------------ */

static int g_quiet = 0;
/* Pixel limit for decoded images: MAX_PIXELS, lowered at start so that decoding needs at most a
 * quarter of MemAvailable (early boot on small-RAM PCs must not run out of memory). */
static uint64_t g_max_pixels = MAX_PIXELS;

static void logmsg(const char *fmt, ...)
{
	va_list ap;
	if (g_quiet)
		return;
	va_start(ap, fmt);
	fputs("altura-brandglass: ", stderr);
	vfprintf(stderr, fmt, ap);
	fputc('\n', stderr);
	va_end(ap);
}

static float clampf(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }
static float mixf(float a, float b, float t) { return a + (b - a) * t; }
static float smoothstepf(float e0, float e1, float x)
{
	float t = clampf((x - e0) / (e1 - e0), 0.0f, 1.0f);
	return t * t * (3.0f - 2.0f * t);
}

static void *xcalloc(size_t n, size_t sz)
{
	if (n == 0 || sz == 0)
		return calloc(1, 1);
	if (n > SIZE_MAX / sz)
		return NULL;
	return calloc(n, sz);
}

typedef struct {
	float r, g, b;
} rgb_t;

static rgb_t hexrgb(unsigned v)
{
	rgb_t c = {((v >> 16) & 255) / 255.0f, ((v >> 8) & 255) / 255.0f, (v & 255) / 255.0f};
	return c;
}

/* Altura OS palette (altura/branding/palette.json) */
#define PAL_DEEP 0x0A0F24
#define PAL_NIGHT 0x141B3D
#define PAL_INDIGO 0x2B2F7A
#define PAL_SKY 0x3D8BFF
#define PAL_CYAN 0x3CD6E8
#define PAL_VIOLET 0x8B5CF6
#define PAL_SNOW 0xF4F6FF

/* ------------------------------------------------------------------------------------------ */
/* file input                                                                                 */
/* ------------------------------------------------------------------------------------------ */

/* Reads at most max bytes. Returns NULL on error or when the file is larger than max. */
static uint8_t *read_file(const char *path, size_t max, size_t *len_out)
{
	int fd = open(path, O_RDONLY | O_CLOEXEC);
	size_t cap = 65536, len = 0;
	uint8_t *buf;
	if (fd < 0)
		return NULL;
	buf = malloc(cap);
	if (!buf) {
		close(fd);
		return NULL;
	}
	for (;;) {
		ssize_t n;
		if (len == cap) {
			uint8_t *nb;
			if (cap >= max + 1) {
				free(buf);
				close(fd);
				return NULL; /* too big */
			}
			cap = cap * 2 > max + 1 ? max + 1 : cap * 2;
			nb = realloc(buf, cap);
			if (!nb) {
				free(buf);
				close(fd);
				return NULL;
			}
			buf = nb;
		}
		n = read(fd, buf + len, cap - len);
		if (n < 0) {
			if (errno == EINTR)
				continue;
			free(buf);
			close(fd);
			return NULL;
		}
		if (n == 0)
			break;
		len += (size_t)n;
		if (len > max) {
			free(buf);
			close(fd);
			return NULL;
		}
	}
	close(fd);
	*len_out = len;
	return buf;
}

/* First line of a small text file, printable ASCII only, trimmed, whitespace collapsed. */
static int read_text(const char *dir, const char *name, char *out, size_t outsz)
{
	char path[PATH_MAX];
	uint8_t buf[4096];
	size_t len = 0, i, o = 0;
	ssize_t n;
	int space = 0, fd;
	out[0] = '\0';
	if (snprintf(path, sizeof path, "%s/%s", dir, name) >= (int)sizeof path)
		return -1;
	fd = open(path, O_RDONLY | O_CLOEXEC);
	if (fd < 0)
		return -1;
	/* only the beginning matters; longer files are cut, not rejected */
	while (len < sizeof buf && (n = read(fd, buf + len, sizeof buf - len)) != 0) {
		if (n < 0) {
			if (errno == EINTR)
				continue;
			close(fd);
			return -1;
		}
		len += (size_t)n;
	}
	close(fd);
	for (i = 0; i < len && o + 1 < outsz; i++) {
		uint8_t c = buf[i];
		if (c == '\n' || c == '\r' || c == 0)
			break;
		if (c == ' ' || c == '\t') {
			space = 1;
			continue;
		}
		if (c < 0x20 || c >= 0x7f)
			continue; /* drop control and non-ASCII bytes */
		if (space && o > 0 && o + 2 < outsz)
			out[o++] = ' ';
		space = 0;
		out[o++] = (char)c;
	}
	out[o] = '\0';
	return 0;
}

static int read_long(const char *dir, const char *name, long *v)
{
	char s[64], *end;
	long r;
	if (read_text(dir, name, s, sizeof s) < 0 || !s[0])
		return -1;
	errno = 0;
	r = strtol(s, &end, 0);
	if (errno || end == s)
		return -1;
	*v = r;
	return 0;
}

/* ------------------------------------------------------------------------------------------ */
/* images: premultiplied RGBA float                                                           */
/* ------------------------------------------------------------------------------------------ */

typedef struct {
	int w, h;
	float *px; /* w*h*4, premultiplied, 0..1 */
} img_t;

static int img_alloc(img_t *im, int w, int h)
{
	im->w = w;
	im->h = h;
	im->px = NULL;
	if (w <= 0 || h <= 0 || w > 16384 || h > 16384)
		return -1;
	im->px = xcalloc((size_t)w * (size_t)h, 4 * sizeof(float));
	return im->px ? 0 : -1;
}

static void img_free(img_t *im)
{
	free(im->px);
	im->px = NULL;
	im->w = im->h = 0;
}

/* ------------------------------------------------------------------------------------------ */
/* BMP decoder (BGRT image). Untrusted input: every size is checked.                          */
/* ------------------------------------------------------------------------------------------ */

static uint32_t le32(const uint8_t *p) { return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24; }
static uint16_t le16(const uint8_t *p) { return (uint16_t)(p[0] | p[1] << 8); }
static uint32_t be32(const uint8_t *p) { return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | (uint32_t)p[3]; }

static int mask_shift(uint32_t m, int *shift, int *bits)
{
	int s = 0, b = 0;
	if (!m) {
		*shift = 0;
		*bits = 0;
		return 0;
	}
	while (!(m & 1)) {
		m >>= 1;
		s++;
	}
	while (m & 1) {
		m >>= 1;
		b++;
	}
	if (m)
		return -1; /* non-contiguous mask */
	*shift = s;
	*bits = b;
	return 0;
}

static float mask_get(uint32_t v, uint32_t m, int shift, int bits)
{
	uint32_t max;
	if (!m || bits == 0)
		return 0.0f;
	max = bits >= 32 ? 0xffffffffu : ((1u << bits) - 1u);
	return (float)((v & m) >> shift) / (float)max;
}

typedef struct {
	int bpp;
	int top_down;
	int has_alpha;
	int w, h;
} bmp_info_t;

static const char *bmp_decode(const uint8_t *buf, size_t len, img_t *out, bmp_info_t *info)
{
	uint32_t off, hsz, comp = 0, ncolors = 0;
	int32_t w, h;
	int bpp, top_down = 0, y, x;
	uint64_t stride, need;
	uint32_t rm = 0, gm = 0, bm = 0, am = 0;
	int rs = 0, rb = 0, gs = 0, gb = 0, bs = 0, bb = 0, as = 0, ab = 0;
	const uint8_t *pal = NULL;
	uint32_t palsz = 0, pal_entry = 4;
	int any_alpha = 0;

	memset(out, 0, sizeof *out);
	if (len < 26)
		return "bmp-truncated";
	if (buf[0] != 'B' || buf[1] != 'M')
		return "bmp-bad-magic";
	off = le32(buf + 10);
	hsz = le32(buf + 14);
	if (hsz == 12) { /* BITMAPCOREHEADER */
		w = le16(buf + 18);
		h = le16(buf + 20);
		bpp = le16(buf + 24);
		pal_entry = 3;
	} else if (hsz >= 40 && hsz <= 1024) {
		if (len < 14 + (size_t)hsz)
			return "bmp-truncated";
		w = (int32_t)le32(buf + 18);
		h = (int32_t)le32(buf + 22);
		if (le16(buf + 26) != 1)
			return "bmp-bad-planes";
		bpp = le16(buf + 28);
		comp = le32(buf + 30);
		ncolors = le32(buf + 46);
		if (comp == 3 || comp == 6) { /* BI_BITFIELDS / BI_ALPHABITFIELDS */
			if (hsz >= 52) {
				rm = le32(buf + 54);
				gm = le32(buf + 58);
				bm = le32(buf + 62);
				if (hsz >= 56)
					am = le32(buf + 66);
			} else {
				if (len < 14 + (size_t)hsz + 12)
					return "bmp-truncated";
				rm = le32(buf + 14 + hsz);
				gm = le32(buf + 14 + hsz + 4);
				bm = le32(buf + 14 + hsz + 8);
			}
		} else if (comp != 0) {
			return "bmp-unsupported-compression";
		} else if (hsz >= 56 && bpp == 32) {
			/* V3+ header with BI_RGB: alpha mask may still be declared */
			am = le32(buf + 66);
		}
	} else {
		return "bmp-bad-header";
	}
	if (h == INT32_MIN || w <= 0 || h == 0)
		return "bmp-bad-size";
	if (h < 0) {
		top_down = 1;
		h = -h;
	}
	if (w > MAX_DIM || h > MAX_DIM || (uint64_t)w * (uint64_t)h > g_max_pixels)
		return "bmp-too-large";
	if (bpp != 1 && bpp != 4 && bpp != 8 && bpp != 16 && bpp != 24 && bpp != 32)
		return "bmp-unsupported-depth";
	if ((comp == 3 || comp == 6) && bpp != 16 && bpp != 32)
		return "bmp-bad-bitfields";
	if (bpp == 16 && comp == 0) {
		rm = 0x7c00;
		gm = 0x03e0;
		bm = 0x001f;
	}
	if (bpp == 32 && comp == 0) {
		rm = 0x00ff0000;
		gm = 0x0000ff00;
		bm = 0x000000ff;
	}
	if (bpp == 16 || bpp == 32) {
		if (mask_shift(rm, &rs, &rb) || mask_shift(gm, &gs, &gb) || mask_shift(bm, &bs, &bb) ||
		    mask_shift(am, &as, &ab))
			return "bmp-bad-bitfields";
		if (!rm || !gm || !bm)
			return "bmp-bad-bitfields";
	}
	if (bpp <= 8) {
		uint64_t pstart = 14 + (uint64_t)hsz;
		palsz = ncolors ? ncolors : (1u << bpp);
		if (palsz > (1u << bpp))
			palsz = 1u << bpp;
		if (pal_entry == 3 && hsz != 12)
			pal_entry = 4;
		if (pstart + (uint64_t)palsz * pal_entry > len)
			return "bmp-truncated";
		pal = buf + pstart;
	}
	stride = (((uint64_t)w * (uint64_t)bpp + 31) / 32) * 4;
	need = (uint64_t)off + stride * (uint64_t)h;
	if (off < 14 + (uint64_t)hsz || need > len)
		return "bmp-truncated";
	if (img_alloc(out, w, h) < 0)
		return "out-of-memory";

	for (y = 0; y < h; y++) {
		const uint8_t *row = buf + off + stride * (uint64_t)(top_down ? y : (h - 1 - y));
		float *dst = out->px + (size_t)y * (size_t)w * 4;
		for (x = 0; x < w; x++) {
			float r, g, b, a = 1.0f;
			if (bpp <= 8) {
				unsigned idx;
				if (bpp == 8)
					idx = row[x];
				else if (bpp == 4)
					idx = (row[x >> 1] >> ((x & 1) ? 0 : 4)) & 15;
				else
					idx = (row[x >> 3] >> (7 - (x & 7))) & 1;
				if (idx >= palsz)
					idx = 0;
				b = pal[idx * pal_entry] / 255.0f;
				g = pal[idx * pal_entry + 1] / 255.0f;
				r = pal[idx * pal_entry + 2] / 255.0f;
			} else if (bpp == 24) {
				const uint8_t *p = row + (size_t)x * 3;
				b = p[0] / 255.0f;
				g = p[1] / 255.0f;
				r = p[2] / 255.0f;
			} else {
				uint32_t v = bpp == 32 ? le32(row + (size_t)x * 4) : le16(row + (size_t)x * 2);
				r = mask_get(v, rm, rs, rb);
				g = mask_get(v, gm, gs, gb);
				b = mask_get(v, bm, bs, bb);
				if (am) {
					a = mask_get(v, am, as, ab);
					if (v & am)
						any_alpha = 1;
				}
			}
			dst[(size_t)x * 4 + 0] = r;
			dst[(size_t)x * 4 + 1] = g;
			dst[(size_t)x * 4 + 2] = b;
			dst[(size_t)x * 4 + 3] = a;
		}
	}
	/* An alpha channel that is zero everywhere means "unused" (common in firmware BMPs). */
	{
		size_t i, n = (size_t)w * (size_t)h;
		for (i = 0; i < n; i++) {
			float *p = out->px + i * 4;
			if (am && !any_alpha)
				p[3] = 1.0f;
			p[0] *= p[3];
			p[1] *= p[3];
			p[2] *= p[3];
		}
	}
	info->bpp = bpp;
	info->top_down = top_down;
	info->has_alpha = am && any_alpha;
	info->w = w;
	info->h = h;
	return NULL;
}

/* ------------------------------------------------------------------------------------------ */
/* inflate (RFC 1951), puff-style, bounds checked                                             */
/* ------------------------------------------------------------------------------------------ */

typedef struct {
	const uint8_t *in;
	size_t inlen, inpos;
	uint32_t bitbuf;
	int bitcnt;
	uint8_t *out;
	size_t outlen, outpos;
	int err;
} inf_t;

typedef struct {
	short count[16];
	short symbol[320];
} huff_t;

static int inf_bits(inf_t *s, int need)
{
	uint32_t val = s->bitbuf;
	while (s->bitcnt < need) {
		if (s->inpos >= s->inlen) {
			s->err = 1;
			return 0;
		}
		val |= (uint32_t)s->in[s->inpos++] << s->bitcnt;
		s->bitcnt += 8;
	}
	s->bitbuf = val >> need;
	s->bitcnt -= need;
	return (int)(val & ((1u << need) - 1));
}

static int inf_stored(inf_t *s)
{
	unsigned len, nlen;
	s->bitbuf = 0;
	s->bitcnt = 0;
	if (s->inpos + 4 > s->inlen)
		return -1;
	len = s->in[s->inpos] | s->in[s->inpos + 1] << 8;
	nlen = s->in[s->inpos + 2] | s->in[s->inpos + 3] << 8;
	s->inpos += 4;
	if (len != (~nlen & 0xffff))
		return -1;
	if (s->inpos + len > s->inlen || s->outpos + len > s->outlen)
		return -1;
	memcpy(s->out + s->outpos, s->in + s->inpos, len);
	s->inpos += len;
	s->outpos += len;
	return 0;
}

static int inf_decode(inf_t *s, const huff_t *h)
{
	int code = 0, first = 0, index = 0, len;
	for (len = 1; len <= 15; len++) {
		int count;
		code |= inf_bits(s, 1);
		if (s->err)
			return -1;
		count = h->count[len];
		if (code - count < first)
			return h->symbol[index + (code - first)];
		index += count;
		first += count;
		first <<= 1;
		code <<= 1;
	}
	return -1;
}

static int inf_construct(huff_t *h, const short *length, int n)
{
	int sym, len, left;
	short offs[16];
	for (len = 0; len < 16; len++)
		h->count[len] = 0;
	for (sym = 0; sym < n; sym++)
		h->count[length[sym]]++;
	if (h->count[0] == n)
		return 0;
	left = 1;
	for (len = 1; len < 16; len++) {
		left <<= 1;
		left -= h->count[len];
		if (left < 0)
			return left;
	}
	offs[1] = 0;
	for (len = 1; len < 15; len++)
		offs[len + 1] = (short)(offs[len] + h->count[len]);
	for (sym = 0; sym < n; sym++)
		if (length[sym] != 0)
			h->symbol[offs[length[sym]]++] = (short)sym;
	return left;
}

static const short LBASE[29] = {3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31,
				35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258};
static const short LEXT[29] = {0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0};
static const short DBASE[30] = {1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129,
				193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577};
static const short DEXT[30] = {0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13};

static int inf_codes(inf_t *s, const huff_t *lc, const huff_t *dc)
{
	for (;;) {
		int sym = inf_decode(s, lc);
		if (sym < 0 || s->err)
			return -1;
		if (sym < 256) {
			if (s->outpos >= s->outlen)
				return -1;
			s->out[s->outpos++] = (uint8_t)sym;
		} else if (sym == 256) {
			return 0;
		} else {
			size_t len, dist;
			sym -= 257;
			if (sym >= 29)
				return -1;
			len = (size_t)LBASE[sym] + (size_t)inf_bits(s, LEXT[sym]);
			sym = inf_decode(s, dc);
			if (sym < 0 || sym >= 30 || s->err)
				return -1;
			dist = (size_t)DBASE[sym] + (size_t)inf_bits(s, DEXT[sym]);
			if (s->err || dist > s->outpos || s->outpos + len > s->outlen)
				return -1;
			while (len--) {
				s->out[s->outpos] = s->out[s->outpos - dist];
				s->outpos++;
			}
		}
	}
}

static int inf_fixed(inf_t *s)
{
	static huff_t lc, dc;
	static int built = 0;
	if (!built) {
		short lengths[288];
		int sym;
		for (sym = 0; sym < 144; sym++) lengths[sym] = 8;
		for (; sym < 256; sym++) lengths[sym] = 9;
		for (; sym < 280; sym++) lengths[sym] = 7;
		for (; sym < 288; sym++) lengths[sym] = 8;
		inf_construct(&lc, lengths, 288);
		for (sym = 0; sym < 30; sym++) lengths[sym] = 5;
		inf_construct(&dc, lengths, 30);
		built = 1;
	}
	return inf_codes(s, &lc, &dc);
}

static int inf_dynamic(inf_t *s)
{
	static const short order[19] = {16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15};
	short lengths[320];
	huff_t lc, dc;
	int nlen, ndist, ncode, index, err;
	nlen = inf_bits(s, 5) + 257;
	ndist = inf_bits(s, 5) + 1;
	ncode = inf_bits(s, 4) + 4;
	if (s->err || nlen > 286 || ndist > 30)
		return -1;
	for (index = 0; index < ncode; index++)
		lengths[order[index]] = (short)inf_bits(s, 3);
	for (; index < 19; index++)
		lengths[order[index]] = 0;
	if (s->err)
		return -1;
	if (inf_construct(&lc, lengths, 19) != 0)
		return -1;
	index = 0;
	while (index < nlen + ndist) {
		int sym = inf_decode(s, &lc), len = 0;
		if (sym < 0 || s->err)
			return -1;
		if (sym < 16) {
			lengths[index++] = (short)sym;
		} else {
			if (sym == 16) {
				if (index == 0)
					return -1;
				len = lengths[index - 1];
				sym = 3 + inf_bits(s, 2);
			} else if (sym == 17) {
				sym = 3 + inf_bits(s, 3);
			} else {
				sym = 11 + inf_bits(s, 7);
			}
			if (s->err || index + sym > nlen + ndist)
				return -1;
			while (sym--)
				lengths[index++] = (short)len;
		}
	}
	if (lengths[256] == 0)
		return -1;
	err = inf_construct(&lc, lengths, nlen);
	if (err < 0 || (err > 0 && nlen - lc.count[0] != 1))
		return -1;
	err = inf_construct(&dc, lengths + nlen, ndist);
	if (err < 0 || (err > 0 && ndist - dc.count[0] != 1))
		return -1;
	return inf_codes(s, &lc, &dc);
}

/* zlib stream -> out (exactly outlen bytes expected) */
static int zlib_inflate(const uint8_t *in, size_t inlen, uint8_t *out, size_t outlen)
{
	inf_t s;
	int last;
	if (inlen < 2 || (in[0] & 0x0f) != 8 || ((in[0] << 8) | in[1]) % 31 != 0 || (in[1] & 0x20))
		return -1;
	memset(&s, 0, sizeof s);
	s.in = in + 2;
	s.inlen = inlen - 2;
	s.out = out;
	s.outlen = outlen;
	do {
		int type, r;
		last = inf_bits(&s, 1);
		type = inf_bits(&s, 2);
		if (s.err)
			return -1;
		if (type == 0)
			r = inf_stored(&s);
		else if (type == 1)
			r = inf_fixed(&s);
		else if (type == 2)
			r = inf_dynamic(&s);
		else
			r = -1;
		if (r < 0)
			return -1;
	} while (!last);
	return s.outpos == outlen ? 0 : -1;
}

/* ------------------------------------------------------------------------------------------ */
/* PNG decoder (8-bit, non-interlaced) for the fallback mark                                  */
/* ------------------------------------------------------------------------------------------ */

static int paeth(int a, int b, int c)
{
	int p = a + b - c, pa = abs(p - a), pb = abs(p - b), pc = abs(p - c);
	if (pa <= pb && pa <= pc)
		return a;
	return pb <= pc ? b : c;
}

static const char *png_decode(const uint8_t *buf, size_t len, img_t *out)
{
	static const uint8_t sig[8] = {137, 80, 78, 71, 13, 10, 26, 10};
	size_t pos = 8, idat_len = 0, idat_cap = 0, rawlen, stride, x;
	uint8_t *idat = NULL, *raw = NULL, plte[256 * 3], trns[256];
	int w = 0, h = 0, depth = 0, ctype = -1, chans = 0, y, have_ihdr = 0, npal = 0;
	const char *err = NULL;

	memset(out, 0, sizeof *out);
	memset(trns, 255, sizeof trns);
	memset(plte, 0, sizeof plte);
	if (len < 8 || memcmp(buf, sig, 8))
		return "png-bad-magic";
	while (pos + 12 <= len) {
		uint32_t clen = be32(buf + pos);
		const uint8_t *type = buf + pos + 4, *data = buf + pos + 8;
		if (clen > len - pos - 12) {
			err = "png-truncated";
			goto fail;
		}
		if (!memcmp(type, "IHDR", 4)) {
			if (clen != 13) {
				err = "png-bad-ihdr";
				goto fail;
			}
			w = (int)be32(data);
			h = (int)be32(data + 4);
			depth = data[8];
			ctype = data[9];
			if (be32(data) > MAX_DIM || be32(data + 4) > MAX_DIM || w <= 0 || h <= 0 ||
			    (uint64_t)w * (uint64_t)h > g_max_pixels) {
				err = "png-too-large";
				goto fail;
			}
			if (depth != 8 || data[12] != 0 || data[10] != 0 || data[11] != 0) {
				err = "png-unsupported";
				goto fail;
			}
			chans = ctype == 0 ? 1 : ctype == 2 ? 3 : ctype == 3 ? 1 : ctype == 4 ? 2 : ctype == 6 ? 4 : 0;
			if (!chans) {
				err = "png-unsupported";
				goto fail;
			}
			have_ihdr = 1;
		} else if (!memcmp(type, "PLTE", 4)) {
			if (clen % 3 || clen > 768) {
				err = "png-bad-plte";
				goto fail;
			}
			memcpy(plte, data, clen);
			npal = (int)(clen / 3);
		} else if (!memcmp(type, "tRNS", 4)) {
			if (ctype == 3 && clen <= 256)
				memcpy(trns, data, clen);
		} else if (!memcmp(type, "IDAT", 4)) {
			if (idat_len + clen > MAX_FILE) {
				err = "png-too-large";
				goto fail;
			}
			if (idat_len + clen > idat_cap) {
				size_t nc = (idat_len + clen) * 2 + 1024;
				uint8_t *nb = realloc(idat, nc);
				if (!nb) {
					err = "out-of-memory";
					goto fail;
				}
				idat = nb;
				idat_cap = nc;
			}
			if (clen) /* an empty first IDAT leaves idat NULL */
				memcpy(idat + idat_len, data, clen);
			idat_len += clen;
		} else if (!memcmp(type, "IEND", 4)) {
			break;
		}
		pos += 12 + (size_t)clen;
	}
	if (!have_ihdr || !idat) {
		err = "png-incomplete";
		goto fail;
	}
	if (ctype == 3 && npal == 0) {
		err = "png-bad-plte";
		goto fail;
	}
	stride = (size_t)w * (size_t)chans;
	rawlen = (stride + 1) * (size_t)h;
	raw = malloc(rawlen);
	if (!raw) {
		err = "out-of-memory";
		goto fail;
	}
	if (zlib_inflate(idat, idat_len, raw, rawlen) < 0) {
		err = "png-bad-deflate";
		goto fail;
	}
	/* unfilter in place */
	for (y = 0; y < h; y++) {
		uint8_t *row = raw + (size_t)y * (stride + 1);
		uint8_t ft = row[0], *cur = row + 1;
		const uint8_t *prev = y ? raw + (size_t)(y - 1) * (stride + 1) + 1 : NULL;
		for (x = 0; x < stride; x++) {
			int a = x >= (size_t)chans ? cur[x - chans] : 0;
			int b = prev ? prev[x] : 0;
			int c = (prev && x >= (size_t)chans) ? prev[x - chans] : 0;
			int v = cur[x];
			switch (ft) {
			case 0: break;
			case 1: v += a; break;
			case 2: v += b; break;
			case 3: v += (a + b) / 2; break;
			case 4: v += paeth(a, b, c); break;
			default:
				err = "png-bad-filter";
				goto fail;
			}
			cur[x] = (uint8_t)v;
		}
	}
	if (img_alloc(out, w, h) < 0) {
		err = "out-of-memory";
		goto fail;
	}
	for (y = 0; y < h; y++) {
		const uint8_t *src = raw + (size_t)y * (stride + 1) + 1;
		float *dst = out->px + (size_t)y * (size_t)w * 4;
		for (x = 0; x < (size_t)w; x++) {
			float r, g, b, a = 1.0f;
			const uint8_t *p = src + x * (size_t)chans;
			switch (ctype) {
			case 0: r = g = b = p[0] / 255.0f; break;
			case 4: r = g = b = p[0] / 255.0f; a = p[1] / 255.0f; break;
			case 2: r = p[0] / 255.0f; g = p[1] / 255.0f; b = p[2] / 255.0f; break;
			case 3: {
				int i = p[0] < npal ? p[0] : 0;
				r = plte[i * 3] / 255.0f;
				g = plte[i * 3 + 1] / 255.0f;
				b = plte[i * 3 + 2] / 255.0f;
				a = trns[i] / 255.0f;
				break;
			}
			default: r = p[0] / 255.0f; g = p[1] / 255.0f; b = p[2] / 255.0f; a = p[3] / 255.0f; break;
			}
			dst[x * 4 + 0] = r * a;
			dst[x * 4 + 1] = g * a;
			dst[x * 4 + 2] = b * a;
			dst[x * 4 + 3] = a;
		}
	}
	free(raw);
	free(idat);
	return NULL;
fail:
	free(raw);
	free(idat);
	img_free(out);
	return err;
}

/* ------------------------------------------------------------------------------------------ */
/* PNG encoder: adaptive filters + LZ77 with fixed Huffman codes                              */
/* ------------------------------------------------------------------------------------------ */

typedef struct {
	uint8_t *buf;
	size_t len, cap;
	uint32_t bits;
	int nbits;
	int err;
} bw_t;

static void bw_byte(bw_t *w, uint8_t b)
{
	if (w->len == w->cap) {
		size_t nc = w->cap ? w->cap * 2 : 65536;
		uint8_t *nb = realloc(w->buf, nc);
		if (!nb) {
			w->err = 1;
			return;
		}
		w->buf = nb;
		w->cap = nc;
	}
	w->buf[w->len++] = b;
}

static void bw_put(bw_t *w, uint32_t v, int n) /* LSB first */
{
	w->bits |= v << w->nbits;
	w->nbits += n;
	while (w->nbits >= 8) {
		bw_byte(w, (uint8_t)(w->bits & 0xff));
		w->bits >>= 8;
		w->nbits -= 8;
	}
}

static uint32_t rev_bits(uint32_t v, int n)
{
	uint32_t r = 0;
	while (n--) {
		r = (r << 1) | (v & 1);
		v >>= 1;
	}
	return r;
}

static void put_lit(bw_t *w, int sym)
{
	if (sym < 144)
		bw_put(w, rev_bits(0x30 + sym, 8), 8);
	else if (sym < 256)
		bw_put(w, rev_bits(0x190 + (sym - 144), 9), 9);
	else if (sym < 280)
		bw_put(w, rev_bits(sym - 256, 7), 7);
	else
		bw_put(w, rev_bits(0xc0 + (sym - 280), 8), 8);
}

static void put_match(bw_t *w, int len, int dist)
{
	int i;
	for (i = 28; i > 0 && LBASE[i] > len; i--)
		;
	put_lit(w, 257 + i);
	if (LEXT[i])
		bw_put(w, (uint32_t)(len - LBASE[i]), LEXT[i]);
	for (i = 29; i > 0 && DBASE[i] > dist; i--)
		;
	bw_put(w, rev_bits((uint32_t)i, 5), 5);
	if (DEXT[i])
		bw_put(w, (uint32_t)(dist - DBASE[i]), DEXT[i]);
}

#define HBITS 15
#define HSIZE (1 << HBITS)
#define WSIZE 32768
#define WMASK (WSIZE - 1)

static uint32_t adler32(const uint8_t *p, size_t n)
{
	uint32_t a = 1, b = 0;
	while (n) {
		size_t k = n < 5552 ? n : 5552;
		n -= k;
		while (k--) {
			a += *p++;
			b += a;
		}
		a %= 65521;
		b %= 65521;
	}
	return (b << 16) | a;
}

/* zlib stream: one fixed-Huffman block (BFINAL=1, BTYPE=01) */
static int zlib_deflate(const uint8_t *in, size_t n, bw_t *w)
{
	int32_t *head = malloc(sizeof(int32_t) * HSIZE);
	int32_t *prev = malloc(sizeof(int32_t) * WSIZE);
	size_t i = 0;
	uint32_t ad;
	if (!head || !prev) {
		free(head);
		free(prev);
		return -1;
	}
	for (i = 0; i < HSIZE; i++)
		head[i] = -1;
	bw_byte(w, 0x78);
	bw_byte(w, 0x01);
	bw_put(w, 1, 1);
	bw_put(w, 1, 2);
	i = 0;
#define HASH3(p) ((((uint32_t)(p)[0] << 10) ^ ((uint32_t)(p)[1] << 5) ^ (uint32_t)(p)[2]) & (HSIZE - 1))
	while (i < n) {
		int best = 0, bestd = 0;
		if (i + 3 <= n) {
			uint32_t hh = HASH3(in + i);
			int32_t cand = head[hh];
			int chain = 8;
			size_t maxlen = n - i < 258 ? n - i : 258;
			while (cand >= 0 && chain-- > 0) {
				size_t d = i - (size_t)cand;
				if (d > WSIZE - 1 || d == 0)
					break;
				if (in[cand + best] == in[i + best] || best == 0) {
					size_t l = 0;
					while (l < maxlen && in[cand + l] == in[i + l])
						l++;
					if ((int)l > best) {
						best = (int)l;
						bestd = (int)d;
						if (l == maxlen || l >= 96)
							break;
					}
				}
				{
					int32_t nx = prev[cand & WMASK];
					if (nx >= cand)
						break;
					cand = nx;
				}
			}
			prev[i & WMASK] = head[hh];
			head[hh] = (int32_t)i;
		}
		if (best >= 3) {
			size_t k, end = i + (size_t)best;
			put_match(w, best, bestd);
			if (best <= 32) {
				for (k = i + 1; k < end && k + 3 <= n; k++) {
					uint32_t hh = HASH3(in + k);
					prev[k & WMASK] = head[hh];
					head[hh] = (int32_t)k;
				}
			}
			i = end;
		} else {
			put_lit(w, in[i]);
			i++;
		}
	}
#undef HASH3
	put_lit(w, 256);
	if (w->nbits)
		bw_put(w, 0, 8 - w->nbits);
	ad = adler32(in, n);
	bw_byte(w, (uint8_t)(ad >> 24));
	bw_byte(w, (uint8_t)(ad >> 16));
	bw_byte(w, (uint8_t)(ad >> 8));
	bw_byte(w, (uint8_t)ad);
	free(head);
	free(prev);
	return w->err ? -1 : 0;
}

static uint32_t crc_table[256];
static void crc_init(void)
{
	uint32_t n, c;
	int k;
	for (n = 0; n < 256; n++) {
		c = n;
		for (k = 0; k < 8; k++)
			c = (c & 1) ? 0xedb88320u ^ (c >> 1) : c >> 1;
		crc_table[n] = c;
	}
}
static uint32_t crc_update(uint32_t crc, const uint8_t *p, size_t n)
{
	while (n--)
		crc = crc_table[(crc ^ *p++) & 0xff] ^ (crc >> 8);
	return crc;
}

static int write_all(int fd, const uint8_t *p, size_t n)
{
	while (n) {
		ssize_t r = write(fd, p, n);
		if (r < 0) {
			if (errno == EINTR)
				continue;
			return -1;
		}
		p += r;
		n -= (size_t)r;
	}
	return 0;
}

static int write_chunk(int fd, const char *type, const uint8_t *data, size_t n)
{
	uint8_t hdr[8], tail[4];
	uint32_t crc;
	hdr[0] = (uint8_t)(n >> 24);
	hdr[1] = (uint8_t)(n >> 16);
	hdr[2] = (uint8_t)(n >> 8);
	hdr[3] = (uint8_t)n;
	memcpy(hdr + 4, type, 4);
	crc = crc_update(0xffffffffu, hdr + 4, 4);
	crc = crc_update(crc, data, n) ^ 0xffffffffu;
	tail[0] = (uint8_t)(crc >> 24);
	tail[1] = (uint8_t)(crc >> 16);
	tail[2] = (uint8_t)(crc >> 8);
	tail[3] = (uint8_t)crc;
	if (write_all(fd, hdr, 8) || (n && write_all(fd, data, n)) || write_all(fd, tail, 4))
		return -1;
	return 0;
}

/* Write a file atomically: <dir>/.<name>.tmp then rename. */
static int open_tmp(const char *dir, const char *name, char *tmp, size_t tmpsz)
{
	int fd;
	if (snprintf(tmp, tmpsz, "%s/.%s.%ld.tmp", dir, name, (long)getpid()) >= (int)tmpsz)
		return -1;
	unlink(tmp);
	fd = open(tmp, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0644);
	return fd;
}

static int commit_tmp(int fd, const char *tmp, const char *dir, const char *name, int ok)
{
	char path[PATH_MAX];
	if (close(fd) < 0)
		ok = 0;
	if (!ok || snprintf(path, sizeof path, "%s/%s", dir, name) >= (int)sizeof path || rename(tmp, path) < 0) {
		unlink(tmp);
		return -1;
	}
	return 0;
}

/* rgba8: w*h*ch bytes (ch = 3 or 4, straight alpha) */
static int png_write(const char *dir, const char *name, const uint8_t *px, int w, int h, int ch)
{
	static const uint8_t sig[8] = {137, 80, 78, 71, 13, 10, 26, 10};
	size_t stride = (size_t)w * (size_t)ch, y, x;
	uint8_t *filt = malloc((stride + 1) * (size_t)h), *cand = malloc(stride * 4);
	uint8_t ihdr[13];
	bw_t bw;
	char tmp[PATH_MAX];
	int fd, ok;
	memset(&bw, 0, sizeof bw);
	if (!filt || !cand) {
		free(filt);
		free(cand);
		return -1;
	}
	for (y = 0; y < (size_t)h; y++) {
		const uint8_t *cur = px + y * stride, *prv = y ? px + (y - 1) * stride : NULL;
		long best;
		int bf;
		if (prv && !memcmp(cur, prv, stride)) {
			bf = 2; /* identical to the row above: "Up" gives all zeros */
			best = 0;
			memset(cand + stride, 0, stride);
		} else {
			uint8_t *c1 = cand, *c2 = cand + stride, *c3 = cand + 2 * stride, *c4 = cand + 3 * stride;
			long s1 = 0, s2 = 0, s3 = 0, s4 = 0;
			for (x = 0; x < stride; x++) {
				int a = x >= (size_t)ch ? cur[x - ch] : 0, b = prv ? prv[x] : 0;
				int cc = (prv && x >= (size_t)ch) ? prv[x - ch] : 0;
				c1[x] = (uint8_t)(cur[x] - a);
				c2[x] = (uint8_t)(cur[x] - b);
				c3[x] = (uint8_t)(cur[x] - ((a + b) >> 1));
				c4[x] = (uint8_t)(cur[x] - paeth(a, b, cc));
				s1 += abs((int8_t)c1[x]);
				s2 += abs((int8_t)c2[x]);
				s3 += abs((int8_t)c3[x]);
				s4 += abs((int8_t)c4[x]);
			}
			best = s1;
			bf = 1;
			if (s2 < best) { best = s2; bf = 2; }
			if (s3 < best) { best = s3; bf = 3; }
			if (s4 < best) { best = s4; bf = 4; }
		}
		if (bf != 2 || best != 0) {
			long s0 = 0;
			for (x = 0; x < stride && s0 <= best; x++)
				s0 += abs((int8_t)cur[x]);
			if (s0 <= best)
				bf = 0;
		}
		filt[y * (stride + 1)] = (uint8_t)bf;
		memcpy(filt + y * (stride + 1) + 1, bf ? cand + (size_t)(bf - 1) * stride : cur, stride);
	}
	free(cand);
	if (zlib_deflate(filt, (stride + 1) * (size_t)h, &bw) < 0) {
		free(filt);
		free(bw.buf);
		return -1;
	}
	free(filt);
	ihdr[0] = (uint8_t)(w >> 24); ihdr[1] = (uint8_t)(w >> 16); ihdr[2] = (uint8_t)(w >> 8); ihdr[3] = (uint8_t)w;
	ihdr[4] = (uint8_t)(h >> 24); ihdr[5] = (uint8_t)(h >> 16); ihdr[6] = (uint8_t)(h >> 8); ihdr[7] = (uint8_t)h;
	ihdr[8] = 8;
	ihdr[9] = ch == 4 ? 6 : 2;
	ihdr[10] = ihdr[11] = ihdr[12] = 0;
	fd = open_tmp(dir, name, tmp, sizeof tmp);
	if (fd < 0) {
		free(bw.buf);
		return -1;
	}
	ok = !write_all(fd, sig, 8) && !write_chunk(fd, "IHDR", ihdr, 13) &&
	     !write_chunk(fd, "IDAT", bw.buf, bw.len) && !write_chunk(fd, "IEND", NULL, 0);
	free(bw.buf);
	return commit_tmp(fd, tmp, dir, name, ok);
}

static uint8_t to8(float v, float dither)
{
	float f = v * 255.0f + 0.5f + dither;
	if (f <= 0.0f)
		return 0;
	if (f >= 255.0f)
		return 255;
	return (uint8_t)f;
}

/* premultiplied float -> straight RGBA8 and write */
static int img_write(const char *dir, const char *name, const img_t *im)
{
	size_t n = (size_t)im->w * (size_t)im->h, i;
	uint8_t *b = malloc(n * 4);
	int r;
	if (!b)
		return -1;
	for (i = 0; i < n; i++) {
		const float *p = im->px + i * 4;
		float a = clampf(p[3], 0.0f, 1.0f);
		if (a < 1.0f / 512.0f) {
			b[i * 4] = b[i * 4 + 1] = b[i * 4 + 2] = b[i * 4 + 3] = 0;
			continue;
		}
		b[i * 4] = to8(p[0] / a, 0);
		b[i * 4 + 1] = to8(p[1] / a, 0);
		b[i * 4 + 2] = to8(p[2] / a, 0);
		b[i * 4 + 3] = to8(a, 0);
	}
	r = png_write(dir, name, b, im->w, im->h, 4);
	free(b);
	return r;
}

/* ------------------------------------------------------------------------------------------ */
/* image processing                                                                           */
/* ------------------------------------------------------------------------------------------ */

static float lum(float r, float g, float b) { return 0.2126f * r + 0.7152f * g + 0.0722f * b; }

/* Key out a uniform (solid) background drawn behind the firmware logo. */
static const char *key_background(img_t *im)
{
	int x, y, n = 0, close_n = 0, transparent = 0;
	double sr = 0, sg = 0, sb = 0;
	float br, bgc, bb, tol = 0.10f;
	size_t i, total = (size_t)im->w * (size_t)im->h;
	const char *kind;
#define BORDER_LOOP(BODY)                                                         \
	for (y = 0; y < im->h; y++)                                               \
		for (x = 0; x < im->w; x++) {                                     \
			if (y != 0 && y != im->h - 1 && x != 0 && x != im->w - 1) \
				continue;                                         \
			{                                                         \
				const float *p = im->px + ((size_t)y * im->w + x) * 4; \
				BODY                                              \
			}                                                         \
		}
	BORDER_LOOP({
		n++;
		if (p[3] < 0.1f)
			transparent++;
		sr += p[0];
		sg += p[1];
		sb += p[2];
	})
	if (n == 0)
		return "none";
	if (transparent * 2 > n)
		return "alpha"; /* already has a transparent background */
	br = (float)(sr / n);
	bgc = (float)(sg / n);
	bb = (float)(sb / n);
	BORDER_LOOP({
		if (fabsf(p[0] - br) <= tol && fabsf(p[1] - bgc) <= tol && fabsf(p[2] - bb) <= tol)
			close_n++;
	})
#undef BORDER_LOOP
	if (close_n * 100 < n * 90)
		return "none"; /* not a solid background: keep the image as it is */
	{
		float l = lum(br, bgc, bb);
		kind = l < 0.2f ? "black" : l > 0.8f ? "white" : "solid";
	}
	/* "colour to alpha" against the background colour */
	for (i = 0; i < total; i++) {
		float *p = im->px + i * 4, a0 = p[3], c[3], bgv[3] = {br, bgc, bb}, alpha = 0;
		int k;
		if (a0 <= 0.0f)
			continue;
		for (k = 0; k < 3; k++) {
			float v = p[k] / a0, ak = 0;
			c[k] = v;
			if (v > bgv[k] + 1e-6f)
				ak = bgv[k] < 1.0f ? (v - bgv[k]) / (1.0f - bgv[k]) : 0;
			else if (v < bgv[k] - 1e-6f)
				ak = bgv[k] > 0.0f ? (bgv[k] - v) / bgv[k] : 0;
			if (ak > alpha)
				alpha = ak;
		}
		/* firmware images are often slightly noisy: treat tiny differences as background */
		alpha = clampf((alpha - 0.035f) / (1.0f - 0.035f), 0.0f, 1.0f);
		if (alpha <= 0.0f) {
			p[0] = p[1] = p[2] = p[3] = 0;
			continue;
		}
		for (k = 0; k < 3; k++)
			c[k] = clampf((c[k] - bgv[k]) / alpha + bgv[k], 0.0f, 1.0f);
		alpha *= a0;
		p[0] = c[0] * alpha;
		p[1] = c[1] * alpha;
		p[2] = c[2] * alpha;
		p[3] = alpha;
	}
	return kind;
}

/*
 * Crop to visible pixels. Returns -1 if nothing is visible. With symmetric set, the same amount is
 * cut from opposite sides, so the visible part keeps its offset from the centre (a firmware logo
 * centred by the theme then lands exactly where the firmware drew it).
 */
static int crop_visible(img_t *im, int symmetric)
{
	int x, y, x0 = im->w, y0 = im->h, x1 = -1, y1 = -1;
	img_t o;
	for (y = 0; y < im->h; y++)
		for (x = 0; x < im->w; x++)
			if (im->px[((size_t)y * im->w + x) * 4 + 3] > 0.02f) {
				if (x < x0) x0 = x;
				if (y < y0) y0 = y;
				if (x > x1) x1 = x;
				if (y > y1) y1 = y;
			}
	if (x1 < 0)
		return -1;
	if (symmetric) {
		int mx = x0 < im->w - 1 - x1 ? x0 : im->w - 1 - x1;
		int my = y0 < im->h - 1 - y1 ? y0 : im->h - 1 - y1;
		x0 = mx;
		x1 = im->w - 1 - mx;
		y0 = my;
		y1 = im->h - 1 - my;
	}
	if (x0 == 0 && y0 == 0 && x1 == im->w - 1 && y1 == im->h - 1)
		return 0;
	if (img_alloc(&o, x1 - x0 + 1, y1 - y0 + 1) < 0)
		return -1;
	for (y = 0; y < o.h; y++)
		memcpy(o.px + (size_t)y * o.w * 4, im->px + ((size_t)(y + y0) * im->w + x0) * 4, (size_t)o.w * 4 * sizeof(float));
	img_free(im);
	*im = o;
	return 0;
}

/* Area-average (downscale) or bilinear (upscale) resample of a premultiplied image. */
static int resample(const img_t *src, img_t *dst, int nw, int nh)
{
	int x, y;
	float sx = (float)src->w / nw, sy = (float)src->h / nh;
	if (img_alloc(dst, nw, nh) < 0)
		return -1;
	for (y = 0; y < nh; y++) {
		for (x = 0; x < nw; x++) {
			float *d = dst->px + ((size_t)y * nw + x) * 4;
			if (sx >= 1.0f && sy >= 1.0f) {
				float fx0 = x * sx, fx1 = fx0 + sx, fy0 = y * sy, fy1 = fy0 + sy, acc[4] = {0, 0, 0, 0}, wsum = 0;
				int ix, iy;
				for (iy = (int)fy0; iy < (int)ceilf(fy1) && iy < src->h; iy++) {
					float wy = fminf(fy1, iy + 1.0f) - fmaxf(fy0, (float)iy);
					if (wy <= 0)
						continue;
					for (ix = (int)fx0; ix < (int)ceilf(fx1) && ix < src->w; ix++) {
						float wx = fminf(fx1, ix + 1.0f) - fmaxf(fx0, (float)ix), wgt = wx * wy;
						const float *s = src->px + ((size_t)iy * src->w + ix) * 4;
						if (wx <= 0)
							continue;
						acc[0] += s[0] * wgt;
						acc[1] += s[1] * wgt;
						acc[2] += s[2] * wgt;
						acc[3] += s[3] * wgt;
						wsum += wgt;
					}
				}
				if (wsum > 0) {
					d[0] = acc[0] / wsum;
					d[1] = acc[1] / wsum;
					d[2] = acc[2] / wsum;
					d[3] = acc[3] / wsum;
				}
			} else {
				float fx = (x + 0.5f) * sx - 0.5f, fy = (y + 0.5f) * sy - 0.5f;
				int x0 = (int)floorf(fx), y0 = (int)floorf(fy), k;
				float tx = fx - x0, ty = fy - y0;
				int xa = x0 < 0 ? 0 : x0 >= src->w ? src->w - 1 : x0;
				int xb = x0 + 1 < 0 ? 0 : x0 + 1 >= src->w ? src->w - 1 : x0 + 1;
				int ya = y0 < 0 ? 0 : y0 >= src->h ? src->h - 1 : y0;
				int yb = y0 + 1 < 0 ? 0 : y0 + 1 >= src->h ? src->h - 1 : y0 + 1;
				const float *p00 = src->px + ((size_t)ya * src->w + xa) * 4, *p10 = src->px + ((size_t)ya * src->w + xb) * 4;
				const float *p01 = src->px + ((size_t)yb * src->w + xa) * 4, *p11 = src->px + ((size_t)yb * src->w + xb) * 4;
				for (k = 0; k < 4; k++)
					d[k] = mixf(mixf(p00[k], p10[k], tx), mixf(p01[k], p11[k], tx), ty);
			}
		}
	}
	return 0;
}

static void rgb_to_hsv(float r, float g, float b, float *h, float *s, float *v)
{
	float mx = fmaxf(r, fmaxf(g, b)), mn = fminf(r, fminf(g, b)), d = mx - mn;
	*v = mx;
	*s = mx > 0 ? d / mx : 0;
	if (d <= 0) {
		*h = 0;
		return;
	}
	if (mx == r)
		*h = fmodf((g - b) / d + 6.0f, 6.0f);
	else if (mx == g)
		*h = (b - r) / d + 2.0f;
	else
		*h = (r - g) / d + 4.0f;
	*h /= 6.0f;
}

static rgb_t hsv_to_rgb(float h, float s, float v)
{
	float r = v, g = v, b = v, f, p, q, t;
	int i;
	rgb_t c;
	h = fmodf(h, 1.0f) * 6.0f;
	i = (int)h;
	f = h - i;
	p = v * (1 - s);
	q = v * (1 - s * f);
	t = v * (1 - s * (1 - f));
	switch (i) {
	case 0: r = v; g = t; b = p; break;
	case 1: r = q; g = v; b = p; break;
	case 2: r = p; g = v; b = t; break;
	case 3: r = p; g = q; b = v; break;
	case 4: r = t; g = p; b = v; break;
	default: r = v; g = p; b = q; break;
	}
	c.r = r;
	c.g = g;
	c.b = b;
	return c;
}

/* Dominant saturated colour of the visible logo pixels; *chromatic = 0 if the logo is grey. */
static rgb_t dominant_color(const img_t *im, int *chromatic, float *mean_lum)
{
	double bw[24] = {0}, br[24] = {0}, bg[24] = {0}, bb[24] = {0}, vis = 0, lsum = 0, cw = 0;
	size_t i, n = (size_t)im->w * (size_t)im->h;
	int best = 0, k;
	rgb_t c = hexrgb(PAL_SKY);
	for (i = 0; i < n; i++) {
		const float *p = im->px + i * 4;
		float a = p[3], r, g, b, h, s, v;
		if (a < 0.25f)
			continue;
		r = p[0] / a;
		g = p[1] / a;
		b = p[2] / a;
		vis += a;
		lsum += lum(r, g, b) * a;
		rgb_to_hsv(r, g, b, &h, &s, &v);
		if (s > 0.30f && v > 0.25f) {
			int bin = (int)(h * 24) % 24;
			double wgt = s * v * a;
			bw[bin] += wgt;
			br[bin] += r * wgt;
			bg[bin] += g * wgt;
			bb[bin] += b * wgt;
			cw += wgt;
		}
	}
	*mean_lum = vis > 0 ? (float)(lsum / vis) : 1.0f;
	*chromatic = 0;
	if (vis <= 0 || cw < vis * 0.03)
		return c;
	for (k = 1; k < 24; k++)
		if (bw[k] > bw[best])
			best = k;
	if (bw[best] <= 0)
		return c;
	c.r = (float)(br[best] / bw[best]);
	c.g = (float)(bg[best] / bw[best]);
	c.b = (float)(bb[best] / bw[best]);
	*chromatic = 1;
	return c;
}

/* signed distance to a rounded rectangle centred at the origin, half size (hx, hy), radius r */
static float sd_rrect(float px, float py, float hx, float hy, float r)
{
	float qx = fabsf(px) - hx + r, qy = fabsf(py) - hy + r;
	float ox = fmaxf(qx, 0.0f), oy = fmaxf(qy, 0.0f);
	return sqrtf(ox * ox + oy * oy) + fminf(fmaxf(qx, qy), 0.0f) - r;
}

static void blend_over(float *d, float r, float g, float b, float a) /* straight colour over premultiplied */
{
	if (a <= 0)
		return;
	d[0] = r * a + d[0] * (1 - a);
	d[1] = g * a + d[1] * (1 - a);
	d[2] = b * a + d[2] * (1 - a);
	d[3] = a + d[3] * (1 - a);
}

/* ------------------------------------------------------------------------------------------ */
/* rendering                                                                                  */
/* ------------------------------------------------------------------------------------------ */

typedef struct {
	int sw, sh;     /* detected screen */
	int rw, rh;     /* render size */
	float u;        /* unit: 1.0 at 1920x1080 */
	int cw, ch;     /* card size */
	float radius;
	int margin;     /* shadow margin around the card in card.png */
	int light;      /* light card style (dark logo) */
	rgb_t tint;     /* glow colour */
	float center_y; /* card centre, fraction of the height */
} layout_t;

static int render_background(const char *dir, const layout_t *L)
{
	int x, y, r;
	uint8_t *b = malloc((size_t)L->rw * (size_t)L->rh * 3);
	float *gx = malloc(sizeof(float) * (size_t)L->rw * 4);
	rgb_t top = hexrgb(0x111735), bot = hexrgb(0x05070F);
	rgb_t violet = hexrgb(PAL_VIOLET), cyan = hexrgb(PAL_CYAN);
	float cx = L->rw * 0.5f, cy = L->rh * L->center_y, diag = sqrtf((float)L->rw * L->rw + (float)L->rh * L->rh);
	if (!b || !gx) {
		free(b);
		free(gx);
		return -1;
	}
	/* the glows are gaussians, so they separate into a column and a row factor */
	for (x = 0; x < L->rw; x++) {
		float d0 = (x - cx) / (L->rw * 0.42f), d1 = (x - L->rw * 0.10f) / (L->rw * 0.45f);
		float d2 = (x - L->rw * 0.92f) / (L->rw * 0.40f), dv = (x - L->rw * 0.5f);
		gx[x * 4 + 0] = expf(-d0 * d0 * 1.6f);
		gx[x * 4 + 1] = expf(-d1 * d1 * 1.8f);
		gx[x * 4 + 2] = expf(-d2 * d2 * 2.0f);
		gx[x * 4 + 3] = dv * dv;
	}
	for (y = 0; y < L->rh; y++) {
		float ty = (float)y / (L->rh > 1 ? L->rh - 1 : 1);
		float br = mixf(top.r, bot.r, ty), bgc = mixf(top.g, bot.g, ty), bb = mixf(top.b, bot.b, ty);
		float e0 = (y - cy) / (L->rh * 0.46f), e1 = (y - L->rh * 1.02f) / (L->rh * 0.55f);
		float e2 = (y + L->rh * 0.05f) / (L->rh * 0.50f), ev = y - L->rh * 0.45f;
		float g0 = 0.24f * expf(-e0 * e0 * 1.6f), g1 = 0.16f * expf(-e1 * e1 * 1.8f), g2 = 0.07f * expf(-e2 * e2 * 2.0f);
		for (x = 0; x < L->rw; x++) {
			const float *c = gx + x * 4;
			float a0 = g0 * c[0], a1 = g1 * c[1], a2 = g2 * c[2];
			float v = 1.0f - 0.35f * smoothstepf(0.25f, 0.75f, sqrtf(c[3] + ev * ev) / diag * 1.4f);
			uint8_t *p = b + ((size_t)y * L->rw + x) * 3;
			p[0] = to8((br + L->tint.r * a0 + violet.r * a1 + cyan.r * a2) * v, 0);
			p[1] = to8((bgc + L->tint.g * a0 + violet.g * a1 + cyan.g * a2) * v, 0);
			p[2] = to8((bb + L->tint.b * a0 + violet.b * a1 + cyan.b * a2) * v, 0);
		}
	}
	free(gx);
	r = png_write(dir, "background.png", b, L->rw, L->rh, 3);
	free(b);
	return r;
}

/* coverage of the card body at pixel (x, y) of card.png, plus distance */
static float card_dist(const layout_t *L, int x, int y)
{
	float px = x + 0.5f - (L->cw + 2 * L->margin) * 0.5f, py = y + 0.5f - (L->ch + 2 * L->margin) * 0.5f;
	return sd_rrect(px, py, L->cw * 0.5f, L->ch * 0.5f, L->radius);
}

static int render_card(const char *dir, const layout_t *L)
{
	img_t im;
	int x, y, r, W = L->cw + 2 * L->margin, H = L->ch + 2 * L->margin;
	float shadow_dy = 16.0f * L->u, blur = 34.0f * L->u;
	rgb_t night = hexrgb(PAL_NIGHT), snow = hexrgb(PAL_SNOW), fill;
	if (img_alloc(&im, W, H) < 0)
		return -1;
	fill.r = mixf(night.r, L->tint.r, 0.10f);
	fill.g = mixf(night.g, L->tint.g, 0.10f);
	fill.b = mixf(night.b, L->tint.b, 0.10f);
	for (y = 0; y < H; y++) {
		for (x = 0; x < W; x++) {
			float *p = im.px + ((size_t)y * W + x) * 4;
			float d = card_dist(L, x, y);
			float cov = clampf(0.5f - d, 0.0f, 1.0f);
			float ty = clampf((y - L->margin) / (float)L->ch, 0.0f, 1.0f);
			/* drop shadow: soft falloff around a slightly lowered card */
			{
				float px = x + 0.5f - W * 0.5f, py = y + 0.5f - H * 0.5f - shadow_dy;
				float ds = sd_rrect(px, py, L->cw * 0.5f - 6 * L->u, L->ch * 0.5f - 6 * L->u, L->radius);
				float sa = (L->light ? 0.55f : 0.50f) * (1.0f - smoothstepf(-blur * 0.6f, blur, ds));
				sa *= 1.0f - cov; /* shadow only outside the card */
				blend_over(p, 0.0f, 0.0f, 0.02f, sa);
			}
			if (cov <= 0.0f)
				continue;
			/* glass body */
			{
				float a, hl;
				rgb_t c;
				if (L->light) {
					c = snow;
					a = mixf(0.95f, 0.88f, ty);
				} else {
					c = fill;
					a = mixf(0.62f, 0.50f, ty);
				}
				/* frosted body: lighten the top a little */
				c.r = mixf(c.r, 1.0f, (L->light ? 0.0f : 0.10f) * (1.0f - ty));
				c.g = mixf(c.g, 1.0f, (L->light ? 0.0f : 0.10f) * (1.0f - ty));
				c.b = mixf(c.b, 1.0f, (L->light ? 0.0f : 0.10f) * (1.0f - ty));
				blend_over(p, c.r, c.g, c.b, a * cov);
				/* inner highlight near the top edge */
				hl = (L->light ? 0.35f : 0.10f) * (1.0f - smoothstepf(0.0f, 0.42f, ty));
				blend_over(p, 1.0f, 1.0f, 1.0f, hl * cov);
				/* 1 px light edge, brighter at the top (light from above) */
				{
					float edge = clampf(1.0f - fabsf(d + 0.75f), 0.0f, 1.0f);
					float ea = (L->light ? mixf(0.95f, 0.55f, ty) : mixf(0.42f, 0.10f, ty)) * edge;
					blend_over(p, 1.0f, 1.0f, 1.0f, ea);
				}
				/* faint second inner edge, gives the glass some thickness */
				{
					float edge2 = clampf(1.0f - fabsf(d + 2.5f * L->u + 0.75f), 0.0f, 1.0f);
					blend_over(p, 1.0f, 1.0f, 1.0f, (L->light ? 0.20f : 0.06f) * edge2 * (1.0f - ty));
				}
			}
		}
	}
	r = img_write(dir, "card.png", &im);
	img_free(&im);
	return r;
}

static int render_sheen(const char *dir, const layout_t *L, int frame, int nframes)
{
	img_t im;
	char name[32];
	int x, y, r, W = L->cw + 2 * L->margin, H = L->ch + 2 * L->margin;
	float t = nframes > 1 ? (float)frame / (nframes - 1) : 0.5f;
	/* band position along the diagonal, eased so it slows in the middle */
	float e = t < 0.5f ? 2 * t * t : 1 - 2 * (1 - t) * (1 - t);
	float pos = -0.30f + 1.60f * (0.5f * t + 0.5f * e);
	float peak = L->light ? 0.42f : 0.21f;
	if (img_alloc(&im, W, H) < 0)
		return -1;
	for (y = 0; y < H; y++) {
		for (x = 0; x < W; x++) {
			float d, cov, u, a, edge, k1, k2, k3;
			if (x < L->margin - 1 || x > L->margin + L->cw || y < L->margin - 1 || y > L->margin + L->ch)
				continue;
			u = (x - L->margin) / (float)L->cw * 0.82f + (y - L->margin) / (float)L->ch * 0.38f - 0.10f;
			if (fabsf(u - pos) > 0.45f)
				continue; /* far from the light band: nothing to draw */
			d = card_dist(L, x, y);
			cov = clampf(0.5f - d, 0.0f, 1.0f);
			if (cov <= 0.0f)
				continue;
			k1 = (u - pos) / 0.085f;
			k2 = (u - pos + 0.16f) / 0.022f;
			k3 = (u - pos) / 0.11f;
			a = peak * expf(-k1 * k1);
			a += peak * 0.45f * expf(-k2 * k2);
			edge = clampf(1.0f - fabsf(d + 0.75f), 0.0f, 1.0f);
			a += edge * 0.9f * expf(-k3 * k3);
			a = clampf(a, 0.0f, 1.0f) * cov;
			blend_over(im.px + ((size_t)y * W + x) * 4, 1.0f, 1.0f, 1.0f, a);
		}
	}
	snprintf(name, sizeof name, "sheen-%02d.png", frame);
	r = img_write(dir, name, &im);
	img_free(&im);
	return r;
}

/* small glass pieces for the password prompt and the progress bar */
static int render_pill(const char *dir, const char *name, int w, int h, int margin, rgb_t c, float a_top, float a_bot,
		       float edge_a, int gradient, float shadow)
{
	img_t im;
	int x, y, r, W = w + 2 * margin, H = h + 2 * margin;
	rgb_t sky = hexrgb(PAL_SKY), cyan = hexrgb(PAL_CYAN);
	if (img_alloc(&im, W, H) < 0)
		return -1;
	for (y = 0; y < H; y++)
		for (x = 0; x < W; x++) {
			float *p = im.px + ((size_t)y * W + x) * 4;
			float px = x + 0.5f - W * 0.5f, py = y + 0.5f - H * 0.5f, rad = h * 0.5f;
			float d = sd_rrect(px, py, w * 0.5f, h * 0.5f, rad), cov = clampf(0.5f - d, 0.0f, 1.0f);
			float ty = clampf((y - margin) / (float)h, 0.0f, 1.0f), tx = clampf((x - margin) / (float)w, 0.0f, 1.0f);
			if (shadow > 0) {
				float ds = sd_rrect(px, py - margin * 0.25f, w * 0.5f, h * 0.5f, rad);
				blend_over(p, 0, 0, 0.02f, shadow * (1.0f - smoothstepf(-margin * 0.3f, margin * 0.9f, ds)) * (1.0f - cov));
			}
			if (cov <= 0)
				continue;
			if (gradient) {
				blend_over(p, mixf(sky.r, cyan.r, tx), mixf(sky.g, cyan.g, tx), mixf(sky.b, cyan.b, tx), cov);
			} else {
				blend_over(p, c.r, c.g, c.b, mixf(a_top, a_bot, ty) * cov);
			}
			if (edge_a > 0) {
				float edge = clampf(1.0f - fabsf(d + 0.75f), 0.0f, 1.0f);
				blend_over(p, 1, 1, 1, edge_a * edge * mixf(1.0f, 0.35f, ty));
			}
		}
	r = img_write(dir, name, &im);
	img_free(&im);
	return r;
}

static int render_extras(const char *dir, const layout_t *L)
{
	rgb_t night = hexrgb(PAL_NIGHT), white = {1, 1, 1};
	int ew = (int)lroundf(440 * L->u), eh = (int)lroundf(52 * L->u), em = (int)lroundf(18 * L->u);
	int pw = (int)lroundf(260 * L->u), ph = (int)lroundf(6 * L->u), bd = (int)lroundf(12 * L->u);
	if (eh < 12) eh = 12;
	if (ph < 3) ph = 3;
	if (bd < 4) bd = 4;
	if (pw < 40) pw = 40;
	if (ew < 80) ew = 80;
	if (render_pill(dir, "entry.png", ew, eh, em, night, 0.70f, 0.60f, 0.35f, 0, 0.45f) < 0)
		return -1;
	if (render_pill(dir, "bullet.png", bd, bd, 1, white, 0.95f, 0.95f, 0, 0, 0) < 0)
		return -1;
	if (render_pill(dir, "progress-track.png", pw, ph, 0, white, 0.16f, 0.12f, 0, 0, 0) < 0)
		return -1;
	if (render_pill(dir, "progress-fill.png", pw, ph, 0, white, 1, 1, 0, 1, 0) < 0)
		return -1;
	return 0;
}

/* ------------------------------------------------------------------------------------------ */
/* DMI vendor / product normalisation (names are runtime data only)                           */
/* ------------------------------------------------------------------------------------------ */

static void lower_copy(const char *s, char *out, size_t n)
{
	size_t i;
	for (i = 0; s[i] && i + 1 < n; i++)
		out[i] = (char)tolower((unsigned char)s[i]);
	out[i] = '\0';
}

static int is_placeholder(const char *s)
{
	static const char *const ph[] = {
		"to be filled by o.e.m.", "to be filled by o.e.m", "to be filled by oem", "system manufacturer",
		"system product name", "system version", "default string", "default", "o.e.m.", "o.e.m", "oem",
		"oem oem", "not applicable", "n/a", "na", "none", "null", "unknown", "not specified", "not available",
		"undefined", "invalid", "empty", "type1productconfigid", "chassis manufacturer", "base board manufacturer",
		"motherboard manufacturer", "manufacturer", "product name", "x.x", "0", "00", "000", "1234567890",
		"0123456789", "123456789", "xxxxx", "xxxxxxxx", "-", ".", "_", "all series", "standard", "pc", NULL};
	char low[256];
	size_t i, len;
	int alnum = 0;
	if (!s || !*s)
		return 1;
	lower_copy(s, low, sizeof low);
	for (i = 0; ph[i]; i++)
		if (!strcmp(low, ph[i]))
			return 1;
	if (strstr(low, "to be filled") || strstr(low, "o.e.m.") || strstr(low, "default string"))
		return 1;
	len = strlen(low);
	for (i = 0; i < len; i++)
		if (isalnum((unsigned char)low[i]))
			alnum = 1;
	return !alnum;
}

/* strip company-form suffixes like "Inc.", "Co., Ltd", "Corporation" (repeatedly) */
static void strip_suffixes(char *s)
{
	static const char *const suf[] = {", inc.", ", inc", " inc.", " inc", " co., ltd.", " co., ltd", " co.,ltd.",
					  " co.,ltd", " co. ltd.", " co. ltd", " co ltd", " ltd.", " ltd", ",", " corporation",
					  " corp.", " corp", " co.", " gmbh", " ag", " s.a.", " sa", " llc", " limited",
					  " incorporated", " company", " international", " computer", " electronics",
					  " technology", " technologies", " pte.", " pty", " b.v.", " s.p.a.", " ab", NULL};
	int changed = 1;
	while (changed) {
		size_t len = strlen(s), i;
		char low[256];
		changed = 0;
		while (len && (s[len - 1] == ' ' || s[len - 1] == ',' || s[len - 1] == '.'))
			s[--len] = '\0';
		lower_copy(s, low, sizeof low);
		for (i = 0; suf[i]; i++) {
			size_t n = strlen(suf[i]);
			if (len > n + 1 && !strcmp(low + len - n, suf[i])) {
				s[len - n] = '\0';
				changed = 1;
				break;
			}
		}
	}
}

/* "EXAMPLE" -> "Example": runs of more than 4 upper-case letters become title case; shorter runs
 * (acronyms such as "XY" or "ABCD") and mixed case ("ExAmpLe") are kept as the firmware wrote them. */
static void fix_case(char *s)
{
	size_t i = 0;
	while (s[i]) {
		size_t j = i, k;
		int lower = 0;
		while (isalpha((unsigned char)s[j])) {
			if (islower((unsigned char)s[j]))
				lower = 1;
			j++;
		}
		if (j - i > 4 && !lower)
			for (k = i + 1; k < j; k++)
				s[k] = (char)tolower((unsigned char)s[k]);
		i = j > i ? j : i + 1;
	}
}

/* Case-insensitive "starts with word": s begins with w followed by a space (or w equals s). */
static const char *after_word_prefix(const char *s, const char *w)
{
	size_t n = strlen(w);
	if (!n || strncasecmp(s, w, n))
		return NULL;
	if (s[n] == '\0')
		return s + n;
	return s[n] == ' ' ? s + n + 1 : NULL;
}

/* A model/type code rather than a name: one word, no lower-case letters ("20XW0026GE", "82KU"). */
static int is_type_code(const char *s)
{
	size_t i;
	if (!s || !*s)
		return 0;
	for (i = 0; s[i]; i++)
		if (s[i] == ' ' || islower((unsigned char)s[i]))
			return 0;
	return 1;
}

/*
 * vendor_out: display name of the PC maker, "" if unknown.
 * product_out: display name of the model, "" if unknown.
 * Generic rules only: the names come from the running PC's DMI data; there is no table of makers.
 */
static void normalise_identity(const char *sys_vendor, const char *product_name, const char *product_version,
			       const char *board_vendor, char *vendor_out, size_t vn, char *product_out, size_t pn)
{
	char v[256];
	const char *src = NULL, *rest;
	vendor_out[0] = '\0';
	product_out[0] = '\0';
	if (!is_placeholder(sys_vendor))
		src = sys_vendor;
	else if (!is_placeholder(board_vendor))
		src = board_vendor;
	if (product_name && !is_placeholder(product_name))
		snprintf(product_out, pn, "%s", product_name);
	if (src) {
		snprintf(v, sizeof v, "%s", src);
		strip_suffixes(v);
		fix_case(v);
		if (!is_placeholder(v))
			snprintf(vendor_out, vn, "%s", v);
	}
	/* Some firmware puts a machine-type code in product_name and the model name in product_version
	 * (sometimes prefixed with the maker's name). Use product_version then. */
	if (product_version && !is_placeholder(product_version) && strlen(product_version) > 3 &&
	    isalpha((unsigned char)product_version[0]) && strchr(product_version, ' ') &&
	    (!product_out[0] || is_type_code(product_out))) {
		rest = vendor_out[0] ? after_word_prefix(product_version, vendor_out) : NULL;
		if (rest && strlen(rest) > 1)
			snprintf(product_out, pn, "%s", rest);
		else if (!rest)
			snprintf(product_out, pn, "%s", product_version);
	}
}

/* ------------------------------------------------------------------------------------------ */
/* screen size                                                                                */
/* ------------------------------------------------------------------------------------------ */

static int parse_wh(const char *s, int *w, int *h)
{
	char *end;
	long a, b;
	errno = 0;
	a = strtol(s, &end, 10);
	if (end == s || (*end != 'x' && *end != ',' && *end != 'X'))
		return -1;
	s = end + 1;
	b = strtol(s, &end, 10);
	if (end == s || errno || a < 64 || b < 64 || a > 16384 || b > 16384)
		return -1;
	*w = (int)a;
	*h = (int)b;
	return 0;
}

static int cmpstr(const void *a, const void *b) { return strcmp(*(char *const *)a, *(char *const *)b); }

static int detect_screen(const char *drm_dir, const char *fb_dir, int *w, int *h, const char **how)
{
	DIR *d = opendir(drm_dir);
	char line[64];
	if (d) {
		struct dirent *e;
		char *names[64];
		int n = 0, i, found = 0;
		while ((e = readdir(d)) && n < 64)
			if (!strncmp(e->d_name, "card", 4) && strchr(e->d_name, '-'))
				names[n++] = strdup(e->d_name);
		closedir(d);
		qsort(names, (size_t)n, sizeof names[0], cmpstr);
		for (i = 0; i < n; i++) {
			char sub[PATH_MAX];
			if (!names[i] || found)
				goto next;
			snprintf(sub, sizeof sub, "%s/%s", drm_dir, names[i]);
			if (read_text(sub, "status", line, sizeof line) < 0 || strcmp(line, "connected"))
				goto next;
			if (read_text(sub, "modes", line, sizeof line) == 0 && parse_wh(line, w, h) == 0) {
				found = 1;
				*how = "drm";
			}
		next:
			free(names[i]);
		}
		if (found)
			return 0;
	}
	if (read_text(fb_dir, "virtual_size", line, sizeof line) == 0 && parse_wh(line, w, h) == 0) {
		*how = "fb";
		return 0;
	}
	*w = 1920;
	*h = 1080;
	*how = "default";
	return 0;
}

/* ------------------------------------------------------------------------------------------ */
/* JSON                                                                                       */
/* ------------------------------------------------------------------------------------------ */

static void json_str(FILE *f, const char *s)
{
	fputc('"', f);
	for (; s && *s; s++) {
		unsigned char c = (unsigned char)*s;
		if (c == '"' || c == '\\')
			fprintf(f, "\\%c", c);
		else if (c < 0x20 || c >= 0x7f)
			fprintf(f, "\\u%04x", c);
		else
			fputc(c, f);
	}
	fputc('"', f);
}

/* ------------------------------------------------------------------------------------------ */
/* main                                                                                       */
/* ------------------------------------------------------------------------------------------ */

/* "Maker Model" for the line under the card; names are DMI data, never logos */
static void make_label(const char *vendor, const char *product, char *out, size_t n)
{
	char lv[256], lp[256];
	size_t vl = strlen(vendor);
	out[0] = '\0';
	lower_copy(vendor, lv, sizeof lv);
	lower_copy(product, lp, sizeof lp);
	if (!vendor[0] && !product[0])
		return;
	if (!product[0])
		snprintf(out, n, "%s", vendor);
	else if (!vendor[0])
		snprintf(out, n, "%s", product);
	else if (!strncmp(lp, lv, vl) && (lp[vl] == ' ' || lp[vl] == '\0'))
		snprintf(out, n, "%s", product);
	else
		snprintf(out, n, "%s %s", vendor, product);
	if (strlen(out) > 64) {
		out[61] = out[62] = out[63] = '.';
		out[64] = '\0';
	}
}

/* Lower g_max_pixels from MemAvailable in a /proc/meminfo-style file (no change if unreadable). */
static void limit_pixels_by_memory(const char *meminfo)
{
	FILE *f = fopen(meminfo, "r");
	char line[256];
	unsigned long long kb;
	if (!f)
		return;
	while (fgets(line, sizeof line, f)) {
		if (sscanf(line, "MemAvailable: %llu kB", &kb) == 1) {
			uint64_t lim = (uint64_t)kb * 1024 / 4 / BYTES_PER_PIXEL_PEAK;
			if (lim < ((uint64_t)1 << 20)) /* the 512 px Altura OS mark must always fit */
				lim = (uint64_t)1 << 20;
			if (lim < g_max_pixels)
				g_max_pixels = lim;
			break;
		}
	}
	fclose(f);
}

static void usage(FILE *f)
{
	fprintf(f,
		"Usage: altura-brandglass [options]\n"
		"Renders the Altura OS glass boot splash from the firmware boot logo (ACPI BGRT).\n\n"
		"  --bgrt-dir DIR    BGRT sysfs directory (default /sys/firmware/acpi/bgrt)\n"
		"  --dmi-dir DIR     DMI sysfs directory (default /sys/class/dmi/id)\n"
		"  --out-dir DIR     output directory (default /run/altura); images go to DIR/plymouth\n"
		"  --fallback PNG    logo used without BGRT (default /usr/share/altura/brandboot/altura-mark.png)\n"
		"  --width N --height N   target screen size (default: detected, else 1920x1080)\n"
		"  --drm-dir DIR, --fb-dir DIR   where the screen size is detected\n"
		"  --meminfo FILE                MemAvailable source for the image size limit (/proc/meminfo)\n"
		"  --budget-ms N     render fewer sheen frames (at least %d) when a run would take longer (%d)\n"
		"  --frames N        sheen animation frames (1..%d, default %d)\n"
		"  --no-bgrt         ignore the firmware logo (render the fallback)\n"
		"  --quiet           no messages on stderr\n"
		"  --normalize SYS_VENDOR [PRODUCT [BOARD_VENDOR [PRODUCT_VERSION]]]\n"
		"                    print the normalised vendor and product (tab separated) and exit\n"
		"  --version\n",
		MIN_ADAPTED_FRAMES, DEFAULT_BUDGET_MS, MAX_FRAMES, DEFAULT_FRAMES);
}

static double now_ms(void)
{
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return ts.tv_sec * 1000.0 + ts.tv_nsec / 1e6;
}

static void unlink_in(const char *dir, const char *name)
{
	char p[PATH_MAX];
	int n = snprintf(p, sizeof p, "%s/%s", dir, name);
	if (n > 0 && n < (int)sizeof p)
		unlink(p);
}

static int mkdir_p(const char *path)
{
	char tmp[PATH_MAX], *p;
	if (snprintf(tmp, sizeof tmp, "%s", path) >= (int)sizeof tmp)
		return -1;
	for (p = tmp + 1; *p; p++)
		if (*p == '/') {
			*p = '\0';
			if (mkdir(tmp, 0755) < 0 && errno != EEXIST)
				return -1;
			*p = '/';
		}
	if (mkdir(tmp, 0755) < 0 && errno != EEXIST)
		return -1;
	return 0;
}

int main(int argc, char **argv)
{
	const char *bgrt_dir = "/sys/firmware/acpi/bgrt", *dmi_dir = "/sys/class/dmi/id", *out_dir = "/run/altura";
	const char *fallback = "/usr/share/altura/brandboot/altura-mark.png";
	const char *drm_dir = "/sys/class/drm", *fb_dir = "/sys/class/graphics/fb0", *screen_how = "option";
	const char *meminfo = "/proc/meminfo";
	int budget_ms = DEFAULT_BUDGET_MS, frames_requested = 0;
	int width = 0, height = 0, frames = DEFAULT_FRAMES, no_bgrt = 0, i, failures = 0;
	char sys_vendor[256] = "", product[256] = "", product_version[256] = "", board_vendor[256] = "";
	char vendor_disp[256], product_disp[256], label[256], plydir[PATH_MAX];
	const char *logo_source = "fallback", *reason = NULL, *keyed = "none";
	long status = -1, xoff = -1, yoff = -1, btype = -1;
	bmp_info_t binfo;
	img_t logo = {0, 0, NULL}, scaled = {0, 0, NULL}, mark = {0, 0, NULL};
	int have_logo = 0, have_mark = 0, chromatic = 0, logo_w = 0, logo_h = 0, src_w = 0, src_h = 0;
	float mean_l = 1.0f, render_scale, center_y = 0.382f;
	rgb_t dom = hexrgb(PAL_SKY);
	layout_t L;
	double t0 = now_ms();

	memset(&binfo, 0, sizeof binfo);
	alarm(10); /* never hold up the boot: a hang ends the process (SIGALRM) */
	for (i = 1; i < argc; i++) {
		const char *a = argv[i];
#define NEED_ARG()                                                     \
	do {                                                           \
		if (i + 1 >= argc) {                                   \
			fprintf(stderr, "altura-brandglass: %s needs a value\n", a); \
			return 2;                                      \
		}                                                      \
	} while (0)
		if (!strcmp(a, "--bgrt-dir")) { NEED_ARG(); bgrt_dir = argv[++i]; }
		else if (!strcmp(a, "--dmi-dir")) { NEED_ARG(); dmi_dir = argv[++i]; }
		else if (!strcmp(a, "--out-dir")) { NEED_ARG(); out_dir = argv[++i]; }
		else if (!strcmp(a, "--fallback")) { NEED_ARG(); fallback = argv[++i]; }
		else if (!strcmp(a, "--drm-dir")) { NEED_ARG(); drm_dir = argv[++i]; }
		else if (!strcmp(a, "--fb-dir")) { NEED_ARG(); fb_dir = argv[++i]; }
		else if (!strcmp(a, "--meminfo")) { NEED_ARG(); meminfo = argv[++i]; }
		else if (!strcmp(a, "--budget-ms")) { NEED_ARG(); budget_ms = atoi(argv[++i]); }
		else if (!strcmp(a, "--width")) { NEED_ARG(); width = atoi(argv[++i]); }
		else if (!strcmp(a, "--height")) { NEED_ARG(); height = atoi(argv[++i]); }
		else if (!strcmp(a, "--frames")) { NEED_ARG(); frames = atoi(argv[++i]); }
		else if (!strcmp(a, "--no-bgrt")) no_bgrt = 1;
		else if (!strcmp(a, "--quiet")) g_quiet = 1;
		else if (!strcmp(a, "--version")) { printf("altura-brandglass %s\n", BG_VERSION); return 0; }
		else if (!strcmp(a, "--help") || !strcmp(a, "-h")) { usage(stdout); return 0; }
		else if (!strcmp(a, "--normalize")) {
			char sv[256] = "", pr[256] = "", bv[256] = "", pv[256] = "";
			const char *in[4] = {NULL, NULL, NULL, NULL};
			char *dst[4] = {sv, pr, bv, pv};
			int k;
			for (k = 0; k < 4 && i + 1 < argc; k++)
				in[k] = argv[++i];
			/* same cleaning as read_text(): printable ASCII, trimmed, whitespace collapsed */
			for (k = 0; k < 4; k++) {
				const char *s = in[k] ? in[k] : "";
				size_t o = 0;
				int sp = 0;
				for (; *s && o + 2 < 256; s++) {
					unsigned char c = (unsigned char)*s;
					if (c == ' ' || c == '\t' || c == '\n') { sp = 1; continue; }
					if (c < 0x20 || c >= 0x7f) continue;
					if (sp && o) dst[k][o++] = ' ';
					sp = 0;
					dst[k][o++] = (char)c;
				}
				dst[k][o] = '\0';
			}
			normalise_identity(sv, pr, pv, bv, vendor_disp, sizeof vendor_disp, product_disp, sizeof product_disp);
			make_label(vendor_disp, product_disp, label, sizeof label);
			printf("%s\t%s\t%s\n", vendor_disp, product_disp, label);
			return 0;
		} else {
			fprintf(stderr, "altura-brandglass: unknown option %s\n", a);
			usage(stderr);
			return 2;
		}
#undef NEED_ARG
	}
	if (frames < 1)
		frames = 1;
	if (frames > MAX_FRAMES)
		frames = MAX_FRAMES;
	crc_init();
	limit_pixels_by_memory(meminfo);

	/* screen */
	if (width >= 64 && height >= 64 && width <= 16384 && height <= 16384) {
		L.sw = width;
		L.sh = height;
	} else {
		detect_screen(drm_dir, fb_dir, &L.sw, &L.sh, &screen_how);
	}
	render_scale = 1.0f;
	if (L.sw > MAX_RENDER_W || L.sh > MAX_RENDER_H)
		render_scale = fminf((float)MAX_RENDER_W / L.sw, (float)MAX_RENDER_H / L.sh);
	L.rw = (int)lroundf(L.sw * render_scale);
	L.rh = (int)lroundf(L.sh * render_scale);
	if (L.rw < 64) L.rw = 64;
	if (L.rh < 64) L.rh = 64;
	L.u = fminf(L.rw / 1920.0f, L.rh / 1080.0f);
	if (L.u < 0.2f)
		L.u = 0.2f;
	L.cw = (int)lroundf(600 * L.u);
	L.ch = (int)lroundf(372 * L.u);
	L.radius = 34 * L.u;
	L.margin = (int)lroundf(60 * L.u);

	/* identity */
	read_text(dmi_dir, "sys_vendor", sys_vendor, sizeof sys_vendor);
	read_text(dmi_dir, "product_name", product, sizeof product);
	read_text(dmi_dir, "product_version", product_version, sizeof product_version);
	read_text(dmi_dir, "board_vendor", board_vendor, sizeof board_vendor);
	normalise_identity(sys_vendor, product, product_version, board_vendor, vendor_disp, sizeof vendor_disp,
			   product_disp, sizeof product_disp);
	make_label(vendor_disp, product_disp, label, sizeof label);

	/* firmware logo */
	if (no_bgrt) {
		reason = "disabled";
	} else if (read_long(bgrt_dir, "status", &status) < 0) {
		reason = "no-bgrt";
	} else if (!(status & 1)) {
		reason = "bgrt-not-displayed";
	} else if (read_long(bgrt_dir, "type", &btype) == 0 && btype != 0) {
		reason = "bgrt-not-bmp";
	} else {
		char path[PATH_MAX];
		size_t len = 0;
		uint8_t *buf;
		read_long(bgrt_dir, "xoffset", &xoff);
		read_long(bgrt_dir, "yoffset", &yoff);
		snprintf(path, sizeof path, "%s/image", bgrt_dir);
		buf = read_file(path, MAX_FILE, &len);
		if (!buf) {
			reason = "bgrt-unreadable";
		} else {
			const char *e = bmp_decode(buf, len, &logo, &binfo);
			free(buf);
			if (e) {
				reason = e;
			} else if (logo.w < 8 || logo.h < 8) {
				reason = "bgrt-too-small";
				img_free(&logo);
			} else {
				src_w = logo.w;
				src_h = logo.h;
				keyed = key_background(&logo);
				if (crop_visible(&logo, 1) < 0) {
					reason = "bgrt-blank";
					img_free(&logo);
				} else {
					have_logo = 1;
					logo_source = "bgrt";
				}
			}
		}
	}
	{
		/* the Altura OS mark: the logo when there is no firmware logo, and the small mark next to the name */
		size_t len = 0;
		uint8_t *buf = read_file(fallback, 16u << 20, &len);
		if (buf) {
			const char *e = png_decode(buf, len, &mark);
			free(buf);
			if (!e && crop_visible(&mark, 0) == 0)
				have_mark = 1;
			else
				logmsg("fallback image %s: %s", fallback, e ? e : "blank");
		} else {
			logmsg("cannot read fallback image %s", fallback);
		}
	}
	if (!have_logo) {
		keyed = "none";
		if (have_mark && img_alloc(&logo, mark.w, mark.h) == 0) {
			memcpy(logo.px, mark.px, (size_t)mark.w * mark.h * 4 * sizeof(float));
			have_logo = 1;
		}
	}
	if (have_logo) {
		float bw = L.cw - 2 * 64 * L.u, bh = L.ch - 2 * 60 * L.u, s;
		dom = dominant_color(&logo, &chromatic, &mean_l);
		if (!strcmp(logo_source, "bgrt")) {
			/* keep the firmware's own size (it was drawn for this screen), only shrink to fit */
			s = fminf(render_scale, fminf(bw / logo.w, bh / logo.h));
		} else {
			float target = 196 * L.u; /* the Altura OS mark */
			s = fminf(target / logo.w, target / logo.h);
		}
		logo_w = (int)lroundf(logo.w * s);
		logo_h = (int)lroundf(logo.h * s);
		if (logo_w < 1) logo_w = 1;
		if (logo_h < 1) logo_h = 1;
		if (logo_w == logo.w && logo_h == logo.h) {
			scaled = logo;
			logo.px = NULL;
		} else if (resample(&logo, &scaled, logo_w, logo_h) < 0) {
			have_logo = 0;
		}
		img_free(&logo);
	}
	L.light = have_logo && !strcmp(logo_source, "bgrt") && mean_l < 0.30f;
	/*
	 * Where the card goes: firmware that follows the usual guidance centres its logo at 38.2 % of the
	 * height, others (OVMF, for one) at 50 %. When the BGRT offsets fit the detected screen, keep the
	 * logo exactly where the firmware drew it so it does not jump when the splash starts.
	 */
	if (!strcmp(logo_source, "bgrt") && strcmp(screen_how, "default") && yoff >= 0 && xoff >= 0 &&
	    yoff + src_h <= L.sh && xoff + src_w <= L.sw) {
		float r = (yoff + src_h * 0.5f) / (float)L.sh;
		if (r >= 0.30f && r <= 0.60f)
			center_y = r;
	}
	L.center_y = center_y;
	{
		/* glow colour: the logo colour, made luminous but not garish */
		float h, s, v;
		rgb_t base = chromatic ? dom : hexrgb(PAL_SKY);
		rgb_to_hsv(base.r, base.g, base.b, &h, &s, &v);
		L.tint = hsv_to_rgb(h, fminf(s, 0.72f), 1.0f);
	}

	/* output */
	if (snprintf(plydir, sizeof plydir, "%s/plymouth", out_dir) >= (int)sizeof plydir || mkdir_p(plydir) < 0) {
		fprintf(stderr, "altura-brandglass: cannot create %s: %s\n", plydir, strerror(errno));
		return 1;
	}
	if (render_background(plydir, &L) < 0)
		failures++;
	if (render_card(plydir, &L) < 0)
		failures++;
	if (have_logo) {
		if (img_write(plydir, "logo.png", &scaled) < 0)
			failures++;
	} else {
		unlink_in(plydir, "logo.png");
	}
	img_free(&scaled);
	if (have_mark) {
		img_t small;
		int ms = (int)lroundf(30 * L.u);
		if (ms < 8)
			ms = 8;
		if (resample(&mark, &small, (int)lroundf((float)ms * mark.w / (mark.w > mark.h ? mark.w : mark.h)),
			     (int)lroundf((float)ms * mark.h / (mark.w > mark.h ? mark.w : mark.h))) == 0) {
			if (img_write(plydir, "mark.png", &small) < 0)
				failures++;
			img_free(&small);
		}
	} else {
		unlink_in(plydir, "mark.png");
	}
	img_free(&mark);
	/* marker for the theme: the logo is the firmware's own, already on screen, so do not fade it in */
	if (!strcmp(logo_source, "bgrt")) {
		img_t dot;
		if (img_alloc(&dot, 1, 1) == 0) {
			if (img_write(plydir, "source-bgrt.png", &dot) < 0)
				failures++;
			img_free(&dot);
		}
	} else {
		unlink_in(plydir, "source-bgrt.png");
	}
	frames_requested = frames;
	for (i = 0; i < frames; i++) {
		double fs = now_ms();
		if (render_sheen(plydir, &L, i, frames) < 0)
			failures++;
		/* The renderer runs before udev and holds up the boot. On a slow CPU (or under emulation)
		 * render fewer frames: frame 0 is the same for any frame count, so it is timed and the count
		 * is chosen from what is left of the budget. */
		if (i == 0 && frames > MIN_ADAPTED_FRAMES) {
			double ft = now_ms() - fs, left = budget_ms - (now_ms() - t0);
			int fit = frames;
			if (ft > 0.0)
				fit = left <= ft ? 1 : (int)fmin((double)frames, left / ft) + 1;
			if (fit < MIN_ADAPTED_FRAMES)
				fit = MIN_ADAPTED_FRAMES;
			if (fit < frames)
				frames = fit;
		}
	}
	for (i = frames; i < 100; i++) { /* remove frames left over from an earlier run */
		char n[32];
		snprintf(n, sizeof n, "sheen-%02d.png", i);
		unlink_in(plydir, n);
	}
	if (render_extras(plydir, &L) < 0)
		failures++;
	{
		/* layout hint for the theme (a Plymouth script cannot read files): the width of this
		   transparent 1-pixel-high image is the card centre's height on screen, in 1/1000 */
		img_t hint;
		if (img_alloc(&hint, (int)lroundf(center_y * 1000.0f), 1) == 0) {
			if (img_write(plydir, "layout.png", &hint) < 0)
				failures++;
			img_free(&hint);
		}
	}
	{
		char tmp[PATH_MAX];
		int fd = open_tmp(plydir, "label.txt", tmp, sizeof tmp);
		if (fd < 0 || commit_tmp(fd, tmp, plydir, "label.txt",
					 !write_all(fd, (const uint8_t *)label, strlen(label)) &&
						 !write_all(fd, (const uint8_t *)"\n", 1)) < 0)
			failures++;
	}

	/* brand.json, written last */
	{
		char tmp[PATH_MAX];
		int fd = open_tmp(out_dir, "brand.json", tmp, sizeof tmp);
		FILE *f;
		int ok;
		if (fd < 0 || !(f = fdopen(fd, "w"))) {
			if (fd >= 0)
				close(fd);
			fprintf(stderr, "altura-brandglass: cannot write brand.json\n");
			return 1;
		}
		fprintf(f, "{\n  \"generator\": \"altura-brandglass %s\",\n  \"vendor\": ", BG_VERSION);
		json_str(f, vendor_disp);
		fprintf(f, ",\n  \"product\": ");
		json_str(f, product_disp);
		fprintf(f, ",\n  \"label\": ");
		json_str(f, label);
		fprintf(f, ",\n  \"vendor_raw\": ");
		json_str(f, sys_vendor);
		fprintf(f, ",\n  \"product_raw\": ");
		json_str(f, product);
		fprintf(f, ",\n  \"product_version_raw\": ");
		json_str(f, product_version);
		fprintf(f, ",\n  \"board_vendor_raw\": ");
		json_str(f, board_vendor);
		fprintf(f, ",\n  \"logo_source\": \"%s\",\n  \"fallback_reason\": ", logo_source);
		if (!strcmp(logo_source, "bgrt"))
			fputs("null", f);
		else
			json_str(f, reason ? reason : "unknown");
		fprintf(f, ",\n  \"logo\": %s,\n", have_logo ? "true" : "false");
		fprintf(f, "  \"logo_width\": %d,\n  \"logo_height\": %d,\n", have_logo ? logo_w : 0, have_logo ? logo_h : 0);
		fprintf(f, "  \"bgrt\": {\"status\": %ld, \"xoffset\": %ld, \"yoffset\": %ld, \"width\": %d, \"height\": %d, "
			   "\"bpp\": %d, \"top_down\": %s, \"keyed\": \"%s\"},\n",
			status, xoff, yoff, src_w, src_h, binfo.bpp, binfo.top_down ? "true" : "false", keyed);
		fprintf(f, "  \"dominant_color\": \"#%02x%02x%02x\",\n  \"logo_is_colourful\": %s,\n",
			to8(dom.r, 0), to8(dom.g, 0), to8(dom.b, 0), chromatic ? "true" : "false");
		fprintf(f, "  \"card_style\": \"%s\",\n  \"card_center_y\": %.3f,\n", L.light ? "light" : "dark", center_y);
		fprintf(f, "  \"screen\": {\"width\": %d, \"height\": %d, \"detected_by\": \"%s\"},\n", L.sw, L.sh, screen_how);
		fprintf(f, "  \"render\": {\"width\": %d, \"height\": %d, \"card_width\": %d, \"card_height\": %d, "
			   "\"card_margin\": %d},\n",
			L.rw, L.rh, L.cw, L.ch, L.margin);
		fprintf(f, "  \"frames\": %d,\n  \"frames_requested\": %d,\n  \"image_dir\": ", frames, frames_requested);
		json_str(f, plydir);
		fprintf(f, ",\n  \"errors\": %d,\n  \"elapsed_ms\": %.1f\n}\n", failures, now_ms() - t0);
		ok = !ferror(f);
		if (fflush(f) != 0)
			ok = 0;
		/* commit_tmp closes the descriptor; detach it from the FILE first */
		{
			int fd2 = dup(fd);
			fclose(f);
			if (fd2 < 0 || commit_tmp(fd2, tmp, out_dir, "brand.json", ok) < 0) {
				fprintf(stderr, "altura-brandglass: cannot write brand.json\n");
				return 1;
			}
		}
	}
	logmsg("%s logo (%s), vendor \"%s\", %dx%d, %.0f ms", logo_source, reason ? reason : "ok", vendor_disp, L.rw, L.rh,
	       now_ms() - t0);
	return failures ? 1 : 0;
}
