/* SPDX-License-Identifier: MIT
 *
 * rvplay: the video player of the Internet Recovery "Recovery Apps" (JKM-LX2, unofficial; not
 * tested on a phone). Plays video and sound files with the FFmpeg libraries (LGPL-2.1-or-later
 * build: no GPL or non-free parts; only the mov/mp4, matroska/webm, mp3, ogg and wav demuxers and
 * the h264, vp9, vp8, aac, opus, mp3, vorbis and PCM decoders; no network, no protocols: every
 * file is read through a file descriptor) and draws through fbkit on the framebuffer.
 *
 *   rvplay --player [--audio MIXERFILE]   the player (started by rapp-run as uid 10000, no
 *                                         groups): its own file list, from the descriptors
 *                                         rapp-run opened (RAPP_MEDIA_FDS / RAPP_MEDIA_NAMES); no
 *                                         sound unless --audio names the mixer file AND rapp-run
 *                                         handed over the playback device (RAPP_PCM_FD; rvaudio.c)
 *   rvplay --probe-fd N | --probe FILE    prints what the file holds and exits 0 when this player
 *                                         can play it, 2 when not, 3 when it cannot be read (a
 *                                         video needs its picture decoder; sound it cannot decode
 *                                         is marked ",unsupported" and left out when playing; a
 *                                         sound-only file needs its sound decoder)
 *   rvplay --selftest FILE [--at SECONDS] decodes the whole file, draws one frame (scaled to fit,
 *                                         black bars) on the screen or a fake framebuffer (fbkit
 *                                         FBKIT_FB + FBKIT_FAKE_GEOMETRY) and checks it ran clean
 *   rvplay --mixer-list | --mixer-check FILE   sound controls of the phone / does FILE match them
 *   rvplay --mixer-apply FILE | --mixer-restore FILE < SAVED   set FILE's controls (old values
 *                                         on stdout) / set them back (rapp-run mixer, never media)
 *   rvplay --version
 *   rvplay --player [--dir DIR ...] [FILE ...]   PC tests: files by path instead of descriptors
 *
 * Screen: portrait, the video scaled to fit with black bars. A tap pauses and shows the controls
 * (Play, a seek bar to drag, Back to the list); Power closes the player. Software decoding in
 * threads (FFmpeg frame threads + one demux/decode thread + one sound thread); late frames are
 * dropped (and non-reference frames skipped while far behind) to keep pictures in time.
 */
#define _GNU_SOURCE
#include <ctype.h>
#include <errno.h>
#include <math.h>
#include <fcntl.h>
#include <dirent.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include <linux/input.h>

#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/avutil.h>
#include <libavutil/channel_layout.h>
#include <libavutil/imgutils.h>
#include <libavutil/opt.h>
#include <libswresample/swresample.h>
#include <libswscale/swscale.h>

#include "fbkit.h"
#include "rvaudio.h"
#include "rvdraw.h"

#define RVPLAY_VERSION "1"
#define MAX_FILES 40
#define MAX_LONG 1920             /* the picture's longer side ... */
#define MAX_SHORT 1088            /* ... and its shorter side (landscape or portrait) */
#define VQ 4                       /* decoded pictures waiting for their time */
#define AOUT_RATE 48000
#define ARING_FRAMES (AOUT_RATE * 2)
#define DEC_THREADS 4              /* FFmpeg frame threads (rapp-run allows 24 tasks) */

/* colours of the Recovery Utilities screens */
#define C_BG0 RV_RGB(0x10, 0x14, 0x22)
#define C_BG1 RV_RGB(0x07, 0x09, 0x10)
#define C_CARD RV_RGB(0x17, 0x1C, 0x2D)
#define C_LINE RV_RGB(0x2A, 0x30, 0x44)
#define C_TEXT RV_RGB(0xF4, 0xF6, 0xFB)
#define C_MUTED RV_RGB(0x8E, 0x96, 0xAD)
#define C_ACCENT RV_RGB(0x5B, 0x7C, 0xFA)
#define C_WARN RV_RGB(0xF2, 0xB8, 0x4B)
#define C_BLACK RV_RGB(0, 0, 0)

static const char *const EXTS[] = { "mp4", "m4v", "mov", "mkv", "webm", "mp3", "ogg", "opus", "m4a", "wav" };
static const char *const AUDIO_EXTS[] = { "mp3", "ogg", "opus", "m4a", "wav" };

static double now_s(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return (double)t.tv_sec + (double)t.tv_nsec / 1e9;
}

static const char *ext_of(const char *name)
{
	const char *d = strrchr(name, '.');
	return d ? d + 1 : "";
}

static int has_ext(const char *name, const char *const *list, size_t n)
{
	const char *e = ext_of(name);
	size_t i;
	for (i = 0; i < n; i++)
		if (strcasecmp(e, list[i]) == 0)
			return 1;
	return 0;
}

/* ------------------------------------------------------------------ reading through a descriptor */

struct fdio {
	int fd;
	int64_t pos, size;
};

static int fd_read(void *op, uint8_t *buf, int n)
{
	struct fdio *io = op;
	ssize_t r;
	do
		r = pread(io->fd, buf, (size_t)n, (off_t)io->pos);
	while (r < 0 && errno == EINTR);
	if (r == 0)
		return AVERROR_EOF;
	if (r < 0)
		return AVERROR(errno);
	io->pos += r;
	return (int)r;
}

static int64_t fd_seek(void *op, int64_t off, int whence)
{
	struct fdio *io = op;
	int64_t p;
	if (whence & AVSEEK_SIZE)
		return io->size;
	switch (whence & ~AVSEEK_FORCE) {
	case SEEK_SET: p = off; break;
	case SEEK_CUR: p = io->pos + off; break;
	case SEEK_END: p = io->size + off; break;
	default: return AVERROR(EINVAL);
	}
	if (p < 0)
		return AVERROR(EINVAL);
	io->pos = p;
	return p;
}

struct media {
	AVFormatContext *fmt;
	AVIOContext *avio;
	struct fdio io;
	int vidx, aidx;
	AVCodecContext *vdec, *adec;
	double start, duration;
	char audio_skipped[32];     /* a video's sound that cannot be decoded here (then played without it) */
};

static void media_close(struct media *m)
{
	if (m->vdec)
		avcodec_free_context(&m->vdec);
	if (m->adec)
		avcodec_free_context(&m->adec);
	if (m->fmt)
		avformat_close_input(&m->fmt);
	if (m->avio) {
		av_freep(&m->avio->buffer);
		avio_context_free(&m->avio);
	}
	memset(m, 0, sizeof(*m));
	m->vidx = m->aidx = -1;
}

static int is_video_codec(enum AVCodecID id)
{
	return id == AV_CODEC_ID_H264 || id == AV_CODEC_ID_VP9 || id == AV_CODEC_ID_VP8;
}

static AVCodecContext *open_decoder(AVStream *st, int threads, char *err, size_t errlen)
{
	const AVCodec *c = avcodec_find_decoder(st->codecpar->codec_id);
	AVCodecContext *d;
	if (c == NULL) {
		snprintf(err, errlen, "no decoder for %s", avcodec_get_name(st->codecpar->codec_id));
		return NULL;
	}
	d = avcodec_alloc_context3(c);
	if (d == NULL || avcodec_parameters_to_context(d, st->codecpar) < 0) {
		snprintf(err, errlen, "decoder setup failed");
		avcodec_free_context(&d);
		return NULL;
	}
	d->pkt_timebase = st->time_base;
	d->thread_count = threads;
	d->thread_type = FF_THREAD_FRAME | FF_THREAD_SLICE;
	if (avcodec_open2(d, c, NULL) < 0) {
		snprintf(err, errlen, "cannot open the %s decoder", c->name);
		avcodec_free_context(&d);
		return NULL;
	}
	return d;
}

/* 0 ok; else err says why. want_audio = 0: a video's sound stream is not opened (muted player,
 * probe); a sound-only file always needs its decoder. A video whose sound has no decoder here
 * (AC-3, DTS, FLAC, ...) still opens: it plays without sound (audio_skipped names the codec). */
