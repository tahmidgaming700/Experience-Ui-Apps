/* SPDX-License-Identifier: MIT
 *
 * rvaudio: sound output of rvplay through tinyalsa. Unofficial; not tested on a phone.
 *
 * Kirin phones route sound through the HiFi DSP and the Android audio HAL; a guessed mixer
 * route can drive the speaker amplifier at full volume. So rvplay never guesses: sound is
 * used only with a mixer file that the project committed for this phone (the image's
 * /inetrec/etc/mixer-jkm.txt; none is shipped yet) AND whose control names were all found on
 * the phone. The file:
 *
 *   # comment
 *   card=0
 *   device=0
 *   volume_cap=50                 percent, 1..70: the highest software volume, and the highest
 *                                 share of an integer control's range that a "set" may ask for
 *   set Exact Control Name=VALUE  integer (every channel), on/off for a switch, or an enum text
 *
 * rva_check refuses the whole file when a control is missing, ambiguous, or asks for more than
 * the cap; nothing is set then.
 *
 * Who does what (the player parses untrusted media, so it gets no sound rights at all):
 *   - "rapp-run mixer --apply" runs "rvplay --mixer-apply FILE" (uid 10000, audio group, no
 *     media): it checks and sets the file's controls and prints their old values, which the
 *     engine keeps in its root-only directory;
 *   - "rapp-run videos --audio" opens the playback device itself (root, before it drops) and
 *     hands only that descriptor to the player (RAPP_PCM_FD), which runs with no group: it can
 *     play sound, never touch a mixer control or open another sound device;
 *   - after the player ends, however it ends (crash, Power, the reaper), the engine runs
 *     "rapp-run mixer --restore" ("rvplay --mixer-restore FILE" with the saved values on stdin):
 *     only controls named in FILE are set back, each to a value the control allows.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <unistd.h>

#include <tinyalsa/asoundlib.h>

#include "rvaudio.h"

static void trim(char *s)
{
	size_t n = strlen(s);
	char *p = s;
	while (n > 0 && (s[n - 1] == ' ' || s[n - 1] == '\t' || s[n - 1] == '\r' || s[n - 1] == '\n'))
		s[--n] = 0;
	while (*p == ' ' || *p == '\t')
		p++;
	if (p != s)
		memmove(s, p, strlen(p) + 1);
}

static int printable(const char *s)
{
	for (; *s; s++)
		if ((unsigned char)*s < 0x20 || (unsigned char)*s > 0x7e)
			return 0;
	return 1;
}

static int small_int(const char *s, int lo, int hi, int *out)
{
	char *end;
	long v;
	if (*s == 0)
		return -1;
	errno = 0;
	v = strtol(s, &end, 10);
	if (errno || *end || v < lo || v > hi)
		return -1;
	*out = (int)v;
	return 0;
}

int rva_parse(const char *path, struct rva_cfg *cfg, char *err, int errlen)
{
	char line[256];
	int n = 0, have_card = 0, have_dev = 0, have_cap = 0;
	FILE *f = fopen(path, "re");
	memset(cfg, 0, sizeof(*cfg));
	if (f == NULL) {
		snprintf(err, (size_t)errlen, "no mixer file");
		return -1;
	}
	while (fgets(line, sizeof(line), f)) {
		char *eq, *name, *val;
		n++;
		if (strchr(line, '\n') == NULL && !feof(f)) {
			snprintf(err, (size_t)errlen, "line %d too long", n);
			goto bad;
		}
		trim(line);
		if (line[0] == 0 || line[0] == '#')
			continue;
		if (!printable(line)) {
			snprintf(err, (size_t)errlen, "line %d: unexpected characters", n);
			goto bad;
		}
		if (strncmp(line, "card=", 5) == 0 && !have_card) {
			if (small_int(line + 5, 0, 7, &cfg->card) != 0)
				goto badline;
			have_card = 1;
		} else if (strncmp(line, "device=", 7) == 0 && !have_dev) {
			if (small_int(line + 7, 0, 63, &cfg->device) != 0)
				goto badline;
			have_dev = 1;
		} else if (strncmp(line, "volume_cap=", 11) == 0 && !have_cap) {
			if (small_int(line + 11, 1, RVA_HARD_CAP, &cfg->cap) != 0)
				goto badline;
			have_cap = 1;
		} else if (strncmp(line, "set ", 4) == 0 && (eq = strrchr(line, '=')) != NULL) {
			if (cfg->n >= RVA_MAX_SETS)
				goto badline;
			*eq = 0;
			name = line + 4;
			val = eq + 1;
			trim(name);
			trim(val);
			if (name[0] == 0 || val[0] == 0 || strlen(name) >= sizeof(cfg->name[0]) || strlen(val) >= sizeof(cfg->value[0]))
				goto badline;
			memcpy(cfg->name[cfg->n], name, strlen(name) + 1);
			memcpy(cfg->value[cfg->n], val, strlen(val) + 1);
			cfg->n++;
		} else {
			goto badline;
		}
	}
	fclose(f);
	if (!have_card || !have_dev || !have_cap || cfg->n == 0) {
		snprintf(err, (size_t)errlen, "needs card=, device=, volume_cap= and at least one set line");
		return -1;
	}
	return 0;
badline:
	snprintf(err, (size_t)errlen, "line %d not understood", n);
bad:
	fclose(f);
	return -1;
}

int rva_list(void)
{
	unsigned card, i;
	int any = 0;
	for (card = 0; card < 8; card++) {
		struct mixer *m = mixer_open(card);
		if (m == NULL)
			continue;
		any = 1;
		printf("card %u: %s\n", card, mixer_get_name(m) ? mixer_get_name(m) : "?");
		for (i = 0; i < mixer_get_num_ctls(m); i++) {
			const struct mixer_ctl *c = mixer_get_ctl_const(m, i);
			const char *name = c ? mixer_ctl_get_name(c) : NULL;
			if (name != NULL)
				printf("%u\t%s\n", card, name);
		}
		mixer_close(m);
	}
	return any ? 0 : 1;
}

/* the value a "set" line means for ctl, or -1 when not allowed */
static int check_value(struct mixer_ctl *ctl, const char *val, int cap, int *iv, char *err, int errlen, const char *name)
{
	enum mixer_ctl_type t = mixer_ctl_get_type(ctl);
	if (t == MIXER_CTL_TYPE_BOOL) {
		if (strcmp(val, "on") == 0 || strcmp(val, "1") == 0)
			*iv = 1;
		else if (strcmp(val, "off") == 0 || strcmp(val, "0") == 0)
			*iv = 0;
		else
			goto bad;
		return 0;
	}
	if (t == MIXER_CTL_TYPE_INT) {
		int lo = mixer_ctl_get_range_min(ctl), hi = mixer_ctl_get_range_max(ctl), v;
		long top = lo + (long)(hi - lo) * cap / 100;
		if (small_int(val, lo, hi, &v) != 0)
			goto bad;
		if (v > top) {
			snprintf(err, (size_t)errlen, "%s=%d is above the %d%% cap (%ld)", name, v, cap, top);
			return -1;
		}
		*iv = v;
		return 0;
	}
	if (t == MIXER_CTL_TYPE_ENUM) {
		unsigned i;
		for (i = 0; i < mixer_ctl_get_num_enums(ctl); i++)
			if (strcmp(mixer_ctl_get_enum_string(ctl, i), val) == 0)
				return 0;
		goto bad;
	}
	snprintf(err, (size_t)errlen, "%s has a control type rvplay does not set", name);
	return -1;
bad:
	snprintf(err, (size_t)errlen, "%s: value '%s' not allowed", name, val);
	return -1;
}

