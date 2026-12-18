/* SPDX-License-Identifier: MIT
 *
 * rvaudio: sound output of rvplay through tinyalsa (BSD-3-Clause), used ONLY when the engine
 * found a committed mixer file whose control names all exist on the phone (see rvaudio.c).
 * Otherwise rvplay plays without sound and says so.
 */
#ifndef RVAUDIO_H
#define RVAUDIO_H 1

#include <stdint.h>
#include <stdio.h>

#define RVA_MAX_SETS 32
#define RVA_HARD_CAP 70          /* percent: no file may ask for more than this */
#define RVA_MAX_VALUES 16        /* channels of one control that are saved and set */

struct rva_cfg {
	int card, device;
	int cap;                     /* volume cap in percent (software gain and integer controls) */
	int n;
	char name[RVA_MAX_SETS][64];
	char value[RVA_MAX_SETS][48];
};

/* Reads a mixer file (format in rvaudio.c). 0 = well formed, else -1 and a message in err. */
int rva_parse(const char *path, struct rva_cfg *cfg, char *err, int errlen);
/* Prints every control name of cards 0..7 (one per line, "card<TAB>name"). 0 when a card opened. */
int rva_list(void);
/* Checks that every control of cfg exists exactly once on cfg->card with an allowed value.
 * save != NULL also sets them, after writing their old values to save ("int<TAB>name<TAB>v,v"
 * or "enum<TAB>name<TAB>text" lines). 0 = ok. */
int rva_check(const struct rva_cfg *cfg, FILE *save, char *err, int errlen);
/* Sets back the values rva_check saved (read from in): only controls cfg names, only values
 * the control allows. 0 = all restored. */
int rva_restore_from(const struct rva_cfg *cfg, FILE *in, char *err, int errlen);

struct rva_pcm;
/* the playback device rapp-run opened (RAPP_PCM_FD) for card/device: the only one rva_open uses */
void rva_use_pcm_fd(int fd, int card, int device);
/* 16-bit stereo output; NULL on failure (err says why) */
struct rva_pcm *rva_open(int card, int device, unsigned rate, char *err, int errlen);
/* writes frames (blocking); < 0 on a hard error */
int rva_write(struct rva_pcm *p, const int16_t *frames, unsigned count);
/* frames written but not yet played */
long rva_delay(struct rva_pcm *p);
void rva_stop(struct rva_pcm *p);
void rva_close(struct rva_pcm *p);

#endif