static int media_open(struct media *m, int fd, int threads, int want_audio, char *err, size_t errlen)
{
	struct stat st;
	uint8_t *buf;
	int r;

	memset(m, 0, sizeof(*m));
	m->vidx = m->aidx = -1;
	if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) {
		snprintf(err, errlen, "not a file");
		return -1;
	}
	m->io.fd = fd;
	m->io.size = st.st_size;
	buf = av_malloc(65536);
	m->avio = buf ? avio_alloc_context(buf, 65536, 0, &m->io, fd_read, NULL, fd_seek) : NULL;
	m->fmt = avformat_alloc_context();
	if (m->avio == NULL || m->fmt == NULL) {
		if (m->avio == NULL)
			av_free(buf);
		snprintf(err, errlen, "out of memory");
		media_close(m);
		return -1;
	}
	m->fmt->pb = m->avio;
	m->fmt->flags |= AVFMT_FLAG_CUSTOM_IO;
	r = avformat_open_input(&m->fmt, NULL, NULL, NULL);
	if (r < 0) {
		m->fmt = NULL; /* freed by avformat_open_input */
		snprintf(err, errlen, "not a video or sound file this player knows");
		media_close(m);
		return -1;
	}
	if (avformat_find_stream_info(m->fmt, NULL) < 0) {
		snprintf(err, errlen, "the file is damaged or incomplete");
		media_close(m);
		return -1;
	}
	m->start = m->fmt->start_time != AV_NOPTS_VALUE ? (double)m->fmt->start_time / AV_TIME_BASE : 0;
	m->duration = m->fmt->duration != AV_NOPTS_VALUE ? (double)m->fmt->duration / AV_TIME_BASE : 0;
	r = av_find_best_stream(m->fmt, AVMEDIA_TYPE_VIDEO, -1, -1, NULL, 0);
	if (r >= 0 && !(m->fmt->streams[r]->disposition & AV_DISPOSITION_ATTACHED_PIC))
		m->vidx = r;
	r = av_find_best_stream(m->fmt, AVMEDIA_TYPE_AUDIO, -1, m->vidx, NULL, 0);
	if (r >= 0)
		m->aidx = r;
	if (m->vidx < 0 && m->aidx < 0) {
		snprintf(err, errlen, "no picture or sound in it");
		media_close(m);
		return -1;
	}
	if (m->vidx >= 0) {
		AVCodecParameters *p = m->fmt->streams[m->vidx]->codecpar;
		if (!is_video_codec(p->codec_id)) {
			snprintf(err, errlen, "video format %s is not supported (H.264, VP9, VP8 only)", avcodec_get_name(p->codec_id));
			media_close(m);
			return -1;
		}
		/* up to 1920x1088 either way round: phone videos are often upright (1080x1920) */
		if (p->width < 16 || p->height < 16 || FFMAX(p->width, p->height) > MAX_LONG
		    || FFMIN(p->width, p->height) > MAX_SHORT) {
			snprintf(err, errlen, "picture size %dx%d not supported (largest 1920x1088 or 1088x1920)", p->width, p->height);
			media_close(m);
			return -1;
		}
		m->vdec = open_decoder(m->fmt->streams[m->vidx], threads, err, errlen);
		if (m->vdec == NULL) {
			media_close(m);
			return -1;
		}
	}
	if (m->aidx >= 0 && (want_audio || m->vidx < 0)) {
		m->adec = open_decoder(m->fmt->streams[m->aidx], 1, err, errlen);
		if (m->adec == NULL) {
			if (m->vidx < 0) {
				media_close(m);
				return -1;
			}
			snprintf(m->audio_skipped, sizeof(m->audio_skipped), "%s",
				 avcodec_get_name(m->fmt->streams[m->aidx]->codecpar->codec_id));
			m->aidx = -1;
			err[0] = 0;
		}
	}
	return 0;
}

static double frame_time(const struct media *m, int idx, int64_t ts)
{
	if (ts == AV_NOPTS_VALUE)
		return -1;
	return ts * av_q2d(m->fmt->streams[idx]->time_base) - m->start;
}

/* ------------------------------------------------------------------ probe */

static const char *suggest_ext(const struct media *m)
{
	const char *f = m->fmt->iformat->name;
	enum AVCodecID v = m->vidx >= 0 ? m->fmt->streams[m->vidx]->codecpar->codec_id : AV_CODEC_ID_NONE;
	enum AVCodecID a = m->aidx >= 0 ? m->fmt->streams[m->aidx]->codecpar->codec_id : AV_CODEC_ID_NONE;
	if (strstr(f, "mp4"))
		return m->vidx >= 0 ? "mp4" : "m4a";
	if (strstr(f, "matroska")) {
		int web = (v == AV_CODEC_ID_NONE || v == AV_CODEC_ID_VP8 || v == AV_CODEC_ID_VP9)
			  && (a == AV_CODEC_ID_NONE || a == AV_CODEC_ID_OPUS || a == AV_CODEC_ID_VORBIS);
		return web ? "webm" : "mkv";
	}
	if (strcmp(f, "ogg") == 0)
		return a == AV_CODEC_ID_OPUS && m->vidx < 0 ? "opus" : "ogg";
	if (strcmp(f, "mp3") == 0)
		return "mp3";
	if (strcmp(f, "wav") == 0)
		return "wav";
	return "bin";
}

/* decodes until one picture (or, for sound only, one block of sound) comes out */
static int test_decode(struct media *m)
{
	AVPacket *pkt = av_packet_alloc();
	AVFrame *fr = av_frame_alloc();
	int got = 0, n = 0;
	int want = m->vidx >= 0 ? m->vidx : m->aidx;
	AVCodecContext *d = m->vidx >= 0 ? m->vdec : m->adec;
	while (!got && n < 2000 && av_read_frame(m->fmt, pkt) >= 0) {
		n++;
		if (pkt->stream_index == want && avcodec_send_packet(d, pkt) >= 0)
			got = avcodec_receive_frame(d, fr) >= 0;
		av_packet_unref(pkt);
	}
	if (!got && avcodec_send_packet(d, NULL) >= 0)
		got = avcodec_receive_frame(d, fr) >= 0;
	av_frame_free(&fr);
	av_packet_free(&pkt);
	return got;
}

static int probe(int fd)
{
	struct media m;
	char err[160];
	AVCodecParameters *vp, *ap;
	/* the rules of the player: a video needs its picture decoder only (its sound is played
	 * when there is sound and a decoder for it); a sound-only file needs its sound decoder */
	if (media_open(&m, fd, 1, 0, err, sizeof(err)) != 0) {
		printf("unsupported: %s\n", err);
		return strcmp(err, "not a file") == 0 ? 3 : 2;
	}
	vp = m.vidx >= 0 ? m.fmt->streams[m.vidx]->codecpar : NULL;
	ap = m.aidx >= 0 ? m.fmt->streams[m.aidx]->codecpar : NULL;
	if (!test_decode(&m)) {
		printf("unsupported: nothing could be decoded\n");
		media_close(&m);
		return 2;
	}
	printf("ok format=%s ext=%s duration=%.1f", m.fmt->iformat->name, suggest_ext(&m), m.duration);
	if (vp)
		printf(" video=%s,%dx%d", avcodec_get_name(vp->codec_id), vp->width, vp->height);
	if (ap)
		printf(" audio=%s,%dHz,%dch%s", avcodec_get_name(ap->codec_id), ap->sample_rate, ap->ch_layout.nb_channels,
		       avcodec_find_decoder(ap->codec_id) ? "" : ",unsupported");
	printf("\n");
	media_close(&m);
	return 0;
}

/* ------------------------------------------------------------------ the player */

struct vframe {
	uint32_t *px;
	double pts;
	int serial;
};

struct player {
	struct media m;
	pthread_t dec_thread, aud_thread;
	int have_dec_thread, have_aud_thread;
	pthread_mutex_t lock;
	pthread_cond_t cond;
	/* picture placement on the screen */
	int dx, dy, dw, dh;
	struct SwsContext *sws;
	struct vframe q[VQ];
	int qhead, qlen;
	/* control, under lock */
	int quit, serial, seek_req, eof, paused;
	double seek_to, skip_until;
	/* clock (wall, or the sound card while sound plays) */
	double clk_pts, clk_time;
	int aclk_valid;
	int clock_from_frame;       /* start the clock at the next picture shown (start, seek) */
	double aclk_pts, aclk_time;
	/* sound */
	SwrContext *swr;
	AVChannelLayout swr_layout; /* what swr was set up for: a frame that differs sets it up again */
	int swr_fmt, swr_rate;
	int16_t *abuf;              /* the resampler's output (stereo frames) */
	int abuf_frames;
	int16_t *ring;
	int rhead, rlen;            /* frames */
	double ring_end_pts;        /* time of the frame after the last one in the ring */
	struct rva_pcm *pcm;
	int volume, audio_failed;
	/* statistics */
	long shown, dropped, decoded, audio_frames;
	double last_pts;
};

static double clock_now(struct player *p)
{
	double t = now_s();
	if (p->paused)
		return p->clk_pts;
	if (p->aclk_valid)
		return p->aclk_pts + (t - p->aclk_time);
	return p->clk_pts + (t - p->clk_time);
}

static void clock_set(struct player *p, double pts)
{
	p->clk_pts = pts;
	p->clk_time = now_s();
	p->aclk_valid = 0;
}

/* A queue slot for a w x h picture. swscale's SIMD converters write whole blocks of pixels, past
 * the end of a row when the width is not a multiple of the block (a same-size 1080x1920 picture
 * overran an exact-size buffer by 32 bytes): one spare row and 256 bytes after the picture. */
static uint32_t *picture_alloc(int w, int h)
{
	uint32_t *px = av_malloc((size_t)w * (size_t)(h + 1) * 4 + 256);
	if (px)
		memset(px, 0, (size_t)w * (size_t)(h + 1) * 4 + 256);
	return px;
}

/* scale one decoded picture into a queue slot (picture size dw x dh, 0x00RRGGBB) */
static int scale_into(struct player *p, AVFrame *fr, uint32_t *dst)
{
	uint8_t *d[4] = { (uint8_t *)dst, NULL, NULL, NULL };
	int ls[4] = { p->dw * 4, 0, 0, 0 };
	p->sws = sws_getCachedContext(p->sws, fr->width, fr->height, (enum AVPixelFormat)fr->format, p->dw, p->dh,
				      AV_PIX_FMT_BGR0, SWS_BILINEAR, NULL, NULL, NULL);
	if (p->sws == NULL)
		return -1;
	sws_scale(p->sws, (const uint8_t *const *)fr->data, fr->linesize, 0, fr->height, d, ls);
	return 0;
}

static void ring_clear(struct player *p)
{
	p->rhead = p->rlen = 0;
	p->ring_end_pts = -1;
}

/* the decoder thread: reads packets, decodes, scales pictures into the queue, sound into the ring */
static void handle_seek(struct player *p)
{
	int64_t ts = (int64_t)((p->seek_to + p->m.start) * AV_TIME_BASE);
	pthread_mutex_unlock(&p->lock);
	avformat_seek_file(p->m.fmt, -1, INT64_MIN, ts, ts, 0);
	if (p->m.vdec)
		avcodec_flush_buffers(p->m.vdec);
	if (p->m.adec)
		avcodec_flush_buffers(p->m.adec);
	pthread_mutex_lock(&p->lock);
	p->serial++;
	p->qlen = 0;
	ring_clear(p);
	p->skip_until = p->seek_to;
	p->eof = 0;
	p->seek_req = 0;
	clock_set(p, p->seek_to);
	pthread_cond_broadcast(&p->cond);
}