/* the control named exactly once on m, or NULL (err says why) */
static struct mixer_ctl *one_ctl(struct mixer *m, const char *name, char *err, int errlen)
{
	unsigned count = mixer_get_num_ctls_by_name(m, name);
	if (count != 1) {
		snprintf(err, (size_t)errlen, "control '%s' %s", name, count ? "is not unique" : "is missing");
		return NULL;
	}
	return mixer_get_ctl_by_name(m, name);
}

int rva_check(const struct rva_cfg *cfg, FILE *save, char *err, int errlen)
{
	struct mixer *m = mixer_open((unsigned)cfg->card);
	int i, iv[RVA_MAX_SETS];
	struct mixer_ctl *ctl[RVA_MAX_SETS];
	if (m == NULL) {
		snprintf(err, (size_t)errlen, "cannot open the mixer of card %d", cfg->card);
		return -1;
	}
	for (i = 0; i < cfg->n; i++) {
		ctl[i] = one_ctl(m, cfg->name[i], err, errlen);
		if (ctl[i] == NULL || check_value(ctl[i], cfg->value[i], cfg->cap, &iv[i], err, errlen, cfg->name[i]) != 0) {
			mixer_close(m);
			return -1;
		}
	}
	if (save == NULL) {
		mixer_close(m);
		return 0;
	}
	/* first every old value (so that a failure halfway still leaves a full list to restore) */
	for (i = 0; i < cfg->n; i++) {
		unsigned j, nv = mixer_ctl_get_num_values(ctl[i]);
		if (nv > RVA_MAX_VALUES)
			nv = RVA_MAX_VALUES;
		if (mixer_ctl_get_type(ctl[i]) == MIXER_CTL_TYPE_ENUM) {
			int cur = mixer_ctl_get_value(ctl[i], 0);
			const char *e = cur >= 0 ? mixer_ctl_get_enum_string(ctl[i], (unsigned)cur) : NULL;
			if (e != NULL && printable(e) && strchr(e, '\t') == NULL)
				fprintf(save, "enum\t%s\t%s\n", cfg->name[i], e);
		} else {
			fprintf(save, "int\t%s\t", cfg->name[i]);
			for (j = 0; j < nv; j++)
				fprintf(save, "%s%d", j ? "," : "", mixer_ctl_get_value(ctl[i], j));
			fprintf(save, "\n");
		}
	}
	fflush(save);
	for (i = 0; i < cfg->n; i++) {
		unsigned j, nv = mixer_ctl_get_num_values(ctl[i]);
		if (mixer_ctl_get_type(ctl[i]) == MIXER_CTL_TYPE_ENUM) {
			if (mixer_ctl_set_enum_by_string(ctl[i], cfg->value[i]) != 0)
				goto failed;
		} else {
			for (j = 0; j < nv && j < RVA_MAX_VALUES; j++)
				if (mixer_ctl_set_value(ctl[i], j, iv[i]) != 0)
					goto failed;
		}
	}
	mixer_close(m);
	return 0;
failed:
	snprintf(err, (size_t)errlen, "control '%s' could not be set", cfg->name[i]);
	mixer_close(m);
	return -1;
}