static void video_frame(struct player *p, AVFrame *fr, int serial)
{
	double pts = frame_time(&p->m, p->m.vidx, fr->best_effort_timestamp), late;
	struct vframe *slot;
	if (pts < 0)
		pts = p->last_pts >= 0 ? p->last_pts + 0.033 : 0;
	p->decoded++;
	pthread_mutex_lock(&p->lock);
	if (serial != p->serial || p->seek_req || p->quit) {
		pthread_mutex_unlock(&p->lock);
		return;
	}
	if (pts < p->skip_until - 0.001) { /* before the point a seek asked for */
		pthread_mutex_unlock(&p->lock);
		return;
	}
	p->skip_until = -1;
	/* already late and something newer will come: not worth scaling */
	late = p->paused ? 0 : clock_now(p) - pts;
	if (late > 0.15 && p->qlen == 0 && p->shown > 0) {
		p->dropped++;
		pthread_mutex_unlock(&p->lock);
		/* far behind: skip pictures nothing refers to until it catches up */
		p->m.vdec->skip_frame = late > 0.5 ? AVDISCARD_NONREF : AVDISCARD_DEFAULT;
		return;
	}
	p->m.vdec->skip_frame = AVDISCARD_DEFAULT;
	while (p->qlen == VQ && !p->quit && !p->seek_req && serial == p->serial)
		pthread_cond_wait(&p->cond, &p->lock);
	if (p->quit || p->seek_req || serial != p->serial) {
		pthread_mutex_unlock(&p->lock);
		return;
	}
	slot = &p->q[(p->qhead + p->qlen) % VQ];
	pthread_mutex_unlock(&p->lock);
	/* only this thread writes slots that are not in the queue yet */
	if (scale_into(p, fr, slot->px) != 0)
		return;
	pthread_mutex_lock(&p->lock);
	if (serial == p->serial && !p->seek_req) {
		slot->pts = pts;
		slot->serial = serial;
		p->qlen++;
		p->last_pts = pts;
		pthread_cond_broadcast(&p->cond);
	}
	pthread_mutex_unlock(&p->lock);
}

static void audio_frame(struct player *p, AVFrame *fr, int serial)
{
	int16_t *tmp;
	uint8_t *out[1];
	double pts = frame_time(&p->m, p->m.aidx, fr->best_effort_timestamp);
	int n, done = 0;
	if (fr->nb_samples <= 0 || fr->sample_rate <= 0 || fr->ch_layout.nb_channels <= 0 || fr->extended_data == NULL)
		return;
	/* a stream may change its layout, rate or sample format midway: never feed such a frame
	 * to a resampler made for the old one */
	if (p->swr != NULL && (fr->format != p->swr_fmt || fr->sample_rate != p->swr_rate
			       || av_channel_layout_compare(&fr->ch_layout, &p->swr_layout) != 0))
		swr_free(&p->swr);
	if (p->swr == NULL) {
		AVChannelLayout stereo = AV_CHANNEL_LAYOUT_STEREO;
		av_channel_layout_uninit(&p->swr_layout);
		if (swr_alloc_set_opts2(&p->swr, &stereo, AV_SAMPLE_FMT_S16, AOUT_RATE, &fr->ch_layout,
					(enum AVSampleFormat)fr->format, fr->sample_rate, 0, NULL) < 0
		    || swr_init(p->swr) < 0 || av_channel_layout_copy(&p->swr_layout, &fr->ch_layout) < 0) {
			swr_free(&p->swr);
			p->audio_failed = 1;
			return;
		}
		p->swr_fmt = fr->format;
		p->swr_rate = fr->sample_rate;
	}
	/* room for everything this frame makes (low sample rates make more than they hold), so
	 * nothing piles up inside the resampler */
	n = swr_get_out_samples(p->swr, fr->nb_samples);
	if (n <= 0 || n > 1 << 20)
		return;
	if (n > p->abuf_frames) {
		int16_t *b = realloc(p->abuf, (size_t)n * 2 * sizeof(int16_t));
		if (b == NULL)
			return;
		p->abuf = b;
		p->abuf_frames = n;
	}
	tmp = p->abuf;
	out[0] = (uint8_t *)tmp;
	n = swr_convert(p->swr, out, p->abuf_frames, (const uint8_t **)fr->extended_data, fr->nb_samples);
	if (n <= 0)
		return;
	p->audio_frames += n;
	if (p->pcm == NULL)
		return; /* decoded only (self test, or the sound card failed) */
	pthread_mutex_lock(&p->lock);
	if (pts >= 0 && pts < p->skip_until - 0.001) {
		pthread_mutex_unlock(&p->lock);
		return;
	}
	if (p->ring_end_pts < 0)
		p->ring_end_pts = pts >= 0 ? pts : 0;
	while (done < n && !p->quit && !p->seek_req && serial == p->serial && !p->audio_failed) {
		int room = ARING_FRAMES - p->rlen, k, i;
		if (room == 0) {
			pthread_cond_wait(&p->cond, &p->lock);
			continue;
		}
		k = n - done < room ? n - done : room;
		for (i = 0; i < k; i++) {
			int at = (p->rhead + p->rlen + i) % ARING_FRAMES;
			p->ring[2 * at] = tmp[2 * (done + i)];
			p->ring[2 * at + 1] = tmp[2 * (done + i) + 1];
		}
		p->rlen += k;
		done += k;
		p->ring_end_pts += (double)k / AOUT_RATE;
		pthread_cond_broadcast(&p->cond);
	}
	pthread_mutex_unlock(&p->lock);
}

static void decode_packet(struct player *p, AVCodecContext *d, AVPacket *pkt, int is_video, int serial)
{
	AVFrame *fr = av_frame_alloc();
	if (fr == NULL)
		return;
	if (avcodec_send_packet(d, pkt) >= 0)
		while (avcodec_receive_frame(d, fr) >= 0) {
			if (is_video)
				video_frame(p, fr, serial);
			else
				audio_frame(p, fr, serial);
			av_frame_unref(fr);
		}
	av_frame_free(&fr);
}

static void *decoder(void *arg)
{
	struct player *p = arg;
	AVPacket *pkt = av_packet_alloc();
	pthread_mutex_lock(&p->lock);
	while (!p->quit && pkt) {
		int serial, r;
		if (p->seek_req) {
			handle_seek(p);
			continue;
		}
		if (p->eof) {
			pthread_cond_wait(&p->cond, &p->lock);
			continue;
		}
		serial = p->serial;
		pthread_mutex_unlock(&p->lock);
		r = av_read_frame(p->m.fmt, pkt);
		if (r < 0) {
			/* end of the file (or a read error): drain the decoders */
			if (p->m.vdec)
				decode_packet(p, p->m.vdec, NULL, 1, serial);
			if (p->m.adec)
				decode_packet(p, p->m.adec, NULL, 0, serial);
			pthread_mutex_lock(&p->lock);
			if (serial == p->serial && !p->seek_req)
				p->eof = 1;
			pthread_cond_broadcast(&p->cond);
			continue;
		}
		if (pkt->stream_index == p->m.vidx && p->m.vdec)
			decode_packet(p, p->m.vdec, pkt, 1, serial);
		else if (pkt->stream_index == p->m.aidx && p->m.adec)
			decode_packet(p, p->m.adec, pkt, 0, serial);
		av_packet_unref(pkt);
		pthread_mutex_lock(&p->lock);
	}
	pthread_mutex_unlock(&p->lock);
	av_packet_free(&pkt);
	return NULL;
}

/* the sound thread: ring -> sound card, with the volume (capped) applied; drives the clock */
static void *sound(void *arg)
{
	struct player *p = arg;
	int16_t buf[1024 * 2];
	pthread_mutex_lock(&p->lock);
	while (!p->quit) {
		int n, i, vol;
		double pts;
		if (p->paused || p->rlen == 0 || p->seek_req) {
			struct timespec ts;
			clock_gettime(CLOCK_REALTIME, &ts);
			ts.tv_nsec += 20 * 1000 * 1000;
			if (ts.tv_nsec >= 1000000000L) {
				ts.tv_sec++;
				ts.tv_nsec -= 1000000000L;
			}
			if (p->paused || p->seek_req)
				p->aclk_valid = 0;
			pthread_cond_timedwait(&p->cond, &p->lock, &ts);
			continue;
		}
		n = p->rlen < 1024 ? p->rlen : 1024;
		vol = p->volume;
		for (i = 0; i < n; i++) {
			int at = (p->rhead + i) % ARING_FRAMES;
			buf[2 * i] = (int16_t)(p->ring[2 * at] * vol / 100);
			buf[2 * i + 1] = (int16_t)(p->ring[2 * at + 1] * vol / 100);
		}
		p->rhead = (p->rhead + n) % ARING_FRAMES;
		p->rlen -= n;
		pts = p->ring_end_pts - (double)p->rlen / AOUT_RATE; /* time after these frames */
		pthread_cond_broadcast(&p->cond);
		pthread_mutex_unlock(&p->lock);
		if (rva_write(p->pcm, buf, (unsigned)n) < 0) {
			pthread_mutex_lock(&p->lock);
			p->audio_failed = 1;
			p->aclk_valid = 0;
			clock_set(p, clock_now(p));
			break;
		}
		pthread_mutex_lock(&p->lock);
		if (!p->seek_req && !p->paused) {
			p->aclk_pts = pts - (double)rva_delay(p->pcm) / AOUT_RATE;
			p->aclk_time = now_s();
			p->aclk_valid = 1;
		}
	}
	pthread_mutex_unlock(&p->lock);
	return NULL;
}

/* ------------------------------------------------------------------ the app: screens */

struct mfile {
	int fd;
	char name[128];
	char where;           /* 'm' memory (downloaded this session), 's' microSD */
	long long size;
	int audio_only;
};

struct app {
	struct fbkit k;
	struct rvsurf scr, vid;
	uint8_t *out;
	int out_stride;
	struct mfile f[MAX_FILES];
	int nf, skipped;
	int audio_on;
	struct rva_cfg acfg;
	int volume;
	char toast[200];
	double toast_until;
	int scroll;
};

static int U(const struct app *a, int v)
{
	return v * a->k.xres / 1080;
}

static void present(struct app *a, const struct rvsurf *s, int y0, int y1)
{
	rv_convert(s, a->out, a->out_stride, (int)a->k.format, y0, y1);
	fbkit_show(&a->k, a->out, a->out_stride, y0, y1);
}

static void background(struct app *a)
{
	int y;
	for (y = 0; y < a->scr.h; y++) {
		int t = y * 255 / (a->scr.h > 1 ? a->scr.h - 1 : 1);
		uint32_t c = RV_RGB((0x10 * (255 - t) + 0x07 * t) / 255, (0x14 * (255 - t) + 0x09 * t) / 255,
				    (0x22 * (255 - t) + 0x10 * t) / 255);
		rv_fill(&a->scr, 0, y, a->scr.w, 1, c);
	}
}

static void icon_play(struct rvsurf *s, int cx, int cy, int r, uint32_t c)
{
	int pts[6] = { cx - r * 2 / 5, cy - r / 2, cx - r * 2 / 5, cy + r / 2, cx + r * 3 / 5, cy };
	rv_poly(s, pts, 3, c, 255);
}

static void icon_note(struct rvsurf *s, int cx, int cy, int r, uint32_t c)
{
	rv_circle(s, cx - r / 4, cy + r / 3, r / 4, c, 255);
	rv_line(s, cx - r / 4 + r / 4 - 3, cy + r / 3, cx - r / 4 + r / 4 - 3, cy - r / 2, r / 8, c, 255);
	rv_line(s, cx - r / 4 + r / 4 - 3, cy - r / 2, cx + r / 2, cy - r / 3, r / 8, c, 255);
}

/* a speaker; crossed out when muted */
static void icon_speaker(struct rvsurf *s, int x, int cy, int h, int muted, uint32_t c)
{
	int body[8] = { x, cy - h / 6, x + h / 4, cy - h / 6, x + h / 4, cy + h / 6, x, cy + h / 6 };
	int cone[8] = { x + h / 4, cy - h / 6, x + h / 2, cy - h / 2 + 2, x + h / 2, cy + h / 2 - 2, x + h / 4, cy + h / 6 };
	rv_poly(s, body, 4, c, 255);
	rv_poly(s, cone, 4, c, 255);
	if (muted) {
		rv_line(s, x + h * 5 / 8, cy - h / 5, x + h * 9 / 8 - h / 8, cy + h / 5, h / 10 + 1, c, 255);
		rv_line(s, x + h * 5 / 8, cy + h / 5, x + h * 9 / 8 - h / 8, cy - h / 5, h / 10 + 1, c, 255);
	} else {
		rv_ring(s, x + h / 2, cy, h / 3, h / 12 + 1, c, 255);
	}
}

static void chevron_left(struct rvsurf *s, int x, int cy, int h, uint32_t c)
{
	rv_line(s, x + h / 2, cy - h / 2, x, cy, h / 7 + 2, c, 255);
	rv_line(s, x, cy, x + h / 2, cy + h / 2, h / 7 + 2, c, 255);
}

static void human_size(long long b, char *out, size_t n)
{
	if (b >= 1073741824LL)
		snprintf(out, n, "%.1f GB", b / 1073741824.0);
	else if (b >= 1048576)
		snprintf(out, n, "%lld MB", (b + 524288) / 1048576);
	else
		snprintf(out, n, "%lld KB", (b + 1023) / 1024);
}

static void fmt_time(double s, char *out, size_t n)
{
	long t = s > 0 ? (long)(s + 0.5) : 0;
	if (t >= 3600)
		snprintf(out, n, "%ld:%02ld:%02ld", t / 3600, (t / 60) % 60, t % 60);
	else
		snprintf(out, n, "%ld:%02ld", t / 60, t % 60);
}

/* list screen geometry */
#define ROW_H 168
static int list_top(const struct app *a) { return U(a, 300); }
static int list_bottom(const struct app *a) { return a->k.yres - U(a, 330); }

static int max_scroll(const struct app *a)
{
	int h = a->nf * U(a, ROW_H) - (list_bottom(a) - list_top(a));
	return h > 0 ? h : 0;
}

static void draw_toast(struct app *a, struct rvsurf *s)
{
	int w, h = U(a, 120), y;
	if (a->toast[0] == 0 || now_s() > a->toast_until)
		return;
	w = rv_text_width(&rvf_small, a->toast) + U(a, 80);
	if (w > s->w - U(a, 64))
		w = s->w - U(a, 64);
	y = s->h - U(a, 560);
	rv_round_rect(s, (s->w - w) / 2, y, w, h, h / 2, RV_RGB(0x24, 0x2A, 0x3E), 240);
	rv_text_c(s, &rvf_small, s->w / 2, y + h / 2 + rvf_small.ascent / 2 - 2, a->toast, C_TEXT, w - U(a, 60));
}

static void draw_list(struct app *a)
{
	struct rvsurf *s = &a->scr;
	int top = list_top(a), bot = list_bottom(a), i, x = U(a, 48), w = s->w - 2 * x;
	int cw = U(a, 230), ch = U(a, 100), cx = s->w - U(a, 56) - cw, cy = U(a, 92);
	char sub[160], sz[32];

	background(a);
	/* rows (drawn first; header and footer cover what scrolled out) */
	if (a->nf > 0)
		rv_round_rect(s, x, top - a->scroll, w, a->nf * U(a, ROW_H), U(a, 36), C_CARD, 255);
	for (i = 0; i < a->nf; i++) {
		int ry = top + i * U(a, ROW_H) - a->scroll, ic = U(a, 104);
		const struct mfile *f = &a->f[i];
		if (ry + U(a, ROW_H) < top || ry > bot)
			continue;
		rv_round_rect(s, x + U(a, 32), ry + (U(a, ROW_H) - ic) / 2, ic, ic, U(a, 26), C_ACCENT, f->audio_only ? 110 : 255);
		if (f->audio_only)
			icon_note(s, x + U(a, 32) + ic / 2, ry + U(a, ROW_H) / 2, ic / 2, C_TEXT);
		else
			icon_play(s, x + U(a, 32) + ic / 2 + 4, ry + U(a, ROW_H) / 2, ic / 2, C_TEXT);
		rv_text(s, &rvf_body, x + U(a, 170), ry + U(a, 74), f->name, C_TEXT, w - U(a, 200));
		human_size(f->size, sz, sizeof(sz));
		snprintf(sub, sizeof(sub), "%s \xc2\xb7 %s%s", f->where == 's' ? "microSD card" : "Downloaded (in memory)", sz,
			 f->audio_only && !a->audio_on ? " \xc2\xb7 sound only" : "");
		rv_text(s, &rvf_small, x + U(a, 170), ry + U(a, 126), sub, C_MUTED, w - U(a, 200));
		if (i + 1 < a->nf)
			rv_fill(s, x + U(a, 170), ry + U(a, ROW_H) - 1, w - U(a, 200), 2, C_LINE);
	}
	/* header */
	{
		struct rvsurf hs = *s;
		int y;
		for (y = 0; y < top && y < s->h; y++) {
			int t = y * 255 / (s->h - 1);
			rv_fill(&hs, 0, y, s->w, 1, RV_RGB((0x10 * (255 - t) + 0x07 * t) / 255, (0x14 * (255 - t) + 0x09 * t) / 255,
						       (0x22 * (255 - t) + 0x10 * t) / 255));
		}
	}
	rv_text(s, &rvf_title, U(a, 64), U(a, 170), "Videos", C_TEXT, 0);
	rv_round_rect(s, cx, cy, cw, ch, ch / 2, RV_RGB(0x24, 0x2A, 0x3E), 255);
	rv_text_c(s, &rvf_body, cx + cw / 2, cy + ch / 2 + rvf_body.ascent / 2 - 4, "Close", C_TEXT, cw);
	rv_text(s, &rvf_small, U(a, 64), U(a, 246), "microSD card (InternetRecovery/media) and downloads", C_MUTED, s->w - U(a, 128));
	/* footer */
	rv_fill(s, 0, bot, s->w, s->h - bot, C_BG1);
	rv_fill(s, 0, bot, s->w, 2, C_LINE);
	if (a->audio_on) {
		icon_speaker(s, U(a, 64), bot + U(a, 90), U(a, 64), 0, C_TEXT);
		snprintf(sub, sizeof(sub), "Sound on (volume up to %d%%)", a->acfg.cap);
		rv_text(s, &rvf_body, U(a, 160), bot + U(a, 104), sub, C_TEXT, s->w - U(a, 200));
		rv_text(s, &rvf_small, U(a, 160), bot + U(a, 160), "Volume keys change it while a video plays.", C_MUTED, s->w - U(a, 200));
	} else {
		icon_speaker(s, U(a, 64), bot + U(a, 90), U(a, 64), 1, C_WARN);
		rv_text(s, &rvf_body, U(a, 160), bot + U(a, 104), "No sound in recovery", C_TEXT, s->w - U(a, 200));
		rv_text(s, &rvf_small, U(a, 160), bot + U(a, 160), "Videos play without sound here.", C_MUTED, s->w - U(a, 200));
	}
	if (a->skipped > 0) {
		snprintf(sub, sizeof(sub), "%d file%s not listed: use letters, digits, . - _ in names", a->skipped,
			 a->skipped == 1 ? "" : "s");
		rv_text(s, &rvf_small, U(a, 64), bot + U(a, 232), sub, C_WARN, s->w - U(a, 128));
	} else {
		rv_text(s, &rvf_small, U(a, 64), bot + U(a, 232), "Power closes the player.", C_MUTED, s->w - U(a, 128));
	}
	if (a->nf == 0) {
		int my = (top + bot) / 2;
		rv_text_c(s, &rvf_body, s->w / 2, my - U(a, 40), "No videos yet", C_TEXT, s->w - U(a, 128));
		rv_text_c(s, &rvf_small, s->w / 2, my + U(a, 30), "Put files in InternetRecovery/media on the microSD", C_MUTED, s->w - U(a, 96));
		rv_text_c(s, &rvf_small, s->w / 2, my + U(a, 80), "card, or use Download a video link.", C_MUTED, s->w - U(a, 96));
	}
	draw_toast(a, s);
	present(a, s, 0, s->h);
}