int rva_restore_from(const struct rva_cfg *cfg, FILE *in, char *err, int errlen)
{
	struct mixer *m = mixer_open((unsigned)cfg->card);
	char line[512];
	int bad = 0, n = 0;
	if (m == NULL) {
		snprintf(err, (size_t)errlen, "cannot open the mixer of card %d", cfg->card);
		return -1;
	}
	err[0] = 0;
	while (fgets(line, sizeof(line), in) && n++ < RVA_MAX_SETS) {
		char *kind = line, *name, *val, *nl = strchr(line, '\n');
		struct mixer_ctl *ctl;
		int i, known = 0;
		if (nl == NULL)
			break;
		*nl = 0;
		name = strchr(kind, '\t');
		val = name ? strchr(name + 1, '\t') : NULL;
		if (val == NULL) {
			bad++;
			continue;
		}
		*name++ = 0;
		*val++ = 0;
		/* only the controls the image's file names, nothing else */
		for (i = 0; i < cfg->n; i++)
			if (strcmp(cfg->name[i], name) == 0)
				known = 1;
		if (!known || (ctl = one_ctl(m, name, err, errlen)) == NULL) {
			bad++;
			continue;
		}
		if (strcmp(kind, "enum") == 0 && mixer_ctl_get_type(ctl) == MIXER_CTL_TYPE_ENUM) {
			unsigned k, ok = 0;
			for (k = 0; k < mixer_ctl_get_num_enums(ctl); k++)
				if (strcmp(mixer_ctl_get_enum_string(ctl, k), val) == 0)
					ok = 1;
			if (!ok || mixer_ctl_set_enum_by_string(ctl, val) != 0)
				bad++;
		} else if (strcmp(kind, "int") == 0 && mixer_ctl_get_type(ctl) != MIXER_CTL_TYPE_ENUM) {
			int lo = mixer_ctl_get_type(ctl) == MIXER_CTL_TYPE_BOOL ? 0 : mixer_ctl_get_range_min(ctl);
			int hi = mixer_ctl_get_type(ctl) == MIXER_CTL_TYPE_BOOL ? 1 : mixer_ctl_get_range_max(ctl);
			unsigned j = 0, nv = mixer_ctl_get_num_values(ctl);
			char *tok, *save = NULL;
			for (tok = strtok_r(val, ",", &save); tok != NULL; tok = strtok_r(NULL, ",", &save), j++) {
				int v;
				if (j >= nv || j >= RVA_MAX_VALUES || small_int(tok, lo, hi, &v) != 0
				    || mixer_ctl_set_value(ctl, j, v) != 0) {
					bad++;
					break;
				}
			}
		} else {
			bad++;
		}
	}
	mixer_close(m);
	if (bad && !err[0])
		snprintf(err, (size_t)errlen, "%d saved value(s) not restored", bad);
	return bad ? -1 : 0;
}