static void set_toast(struct app *a, const char *msg)
{
	snprintf(a->toast, sizeof(a->toast), "%s", msg);
	a->toast_until = now_s() + 4;
}

/* ------------------------------------------------------------------ the app: playing */

enum { OV_NONE = 0, OV_PAUSED = 1 };

struct pview {
	int overlay;
	int seeking;              /* dragging the knob */
	double seek_preview;
	int at_end;
	double hint_until;        /* "Tap to pause" */
	int need_frame;           /* show the next picture even while paused (after a seek) */
	double shown_pts;
	const char *name;
	int audio_only;
};

static int bar_y(const struct app *a) { return a->k.yres - U(a, 250); }
static int bar_x0(const struct app *a) { return U(a, 72); }
static int bar_x1(const struct app *a) { return a->k.xres - U(a, 72); }
static int play_cy(const struct app *a, const struct player *p) { return p->dh > 0 ? p->dy + p->dh / 2 : a->k.yres / 2; }

static void draw_overlay(struct app *a, struct player *p, struct pview *v)
{
	struct rvsurf *s = &a->scr;
	double dur = p->m.duration, pos = v->seeking ? v->seek_preview : v->shown_pts, frac;
	int bx0 = bar_x0(a), bx1 = bar_x1(a), by = bar_y(a), kx, cy = play_cy(a, p);
	char t1[32], t2[32], line[160];

	/* top: back to the list, the name */
	rv_shade(s, 0, 0, s->w, U(a, 260), C_BG1, 190);
	chevron_left(s, U(a, 64), U(a, 112), U(a, 50), C_TEXT);
	rv_text(s, &rvf_body, U(a, 112), U(a, 128), "Videos", C_TEXT, 0);
	rv_text(s, &rvf_small, U(a, 64), U(a, 220), v->name, C_MUTED, s->w - U(a, 128));
	/* centre: play */
	rv_circle(s, s->w / 2, cy, U(a, 120), RV_RGB(0xFF, 0xFF, 0xFF), 230);
	icon_play(s, s->w / 2 + U(a, 10), cy, U(a, 120), RV_RGB(0x10, 0x14, 0x22));
	if (v->at_end)
		rv_text_c(s, &rvf_small, s->w / 2, cy + U(a, 190), "Play again", C_TEXT, 0);
	else if (!v->seeking) {
		int pw = rv_text_width(&rvf_small, "Paused") + U(a, 48), ph = U(a, 64);
		rv_round_rect(s, (s->w - pw) / 2, cy + U(a, 190) - ph / 2 - rvf_small.ascent / 3, pw, ph, ph / 2, C_BG1, 170);
		rv_text_c(s, &rvf_small, s->w / 2, cy + U(a, 190), "Paused", C_TEXT, 0);
	}
	/* bottom: times, seek bar, sound */
	rv_shade(s, 0, s->h - U(a, 460), s->w, U(a, 460), C_BG1, 200);
	fmt_time(pos, t1, sizeof(t1));
	fmt_time(dur, t2, sizeof(t2));
	rv_text(s, v->seeking ? &rvf_title : &rvf_body, bx0, by - U(a, 60), t1, C_TEXT, 0);
	if (dur > 0)
		rv_text(s, &rvf_body, bx1 - rv_text_width(&rvf_body, t2), by - U(a, 60), t2, C_MUTED, 0);
	frac = dur > 0 ? pos / dur : 0;
	if (frac < 0)
		frac = 0;
	if (frac > 1)
		frac = 1;
	kx = bx0 + (int)((bx1 - bx0) * frac);
	rv_round_rect(s, bx0, by - U(a, 6), bx1 - bx0, U(a, 12), U(a, 6), RV_RGB(0x4A, 0x52, 0x6A), 255);
	rv_round_rect(s, bx0, by - U(a, 6), kx - bx0 + U(a, 6), U(a, 12), U(a, 6), C_ACCENT, 255);
	rv_circle(s, kx, by, v->seeking ? U(a, 36) : U(a, 26), C_TEXT, 255);
	if (dur <= 0)
		rv_text(s, &rvf_small, bx0, by + U(a, 80), "Length unknown: seeking may not work.", C_MUTED, 0);
	if (a->audio_on && !p->audio_failed) {
		icon_speaker(s, bx0, by + U(a, 150), U(a, 56), 0, C_TEXT);
		snprintf(line, sizeof(line), "Volume %d%%", a->volume);
		rv_text(s, &rvf_small, bx0 + U(a, 90), by + U(a, 166), line, C_TEXT, 0);
		rv_circle(s, bx1 - U(a, 230), by + U(a, 150), U(a, 56), RV_RGB(0x24, 0x2A, 0x3E), 255);
		rv_fill(s, bx1 - U(a, 230) - U(a, 22), by + U(a, 147), U(a, 44), U(a, 7), C_TEXT);
		rv_circle(s, bx1 - U(a, 56), by + U(a, 150), U(a, 56), RV_RGB(0x24, 0x2A, 0x3E), 255);
		rv_fill(s, bx1 - U(a, 56) - U(a, 22), by + U(a, 147), U(a, 44), U(a, 7), C_TEXT);
		rv_fill(s, bx1 - U(a, 56) - U(a, 3), by + U(a, 128), U(a, 7), U(a, 44), C_TEXT);
	} else {
		icon_speaker(s, bx0, by + U(a, 150), U(a, 56), 1, C_WARN);
		rv_text(s, &rvf_small, bx0 + U(a, 90), by + U(a, 166),
			a->audio_on ? "The sound card stopped: no sound" : "No sound in recovery", C_TEXT, 0);
	}
}

static void draw_audio_only(struct app *a, struct pview *v)
{
	struct rvsurf *s = &a->vid;
	int cy = s->h / 2;
	rv_fill(s, 0, 0, s->w, s->h, C_BG1);
	rv_circle(s, s->w / 2, cy - U(a, 80), U(a, 150), C_CARD, 255);
	icon_note(s, s->w / 2, cy - U(a, 80), U(a, 150), C_ACCENT);
	rv_text_c(s, &rvf_body, s->w / 2, cy + U(a, 170), v->name, C_TEXT, s->w - U(a, 128));
}

/* the "Tap to pause" hint lives in the black bar under the picture (drawn once into vid, so
 * playing never needs a full-screen composition); none when the picture leaves no room */
static int hint_y(const struct app *a) { return a->k.yres - U(a, 300); }

static void draw_hint(struct app *a, struct player *p, int on)
{
	const char *t = "Tap to pause \xc2\xb7 Power closes";
	int w = rv_text_width(&rvf_small, t) + U(a, 80), h = U(a, 110), y = hint_y(a);
	if (p->dh > 0 && p->dy + p->dh > y - U(a, 20))
		return;
	rv_fill(&a->vid, 0, y, a->vid.w, h, C_BLACK);
	if (on) {
		rv_round_rect(&a->vid, (a->vid.w - w) / 2, y, w, h, h / 2, RV_RGB(0x24, 0x2A, 0x3E), 255);
		rv_text_c(&a->vid, &rvf_small, a->vid.w / 2, y + h / 2 + rvf_small.ascent / 2 - 2, t, C_TEXT, 0);
	}
}

/* draws the current picture (vid) plus what lies on top, and shows it */
static void compose(struct app *a, struct player *p, struct pview *v, int full)
{
	int extra = v->overlay != OV_NONE || (a->toast[0] && now_s() < a->toast_until);
	if (!extra) {
		if (full || v->audio_only)
			present(a, &a->vid, 0, a->vid.h);
		else
			present(a, &a->vid, p->dy, p->dy + p->dh);
		return;
	}
	memcpy(a->scr.px, a->vid.px, (size_t)a->vid.w * (size_t)a->vid.h * 4);
	if (v->overlay != OV_NONE)
		draw_overlay(a, p, v);
	draw_toast(a, &a->scr);
	present(a, &a->scr, 0, a->scr.h);
}

static int player_start(struct app *a, struct player *p, int fd, char *err, size_t errlen)
{
	int i, sw, sh;
	AVRational sar;
	memset(p, 0, sizeof(*p));
	p->last_pts = -1;
	p->skip_until = -1;
	pthread_mutex_init(&p->lock, NULL);
	pthread_cond_init(&p->cond, NULL);
	if (media_open(&p->m, fd, DEC_THREADS, a->audio_on, err, errlen) != 0)
		return -1;
	if (p->m.vidx < 0 && !a->audio_on) {
		snprintf(err, errlen, "sound only, and there is no sound in recovery");
		media_close(&p->m);
		return -1;
	}
	if (p->m.vidx >= 0) {
		AVStream *st = p->m.fmt->streams[p->m.vidx];
		double ar;
		sw = st->codecpar->width;
		sh = st->codecpar->height;
		sar = av_guess_sample_aspect_ratio(p->m.fmt, st, NULL);
		ar = (double)sw / sh * (sar.num > 0 && sar.den > 0 ? av_q2d(sar) : 1.0);
		/* fit: the whole picture on the screen, black bars around it */
		p->dw = a->k.xres;
		p->dh = (int)(p->dw / ar + 0.5);
		if (p->dh > a->k.yres) {
			p->dh = a->k.yres;
			p->dw = (int)(p->dh * ar + 0.5);
		}
		p->dw &= ~1;
		p->dh &= ~1;
		if (p->dw < 2 || p->dh < 2) {
			snprintf(err, errlen, "odd picture shape");
			media_close(&p->m);
			return -1;
		}
		p->dx = (a->k.xres - p->dw) / 2;
		p->dy = (a->k.yres - p->dh) / 2;
		for (i = 0; i < VQ; i++) {
			p->q[i].px = picture_alloc(p->dw, p->dh);
			if (p->q[i].px == NULL) {
				snprintf(err, errlen, "not enough memory for this picture size");
				return -1;
			}
		}
	}
	if (a->audio_on && p->m.adec) {
		char aerr[128];
		p->ring = calloc((size_t)ARING_FRAMES * 2, sizeof(int16_t));
		p->pcm = p->ring ? rva_open(a->acfg.card, a->acfg.device, AOUT_RATE, aerr, sizeof(aerr)) : NULL;
		if (p->pcm == NULL) {
			fprintf(stderr, "rvplay: no sound: %s\n", p->ring ? aerr : "no memory");
			p->audio_failed = 1;
			if (p->m.vidx < 0) {
				snprintf(err, errlen, "the sound card could not be opened");
				return -1;
			}
		}
		p->volume = a->volume;
	}
	ring_clear(p);
	clock_set(p, 0);
	p->clock_from_frame = p->m.vidx >= 0;
	if (pthread_create(&p->dec_thread, NULL, decoder, p) != 0) {
		snprintf(err, errlen, "cannot start the decoder");
		return -1;
	}
	p->have_dec_thread = 1;
	if (p->pcm != NULL) {
		if (pthread_create(&p->aud_thread, NULL, sound, p) == 0)
			p->have_aud_thread = 1;
		else
			p->audio_failed = 1;
	}
	return 0;
}

static void player_stop(struct player *p)
{
	int i;
	pthread_mutex_lock(&p->lock);
	p->quit = 1;
	pthread_cond_broadcast(&p->cond);
	pthread_mutex_unlock(&p->lock);
	if (p->have_dec_thread)
		pthread_join(p->dec_thread, NULL);
	if (p->have_aud_thread)
		pthread_join(p->aud_thread, NULL);
	if (p->pcm)
		rva_close(p->pcm);
	for (i = 0; i < VQ; i++)
		av_free(p->q[i].px);
	free(p->ring);
	sws_freeContext(p->sws);
	swr_free(&p->swr);
	av_channel_layout_uninit(&p->swr_layout);
	free(p->abuf);
	media_close(&p->m);
	pthread_mutex_destroy(&p->lock);
	pthread_cond_destroy(&p->cond);
}

static void request_seek(struct player *p, struct pview *v, double to)
{
	if (to < 0)
		to = 0;
	if (p->m.duration > 0 && to > p->m.duration - 0.2)
		to = p->m.duration > 0.2 ? p->m.duration - 0.2 : 0;
	pthread_mutex_lock(&p->lock);
	p->seek_to = to;
	p->seek_req = 1;
	p->serial++;          /* pictures still queued are from before the seek */
	p->qlen = 0;
	ring_clear(p);
	p->clock_from_frame = p->m.vidx >= 0;
	p->paused = v->overlay != OV_NONE;
	clock_set(p, to);
	pthread_cond_broadcast(&p->cond);
	pthread_mutex_unlock(&p->lock);
	v->shown_pts = to;
	v->need_frame = 1;
	v->at_end = 0;
}

static void set_paused(struct player *p, int paused)
{
	pthread_mutex_lock(&p->lock);
	if (paused && !p->paused) {
		p->clk_pts = clock_now(p);
		p->paused = 1;
	} else if (!paused && p->paused) {
		p->paused = 0;
		clock_set(p, p->clk_pts);
	}
	pthread_cond_broadcast(&p->cond);
	pthread_mutex_unlock(&p->lock);
}

/* show the picture that is due; returns seconds until the next one is due (or 0.05) */
static double tick(struct app *a, struct player *p, struct pview *v)
{
	double wait = 0.05;
	int show = -1;
	pthread_mutex_lock(&p->lock);
	while (p->qlen > 0) {
		struct vframe *f = &p->q[p->qhead];
		double c;
		if (f->serial != p->serial) {
			p->qhead = (p->qhead + 1) % VQ;
			p->qlen--;
			continue;
		}
		if (v->need_frame) {
			show = p->qhead;
			v->need_frame = 0;
			break;
		}
		if (p->paused)
			break;
		c = clock_now(p);
		if (f->pts > c + 0.004) {
			wait = f->pts - c;
			break;
		}
		/* due; skip it when the next one is due too (late: keep in time) */
		if (p->qlen > 1 && p->q[(p->qhead + 1) % VQ].serial == f->serial && p->q[(p->qhead + 1) % VQ].pts <= c) {
			p->qhead = (p->qhead + 1) % VQ;
			p->qlen--;
			p->dropped++;
			continue;
		}
		show = p->qhead;
		break;
	}
	if (show >= 0) {
		struct vframe *f = &p->q[show];
		int y;
		for (y = 0; y < p->dh; y++)
			memcpy(a->vid.px + (size_t)(p->dy + y) * (size_t)a->vid.w + (size_t)p->dx, f->px + (size_t)y * (size_t)p->dw,
			       (size_t)p->dw * 4);
		v->shown_pts = f->pts;
		if (p->clock_from_frame && !p->aclk_valid) {
			/* the first picture after the start or a seek sets the time: the decoder's start-up
			 * delay must not make the following pictures late */
			clock_set(p, f->pts);
			p->clock_from_frame = 0;
		}
		p->shown++;
		p->qhead = (p->qhead + 1) % VQ;
		p->qlen--;
		pthread_cond_broadcast(&p->cond);
		/* wake up for the next picture: when it is due, or soon when none is decoded yet */
		wait = 0.01;
		if (p->qlen > 0 && !p->paused)
			wait = p->q[p->qhead].pts - clock_now(p);
	} else if (p->qlen == 0 && !p->paused && !p->eof && p->m.vidx >= 0) {
		wait = 0.01;
	}
	if (p->m.vidx < 0 && !p->paused)
		v->shown_pts = clock_now(p);
	/* the end: everything decoded, shown and played */
	if (p->eof && p->qlen == 0 && p->rlen == 0 && !p->paused && v->overlay == OV_NONE
	    && (p->m.vidx >= 0 || p->audio_failed || clock_now(p) >= p->ring_end_pts)) {
		p->clk_pts = clock_now(p);
		p->paused = 1;
		v->overlay = OV_PAUSED;
		v->at_end = 1;
		show = 1;
	}
	pthread_mutex_unlock(&p->lock);
	if (show >= 0)
		compose(a, p, v, 0);
	if (wait < 0)
		wait = 0;
	return wait > 0.05 ? 0.05 : wait;
}

static int in_rect(int x, int y, int rx, int ry, int rw, int rh)
{
	return x >= rx && y >= ry && x < rx + rw && y < ry + rh;
}