/* tinyalsa's pcm_close() calls this for a plugin node; rvplay builds tinyalsa without plugin
 * support (no TINYALSA_USES_PLUGINS, no dlopen), so there never is one. */
struct snd_node;
void snd_utils_close_dev_node(struct snd_node *node);
void snd_utils_close_dev_node(struct snd_node *node)
{
	(void)node;
}

struct rva_pcm {
	struct pcm *pcm;
};

/* The playback device, opened by rapp-run as root and handed over as a descriptor: the player
 * itself has no right to open any sound device. tinyalsa's pcm_hw.o is built with its open()
 * renamed to rva_dev_open (objcopy --redefine-sym in build-rvplay.sh), so pcm_open() gets a
 * copy of that descriptor, and only for the one device it was opened for. */
static int g_pcm_fd = -1, g_pcm_card = -1, g_pcm_device = -1;

void rva_use_pcm_fd(int fd, int card, int device)
{
	g_pcm_fd = fd;
	g_pcm_card = card;
	g_pcm_device = device;
}

int rva_dev_open(const char *path, int flags, ...);
int rva_dev_open(const char *path, int flags, ...)
{
	char want[64];
	int fd, fl;
	snprintf(want, sizeof(want), "/dev/snd/pcmC%dD%dp", g_pcm_card, g_pcm_device);
	if (g_pcm_fd < 0 || strcmp(path, want) != 0 || (flags & O_ACCMODE) != O_RDWR) {
		errno = EACCES;
		return -1;
	}
	fd = fcntl(g_pcm_fd, F_DUPFD_CLOEXEC, 3);
	if (fd < 0)
		return -1;
	fl = fcntl(fd, F_GETFL);
	if (fl < 0 || fcntl(fd, F_SETFL, (flags & O_NONBLOCK) ? fl | O_NONBLOCK : fl & ~O_NONBLOCK) < 0) {
		close(fd);
		return -1;
	}
	return fd;
}

struct rva_pcm *rva_open(int card, int device, unsigned rate, char *err, int errlen)
{
	struct pcm_config c;
	struct rva_pcm *p;
	memset(&c, 0, sizeof(c));
	c.channels = 2;
	c.rate = rate;
	c.period_size = 1024;
	c.period_count = 4;
	c.format = PCM_FORMAT_S16_LE;
	p = calloc(1, sizeof(*p));
	if (p == NULL)
		return NULL;
	/* non-blocking like rapp-run's open (a busy device never hangs the player); rva_write waits */
	p->pcm = pcm_open((unsigned)card, (unsigned)device, PCM_OUT | PCM_NONBLOCK, &c);
	if (p->pcm == NULL || !pcm_is_ready(p->pcm)) {
		snprintf(err, (size_t)errlen, "%s", p->pcm ? pcm_get_error(p->pcm) : "pcm_open failed");
		if (p->pcm)
			pcm_close(p->pcm);
		free(p);
		return NULL;
	}
	return p;
}

int rva_write(struct rva_pcm *p, const int16_t *frames, unsigned count)
{
	unsigned done = 0;
	int waits = 0, restarts = 0;
	while (done < count) {
		int r = pcm_writei(p->pcm, frames + 2 * done, count - done);
		if (r > 0) {
			done += (unsigned)r;
			waits = 0;
		} else if (r == 0 || errno == EAGAIN) {
			/* the device is full: wait for room (at most about 2 s in all) */
			if (++waits > 20 || pcm_wait(p->pcm, 100) < 0)
				return -1;
		} else if (++restarts > 2 || pcm_prepare(p->pcm) != 0) {
			return -1;
		}
	}
	return (int)done;
}

long rva_delay(struct rva_pcm *p)
{
	long d = pcm_get_delay(p->pcm);
	return d < 0 ? 0 : d;
}

void rva_stop(struct rva_pcm *p)
{
	pcm_stop(p->pcm);
	pcm_prepare(p->pcm);
}

void rva_close(struct rva_pcm *p)
{
	if (p == NULL)
		return;
	pcm_close(p->pcm);
	free(p);
}