/* plays file i; 0 = back to the list, 1 = Power (close the app) */
static int play(struct app *a, int i)
{
	struct player p;
	struct pview v;
	struct fbkit_event ev;
	char err[160];
	int quit = 0, back = 0, down = 0, dx0 = 0, dy0 = 0, moved = 0;
	double last_overlay_draw = 0;

	memset(&v, 0, sizeof(v));
	v.name = a->f[i].name;
	if (player_start(a, &p, a->f[i].fd, err, sizeof(err)) != 0) {
		char msg[200];
		player_stop(&p);
		snprintf(msg, sizeof(msg), "Cannot play: %s", err);
		set_toast(a, msg);
		fprintf(stderr, "rvplay: %s: %s\n", a->f[i].name, err);
		return 0;
	}
	v.audio_only = p.m.vidx < 0;
	rv_fill(&a->vid, 0, 0, a->vid.w, a->vid.h, C_BLACK);
	if (v.audio_only)
		draw_audio_only(a, &v);
	v.hint_until = now_s() + 3;
	if (!v.audio_only)
		draw_hint(a, &p, 1);
	compose(a, &p, &v, 1);
	while (!quit && !back) {
		double wait = tick(a, &p, &v);
		int r, hint_was = now_s() < v.hint_until;
		r = fbkit_next_event(&a->k, &ev, (int)(wait * 1000));
		if (hint_was && now_s() >= v.hint_until) {
			draw_hint(a, &p, 0); /* take the hint away */
			if (v.overlay == OV_NONE)
				compose(a, &p, &v, 1);
		}
		if (v.overlay != OV_NONE && v.need_frame == 0 && now_s() - last_overlay_draw > 0.5 && p.m.vidx < 0) {
			compose(a, &p, &v, 1);
			last_overlay_draw = now_s();
		}
		if (r <= 0)
			continue;
		switch (ev.type) {
		case FBKIT_EV_QUIT:
			quit = 1;
			break;
		case FBKIT_EV_KEY:
			if (ev.value != 1)
				break;
			if (ev.code == KEY_BACK) {
				back = 1;
			} else if ((ev.code == KEY_VOLUMEUP || ev.code == KEY_VOLUMEDOWN) && a->audio_on && !p.audio_failed) {
				a->volume += ev.code == KEY_VOLUMEUP ? 5 : -5;
				if (a->volume > a->acfg.cap)
					a->volume = a->acfg.cap;
				if (a->volume < 0)
					a->volume = 0;
				pthread_mutex_lock(&p.lock);
				p.volume = a->volume;
				pthread_mutex_unlock(&p.lock);
				snprintf(a->toast, sizeof(a->toast), "Volume %d%%", a->volume);
				a->toast_until = now_s() + 1.5;
				compose(a, &p, &v, 1);
			}
			break;
		case FBKIT_EV_TOUCH_DOWN:
			down = 1;
			moved = 0;
			dx0 = ev.x;
			dy0 = ev.y;
			if (v.overlay != OV_NONE && ev.y > bar_y(a) - U(a, 110) && ev.y < bar_y(a) + U(a, 80)
			    && p.m.duration > 0) {
				v.seeking = 1;
				v.seek_preview = p.m.duration * (ev.x - bar_x0(a)) / (double)(bar_x1(a) - bar_x0(a));
				if (v.seek_preview < 0)
					v.seek_preview = 0;
				if (v.seek_preview > p.m.duration)
					v.seek_preview = p.m.duration;
				compose(a, &p, &v, 1);
			}
			break;
		case FBKIT_EV_TOUCH_MOVE:
			if (abs(ev.x - dx0) > U(a, 24) || abs(ev.y - dy0) > U(a, 24))
				moved = 1;
			if (v.seeking) {
				v.seek_preview = p.m.duration * (ev.x - bar_x0(a)) / (double)(bar_x1(a) - bar_x0(a));
				if (v.seek_preview < 0)
					v.seek_preview = 0;
				if (v.seek_preview > p.m.duration)
					v.seek_preview = p.m.duration;
				compose(a, &p, &v, 1);
			}
			break;
		case FBKIT_EV_TOUCH_UP:
			if (!down)
				break;
			down = 0;
			if (v.seeking) {
				v.seeking = 0;
				request_seek(&p, &v, v.seek_preview);
				compose(a, &p, &v, 1);
				break;
			}
			if (moved)
				break;
			if (v.overlay == OV_NONE) {
				set_paused(&p, 1);
				v.overlay = OV_PAUSED;
				if (now_s() < v.hint_until)
					draw_hint(a, &p, 0);
				v.hint_until = 0;
				compose(a, &p, &v, 1);
			} else if (in_rect(ev.x, ev.y, 0, 0, U(a, 420), U(a, 200))) {
				back = 1;
			} else if (a->audio_on && !p.audio_failed && ev.y > bar_y(a) + U(a, 80) && ev.y < bar_y(a) + U(a, 220)
				   && ev.x > bar_x1(a) - U(a, 300)) {
				a->volume += ev.x > bar_x1(a) - U(a, 140) ? 5 : -5;
				if (a->volume > a->acfg.cap)
					a->volume = a->acfg.cap;
				if (a->volume < 0)
					a->volume = 0;
				pthread_mutex_lock(&p.lock);
				p.volume = a->volume;
				pthread_mutex_unlock(&p.lock);
				compose(a, &p, &v, 1);
			} else if (ev.y > bar_y(a) - U(a, 110)) {
				/* the controls panel: nothing */
			} else {
				if (v.at_end)
					request_seek(&p, &v, 0);
				v.overlay = OV_NONE;
				v.at_end = 0;
				set_paused(&p, 0);
				compose(a, &p, &v, 1);
			}
			break;
		default:
			break;
		}
	}
	fprintf(stderr, "rvplay: %s: shown %ld, dropped %ld, decoded %ld\n", a->f[i].name, p.shown, p.dropped, p.decoded);
	player_stop(&p);
	return quit;
}

/* ------------------------------------------------------------------ files */

static int name_ok(const char *n)
{
	size_t l = strlen(n), i;
	if (l == 0 || l > 120 || n[0] == '.' || n[0] == '-')
		return 0;
	for (i = 0; i < l; i++)
		if (!(isalnum((unsigned char)n[i]) || strchr(" ._()+,-", n[i])))
			return 0;
	return has_ext(n, EXTS, sizeof(EXTS) / sizeof(EXTS[0]));
}

static void add_file(struct app *a, int fd, const char *name, char where)
{
	struct stat st;
	struct mfile *f;
	if (a->nf >= MAX_FILES || fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) {
		close(fd);
		return;
	}
	f = &a->f[a->nf++];
	f->fd = fd;
	snprintf(f->name, sizeof(f->name), "%s", name);
	f->where = where;
	f->size = st.st_size;
	f->audio_only = has_ext(name, AUDIO_EXTS, sizeof(AUDIO_EXTS) / sizeof(AUDIO_EXTS[0]));
}

/* the descriptors rapp-run opened: RAPP_MEDIA_FDS=7,8 RAPP_MEDIA_NAMES=m:a.mp4/s:b.webm */
static void files_from_env(struct app *a)
{
	const char *fds = getenv("RAPP_MEDIA_FDS"), *names = getenv("RAPP_MEDIA_NAMES"), *sk = getenv("RAPP_MEDIA_SKIPPED");
	int fd[MAX_FILES], n, i;
	char buf[MAX_FILES * 130], *p, *save = NULL;
	if (sk)
		a->skipped = atoi(sk);
	if (fds == NULL || names == NULL)
		return;
	n = fbkit_parse_fds(fds, fd, MAX_FILES);
	if (n <= 0)
		return;
	snprintf(buf, sizeof(buf), "%s", names);
	for (i = 0, p = strtok_r(buf, "/", &save); i < n && p; i++, p = strtok_r(NULL, "/", &save)) {
		if ((p[0] != 'm' && p[0] != 's') || p[1] != ':' || !name_ok(p + 2) || fd[i] < 3) {
			a->skipped++;
			continue;
		}
		add_file(a, fd[i], p + 2, p[0]);
	}
}

static int cmp_name(const void *x, const void *y)
{
	return strcmp(*(const char *const *)x, *(const char *const *)y);
}

/* PC tests: a directory by path */
static void files_from_dir(struct app *a, const char *dir, char where)
{
	DIR *d = opendir(dir);
	struct dirent *de;
	char *names[256];
	int n = 0, i, dfd;
	if (d == NULL)
		return;
	while ((de = readdir(d)) != NULL && n < 256) {
		if (de->d_name[0] == '.')
			continue;
		if (!name_ok(de->d_name)) {
			a->skipped++;
			continue;
		}
		names[n++] = strdup(de->d_name);
	}
	closedir(d);
	qsort(names, (size_t)n, sizeof(names[0]), cmp_name);
	dfd = open(dir, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
	for (i = 0; i < n; i++) {
		int f = dfd >= 0 ? openat(dfd, names[i], O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC) : -1;
		if (f >= 0)
			add_file(a, f, names[i], where);
		free(names[i]);
	}
	if (dfd >= 0)
		close(dfd);
}

/* ------------------------------------------------------------------ the app */

static int app_open_screen(struct app *a)
{
	if (fbkit_open(&a->k) != 0) {
		fprintf(stderr, "rvplay: %s\n", a->k.error);
		return -1;
	}
	a->scr.w = a->vid.w = a->k.xres;
	a->scr.h = a->vid.h = a->k.yres;
	a->scr.px = calloc((size_t)a->k.xres * (size_t)a->k.yres, 4);
	a->vid.px = calloc((size_t)a->k.xres * (size_t)a->k.yres, 4);
	a->out_stride = a->k.xres * a->k.bpp / 8;
	a->out = calloc((size_t)a->k.yres, (size_t)a->out_stride);
	if (!a->scr.px || !a->vid.px || !a->out) {
		fprintf(stderr, "rvplay: out of memory\n");
		return -1;
	}
	return 0;
}

static int run_player(struct app *a)
{
	struct fbkit_event ev;
	int down = 0, moved = 0, y0 = 0, s0 = 0, x0 = 0;
	if (app_open_screen(a) != 0)
		return 1;
	printf("rvplay: %dx%d, %d file(s), %d skipped, sound %s\n", a->k.xres, a->k.yres, a->nf, a->skipped,
	       a->audio_on ? "on" : "off");
	fflush(stdout);
	draw_list(a);
	for (;;) {
		int r = fbkit_next_event(&a->k, &ev, 500);
		if (r <= 0) {
			if (a->toast[0] && now_s() > a->toast_until) {
				a->toast[0] = 0;
				draw_list(a);
			}
			continue;
		}
		if (ev.type == FBKIT_EV_QUIT)
			break;
		if (ev.type == FBKIT_EV_KEY && ev.value == 1 && (ev.code == KEY_VOLUMEDOWN || ev.code == KEY_VOLUMEUP)) {
			a->scroll += ev.code == KEY_VOLUMEDOWN ? U(a, ROW_H) * 3 : -U(a, ROW_H) * 3;
			if (a->scroll > max_scroll(a))
				a->scroll = max_scroll(a);
			if (a->scroll < 0)
				a->scroll = 0;
			draw_list(a);
		} else if (ev.type == FBKIT_EV_TOUCH_DOWN) {
			down = 1;
			moved = 0;
			x0 = ev.x;
			y0 = ev.y;
			s0 = a->scroll;
		} else if (ev.type == FBKIT_EV_TOUCH_MOVE && down) {
			if (abs(ev.y - y0) > U(a, 24) || abs(ev.x - x0) > U(a, 24))
				moved = 1;
			if (moved) {
				a->scroll = s0 - (ev.y - y0);
				if (a->scroll > max_scroll(a))
					a->scroll = max_scroll(a);
				if (a->scroll < 0)
					a->scroll = 0;
				draw_list(a);
			}
		} else if (ev.type == FBKIT_EV_TOUCH_UP && down) {
			int cw = U(a, 230), ch = U(a, 100), cx = a->k.xres - U(a, 56) - cw, cy = U(a, 92);
			down = 0;
			if (moved)
				continue;
			if (in_rect(ev.x, ev.y, cx - U(a, 20), cy - U(a, 40), cw + U(a, 40), ch + U(a, 80)))
				break;
			if (ev.y >= list_top(a) && ev.y < list_bottom(a)) {
				int row = (ev.y - list_top(a) + a->scroll) / U(a, ROW_H);
				if (row >= 0 && row < a->nf) {
					if (play(a, row))
						break;
					draw_list(a);
				}
			}
		}
	}
	fbkit_close(&a->k);
	return 0;
}

/* --------------------------------------------------------------- self test (CI, PC) */

static int selftest(const char *path, double at)
{
	struct app a;
	struct player *p;
	struct pview v;
	char err[160];
	int fd = open(path, O_RDONLY | O_CLOEXEC), y;
	double best = 1e9;
	AVPacket *pkt;
	AVFrame *fr;
	int shown = 0;

	memset(&a, 0, sizeof(a));
	memset(&v, 0, sizeof(v));
	if (fd < 0) {
		perror(path);
		return 3;
	}
	if (app_open_screen(&a) != 0)
		return 1;
	p = calloc(1, sizeof(*p));
	if (p == NULL)
		return 1;
	/* the player's geometry and scaler, but decoding in this thread, as fast as it goes */
	if (media_open(&p->m, fd, DEC_THREADS, 1, err, sizeof(err)) != 0) {
		printf("selftest: cannot open: %s\n", err);
		return 2;
	}
	if (p->m.vidx >= 0) {
		AVStream *st = p->m.fmt->streams[p->m.vidx];
		double ar = (double)st->codecpar->width / st->codecpar->height;
		p->dw = a.k.xres;
		p->dh = (int)(p->dw / ar + 0.5);
		if (p->dh > a.k.yres) {
			p->dh = a.k.yres;
			p->dw = (int)(p->dh * ar + 0.5);
		}
		p->dw &= ~1;
		p->dh &= ~1;
		p->dx = (a.k.xres - p->dw) / 2;
		p->dy = (a.k.yres - p->dh) / 2;
		p->q[0].px = picture_alloc(p->dw, p->dh);
	}
	rv_fill(&a.vid, 0, 0, a.vid.w, a.vid.h, C_BLACK);
	pkt = av_packet_alloc();
	fr = av_frame_alloc();
	for (;;) {
		int r = av_read_frame(p->m.fmt, pkt), idx = r >= 0 ? pkt->stream_index : -1, drain = r < 0, k;
		for (k = 0; k < 2; k++) {
			AVCodecContext *d = k == 0 ? p->m.vdec : p->m.adec;
			int sidx = k == 0 ? p->m.vidx : p->m.aidx;
			if (d == NULL || (!drain && idx != sidx))
				continue;
			if (avcodec_send_packet(d, drain ? NULL : pkt) < 0)
				continue;
			while (avcodec_receive_frame(d, fr) >= 0) {
				if (k == 0) {
					double t = frame_time(&p->m, sidx, fr->best_effort_timestamp);
					p->decoded++;
					if (fabs(t - at) < best && scale_into(p, fr, p->q[0].px) == 0) {
						best = fabs(t - at);
						p->q[0].pts = t;
						shown = 1;
					}
				} else {
					audio_frame(p, fr, 0);
				}
				av_frame_unref(fr);
			}
		}
		av_packet_unref(pkt);
		if (drain)
			break;
	}
	av_frame_free(&fr);
	av_packet_free(&pkt);
	if (shown)
		for (y = 0; y < p->dh; y++)
			memcpy(a.vid.px + (size_t)(p->dy + y) * (size_t)a.vid.w + (size_t)p->dx, p->q[0].px + (size_t)y * (size_t)p->dw,
			       (size_t)p->dw * 4);
	present(&a, &a.vid, 0, a.vid.h);
	/* every stream in the file must have decoded: a picture near --at, and sound */
	y = (p->m.vidx < 0 || shown) && (p->m.aidx < 0 || p->audio_frames > 0) && !p->m.audio_skipped[0] && !p->audio_failed;
	printf("selftest %s: format=%s video_frames=%ld audio_frames=%ld picture=%dx%d+%d+%d pts=%.3f%s%s\n",
	       y ? "ok" : "FAILED", p->m.fmt->iformat->name, p->decoded, p->audio_frames, p->dw, p->dh, p->dx, p->dy,
	       shown ? p->q[0].pts : -1.0, p->m.audio_skipped[0] ? " no_sound_decoder=" : "", p->m.audio_skipped);
	y = y ? 0 : 2;
	av_free(p->q[0].px);
	sws_freeContext(p->sws);
	swr_free(&p->swr);
	av_channel_layout_uninit(&p->swr_layout);
	free(p->abuf);
	media_close(&p->m);
	free(p);
	fbkit_close(&a.k);
	return y;
}

int main(int argc, char **argv)
{
	static struct app a;
	int i, player = 0;
	const char *audio = NULL;

	av_log_set_level(AV_LOG_ERROR);
	if (argc >= 2 && strcmp(argv[1], "--version") == 0) {
		printf("rvplay %s: libavformat %s, libavcodec %s, licence %s; tinyalsa 2.0.0\n", RVPLAY_VERSION,
		       AV_STRINGIFY(LIBAVFORMAT_VERSION), AV_STRINGIFY(LIBAVCODEC_VERSION), avcodec_license());
		printf("ffmpeg configuration: %s\n", avcodec_configuration());
		return 0;
	}
	if (argc == 3 && strcmp(argv[1], "--probe-fd") == 0) {
		int fd = atoi(argv[2]);
		if (fd < 0 || fd > 1024)
			return 64;
		return probe(fd);
	}
	if (argc == 3 && strcmp(argv[1], "--probe") == 0) {
		int fd = open(argv[2], O_RDONLY | O_CLOEXEC);
		if (fd < 0) {
			printf("unsupported: cannot open the file\n");
			return 3;
		}
		return probe(fd);
	}
	if ((argc == 3 || argc == 5) && strcmp(argv[1], "--selftest") == 0) {
		double at = argc == 5 && strcmp(argv[3], "--at") == 0 ? atof(argv[4]) : 0;
		return selftest(argv[2], at);
	}
	if (argc == 2 && strcmp(argv[1], "--mixer-list") == 0)
		return rva_list() == 0 ? 0 : 3;
	if (argc == 3 && strcmp(argv[1], "--mixer-check") == 0) {
		struct rva_cfg c;
		char err[160];
		if (rva_parse(argv[2], &c, err, sizeof(err)) != 0 || rva_check(&c, NULL, err, sizeof(err)) != 0) {
			printf("mixer: %s\n", err);
			return 3;
		}
		printf("mixer: ok (card %d, device %d, %d controls, volume cap %d%%)\n", c.card, c.device, c.n, c.cap);
		return 0;
	}
	/* rapp-run mixer --apply / --restore (uid 10000 with the audio group; never with media):
	 * the old values go to stdout, which the engine keeps, and come back on stdin */
	if (argc == 3 && strcmp(argv[1], "--mixer-apply") == 0) {
		struct rva_cfg c;
		char err[160];
		if (rva_parse(argv[2], &c, err, sizeof(err)) != 0 || rva_check(&c, stdout, err, sizeof(err)) != 0) {
			fprintf(stderr, "mixer: %s\n", err);
			return 3;
		}
		return 0;
	}
	if (argc == 3 && strcmp(argv[1], "--mixer-restore") == 0) {
		struct rva_cfg c;
		char err[160];
		if (rva_parse(argv[2], &c, err, sizeof(err)) != 0 || rva_restore_from(&c, stdin, err, sizeof(err)) != 0) {
			fprintf(stderr, "mixer: %s\n", err);
			return 3;
		}
		return 0;
	}
	for (i = 1; i < argc; i++) {
		if (strcmp(argv[i], "--player") == 0) {
			player = 1;
		} else if (strcmp(argv[i], "--audio") == 0 && i + 1 < argc) {
			audio = argv[++i];
		} else if (strcmp(argv[i], "--dir") == 0 && i + 1 < argc) {
			files_from_dir(&a, argv[++i], 'm');
		} else if (strcmp(argv[i], "--sd-dir") == 0 && i + 1 < argc) {
			files_from_dir(&a, argv[++i], 's');
		} else if (argv[i][0] != '-') {
			const char *base = strrchr(argv[i], '/');
			int fd = open(argv[i], O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
			base = base ? base + 1 : argv[i];
			if (fd >= 0 && name_ok(base))
				add_file(&a, fd, base, 'm');
			else if (fd >= 0)
				close(fd);
		} else {
			fprintf(stderr, "usage: rvplay --player [--audio MIXERFILE] | --probe FILE | --probe-fd N | "
					"--selftest FILE [--at S] | --mixer-list | --mixer-check FILE | --mixer-apply FILE | "
					"--mixer-restore FILE < SAVED | --version\n");
			return 64;
		}
	}
	if (!player) {
		fprintf(stderr, "rvplay: say --player (see --version for the build)\n");
		return 64;
	}
	files_from_env(&a);
	if (audio != NULL) {
		/* sound only through the playback device rapp-run opened and handed over; the mixer was
		 * set (and is set back) by the engine through "rapp-run mixer", never by the player */
		char err[160];
		const char *pfd = getenv("RAPP_PCM_FD");
		int fd = pfd && isdigit((unsigned char)pfd[0]) ? atoi(pfd) : -1;
		struct stat st;
		if (rva_parse(audio, &a.acfg, err, sizeof(err)) != 0) {
			printf("rvplay: no sound: %s\n", err);
		} else if (fd < 3 || fd > 255 || fstat(fd, &st) != 0 || !S_ISCHR(st.st_mode)) {
			printf("rvplay: no sound: no playback device was handed over\n");
		} else {
			rva_use_pcm_fd(fd, a.acfg.card, a.acfg.device);
			a.audio_on = 1;
			a.volume = a.acfg.cap < 40 ? a.acfg.cap : 40;
			printf("rvplay: sound on (card %d device %d, cap %d%%)\n", a.acfg.card, a.acfg.device, a.acfg.cap);
		}
	}
	return run_player(&a);
}
