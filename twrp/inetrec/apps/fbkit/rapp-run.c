/* SPDX-License-Identifier: MIT
 *
 * rapp-run: starts one Internet Recovery "Recovery App" (JKM-LX2, unofficial) without root.
 *
 *   rapp-run browser|fbprobe [--refresh=auto|flip|pan|copy]
 *   rapp-run videos [--sd] [--audio] [--refresh=...]
 *   rapp-run probe < FILE
 *   rapp-run mixer [--check | --apply | --restore < SAVED]
 *   rapp-run --reap
 *
 * Run as root by the engine (inetrec app <id>, itself started by TWRP's runapp action). It:
 *   1. checks that the app file and its directories belong to root and are not writable by
 *      others, and that HOME belongs to the app user (10000) with mode 0700;
 *   2. opens the framebuffer and the touch screen / key input nodes (chosen by their
 *      capability bits; no grab) as root and hands them to the app as fds 3, 4, ...;
 *      for "videos" also the media files (below), read-only, after them;
 *   3. sets resource limits (address space, processes, files, file size, no core dumps);
 *   4. setgroups: the browser and fbprobe get {3003 inet} (Android kernels with
 *      CONFIG_ANDROID_PARANOID_NETWORK only let that group open network sockets); the video
 *      player and the probe parse untrusted media and get no group at all, with or without
 *      sound; only "mixer" (the image's mixer file, never media) gets {1005 audio}; then
 *      setresgid/setresuid(10000), PR_SET_NO_NEW_PRIVS, and checks that root cannot be regained;
 *   5. closes every other fd and execs the fixed app path with a fixed environment.
 * Any failure stops it with exit status 70-79 BEFORE the app runs: the app never runs as root
 * and never runs half-dropped. The app id is checked against a fixed table; nothing from the
 * command line ends up in a path.
 *
 * Video files (app "videos"): root opens them so the app never needs a path, but never reads
 * them: the player (uid 10000) parses them. Only the two fixed folders RAPP_MEDIA_RAM (always)
 * and RAPP_MEDIA_SD (with --sd, when the engine saw the microSD card mounted) are read; every
 * path component is opened with O_NOFOLLOW, a file is opened only when it is a plain file
 * (checked before and after the open, same inode) with a simple name ([A-Za-z0-9 ._()+,-],
 * not starting with "." or "-", at most 120 characters) and a known media extension, read-only,
 * non-blocking, at most 40 files (memory first, then the microSD card, by name). They reach the
 * app as RAPP_MEDIA_FDS / RAPP_MEDIA_NAMES ("m:" memory, "s:" microSD) / RAPP_MEDIA_SKIPPED.
 * "probe" passes its standard input (a plain file the engine opened read-only) and nothing else:
 * rvplay --probe-fd 0 reads it as uid 10000; root never parses a media file.
 * "--audio" needs RAPP_MIXER (the image's mixer file) owned by root and not writable by others;
 * rapp-run reads its card= and device= lines and opens that one playback device
 * (RAPP_SND_DIR/pcmC<card>D<device>p, a character device, O_NOFOLLOW, non-blocking) as root;
 * the player gets only that descriptor (RAPP_PCM_FD), no audio group, so it can neither open
 * another sound device nor change a mixer control. Without the device it plays muted.
 * "mixer --apply" sets the file's controls and prints their old values (the engine keeps them);
 * "mixer --restore" reads them back from its standard input (a plain file, like the probe).
 *
 * --reap ends every process of the app user that is still alive (an app that left its process
 * group with fork + setsid would otherwise keep the screen and the touch panel open): a child
 * drops to uid 10000 with no groups and no capabilities and sends SIGKILL to -1, which reaches
 * exactly the processes of that user; repeated until /proc shows none (zombies hold nothing).
 * Exit 0 when none is left, 1 when some still are after 3 s, 7x when it cannot drop safely.
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/ioctl.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include <linux/capability.h>
#include <linux/input.h>

#ifndef RAPP_ROOT
#define RAPP_ROOT "/tmp/rapps/root"
#endif
#ifndef RAPP_HOME
#define RAPP_HOME "/tmp/rapps-home"
#endif
#ifndef RAPP_FB_DEV1
#define RAPP_FB_DEV1 "/dev/graphics/fb0"
#endif
#ifndef RAPP_FB_DEV2
#define RAPP_FB_DEV2 "/dev/fb0"
#endif
#ifndef RAPP_INPUT_DIR
#define RAPP_INPUT_DIR "/dev/input"
#endif
#ifndef RAPP_MEMINFO
#define RAPP_MEMINFO "/proc/meminfo"
#endif
#ifndef RAPP_PROC
#define RAPP_PROC "/proc"
#endif
#ifndef RAPP_MEDIA_RAM
#define RAPP_MEDIA_RAM "/tmp/inetrec/media"
#endif
#ifndef RAPP_MEDIA_SD
#define RAPP_MEDIA_SD "/external_sd/InternetRecovery/media"
#endif
#ifndef RAPP_MIXER
#define RAPP_MIXER "/inetrec/etc/mixer-jkm.txt"
#endif
#ifndef RAPP_SND_DIR
#define RAPP_SND_DIR "/dev/snd"
#endif
#define RAPP_UID 10000
#define RAPP_GID 10000
#define AID_INET 3003            /* Android "inet" group: may open AF_INET/AF_INET6 sockets */
#define AID_AUDIO 1005           /* Android "audio" group: /dev/snd */
#define RAPP_MAX_INPUT 6
#define RAPP_MAX_MEDIA 40
#define FIRST_FD 3
#define KEEP_KB 524288L          /* memory kept for the recovery: 512 MiB */
#define MIN_AS_KB 262144L        /* the app gets at least 256 MiB ... */
#define MAX_AS_KB 1048576L       /* ... and at most 1 GiB of address space */

/* what an app gets */
#define A_SCREEN 1               /* framebuffer + input */
#define A_MEDIA 2                /* the media files of the two folders */
#define A_STDIN_FILE 4           /* standard input must be a plain file (the probe) */

struct app {
	const char *id;
	const char *path;        /* relative to RAPP_ROOT */
	const char *args[4];
	int what;
	gid_t group;             /* the one supplementary group, or 0 for none */
	int nproc;               /* processes and threads of the app user */
};

static const struct app apps[] = {
	{ "browser", "bin/netsurf-fb", { "-f", "linux", NULL, NULL }, A_SCREEN, AID_INET, 8 },
	{ "fbprobe", "bin/fbprobe", { NULL, NULL, NULL, NULL }, A_SCREEN, AID_INET, 8 },
	/* the video player: decoder threads, no network */
	{ "videos", "bin/rvplay", { "--player", NULL, NULL, NULL }, A_SCREEN | A_MEDIA, 0, 24 },
	{ "probe", "bin/rvplay", { "--probe-fd", "0", NULL, NULL }, A_STDIN_FILE, 0, 4 },
	{ "mixer", "bin/rvplay", { "--mixer-list", NULL, NULL, NULL }, 0, AID_AUDIO, 4 },
};

static const char *const media_ext[] = { "mp4", "m4v", "mov", "mkv", "webm", "mp3", "ogg", "opus", "m4a", "wav" };

static void die(int code, const char *what)
{
	int e = errno;
	fprintf(stderr, "rapp-run: %s%s%s\n", what, e ? ": " : "", e ? strerror(e) : "");
	_exit(code);
}

/* root-owned, not writable by group/others, of the expected type */
static void check_owned(const char *path, mode_t type)
{
	struct stat st;
	errno = 0;
	if (lstat(path, &st) != 0)
		die(70, path);
	if ((st.st_mode & S_IFMT) != type || st.st_uid != 0 || (st.st_mode & 022) != 0) {
		errno = 0;
		fprintf(stderr, "rapp-run: %s must be root-owned and not writable by others\n", path);
		_exit(70);
	}
}

#define BITS(n) (((n) + 8 * sizeof(unsigned long) - 1) / (8 * sizeof(unsigned long)))
#define HAS(a, b) (((a)[(b) / (8 * sizeof(unsigned long))] >> ((b) % (8 * sizeof(unsigned long)))) & 1UL)

/* 1 = a touch screen or a device with Power/volume keys */
static int wanted_input(int fd)
{
	unsigned long ev[BITS(EV_MAX + 1)], abs[BITS(ABS_MAX + 1)], key[BITS(KEY_MAX + 1)];
	memset(ev, 0, sizeof(ev));
	memset(abs, 0, sizeof(abs));
	memset(key, 0, sizeof(key));
	if (ioctl(fd, EVIOCGBIT(0, sizeof(ev)), ev) < 0) {
#ifdef RAPP_ACCEPT_NON_EVDEV
		return 1;        /* PC test build only: fake input files */
#else
		return 0;
#endif
	}
	if (HAS(ev, EV_ABS) && ioctl(fd, EVIOCGBIT(EV_ABS, sizeof(abs)), abs) >= 0
	    && (HAS(abs, ABS_MT_POSITION_X) || HAS(abs, ABS_X)))
		return 1;
	if (HAS(ev, EV_KEY) && ioctl(fd, EVIOCGBIT(EV_KEY, sizeof(key)), key) >= 0
	    && (HAS(key, KEY_POWER) || HAS(key, KEY_VOLUMEUP) || HAS(key, KEY_VOLUMEDOWN)))
		return 1;
	return 0;
}

static long mem_available_kb(void)
{
	char line[128];
	long kb = -1;
	FILE *f = fopen(RAPP_MEMINFO, "re");
	if (f == NULL)
		return -1;
	while (fgets(line, sizeof(line), f))
		if (sscanf(line, "MemAvailable: %ld kB", &kb) == 1)
			break;
	fclose(f);
	return kb;
}

/* address space for the app: what is available beyond KEEP_KB, within [MIN_AS_KB, MAX_AS_KB]
 * (signed arithmetic: with less than KEEP_KB available the app gets the minimum) */
static rlim_t app_as_limit(long avail_kb)
{
	long kb = MAX_AS_KB;
	if (avail_kb > 0) {
		kb = avail_kb - KEEP_KB;
		if (kb < MIN_AS_KB)
			kb = MIN_AS_KB;
		if (kb > MAX_AS_KB)
			kb = MAX_AS_KB;
	}
	return (rlim_t)kb * 1024;
}

/* drop to the app user for good: no groups but the given ones, no capabilities left */
static void drop_to_app_user(size_t ngroups, const gid_t *groups)
{
	struct __user_cap_header_struct hdr;
	struct __user_cap_data_struct cap[2];
	uid_t ru, eu, su;
	gid_t rg, eg, sg;

	errno = 0;
	if (setgroups(ngroups, groups) != 0)
		die(74, "setgroups");
	if (setresgid(RAPP_GID, RAPP_GID, RAPP_GID) != 0)
		die(74, "setresgid");
	if (setresuid(RAPP_UID, RAPP_UID, RAPP_UID) != 0)
		die(74, "setresuid");
	if (getresuid(&ru, &eu, &su) != 0 || getresgid(&rg, &eg, &sg) != 0
	    || ru != RAPP_UID || eu != RAPP_UID || su != RAPP_UID
	    || rg != RAPP_GID || eg != RAPP_GID || sg != RAPP_GID)
		die(75, "ids did not change");
	if (setuid(0) == 0 || setgid(0) == 0 || seteuid(0) == 0) {
		errno = 0;
		die(75, "root could be regained");
	}
	memset(&hdr, 0, sizeof(hdr));
	memset(cap, 0, sizeof(cap));
	hdr.version = _LINUX_CAPABILITY_VERSION_3;
	if (syscall(SYS_capget, &hdr, cap) != 0 || cap[0].effective || cap[1].effective
	    || cap[0].permitted || cap[1].permitted) {
		errno = 0;
		die(75, "capabilities left after the drop");
	}
}

/* 1 when a process of the app user that is not a zombie exists (or /proc cannot be read) */
static int app_user_alive(void)
{
	DIR *d = opendir(RAPP_PROC);
	struct dirent *de;
	int alive = 0;
	if (d == NULL)
		return 1;
	while (!alive && (de = readdir(d)) != NULL) {
		char path[300], buf[1024], state = 0;
		const char *p;
		unsigned int u[4];
		ssize_t n;
		int fd;
		if (de->d_name[0] < '1' || de->d_name[0] > '9')
			continue;
		snprintf(path, sizeof(path), "%s/%s/status", RAPP_PROC, de->d_name);
		fd = open(path, O_RDONLY | O_CLOEXEC);
		if (fd < 0)
			continue;
		n = read(fd, buf, sizeof(buf) - 1);
		close(fd);
		if (n <= 0)
			continue;
		buf[n] = 0;
		p = strstr(buf, "\nState:");
		if (p == NULL || sscanf(p, "\nState: %c", &state) != 1 || state == 'Z' || state == 'X')
			continue;
		p = strstr(buf, "\nUid:");
		if (p != NULL && sscanf(p, "\nUid: %u %u %u %u", &u[0], &u[1], &u[2], &u[3]) == 4
		    && (u[0] == RAPP_UID || u[1] == RAPP_UID || u[2] == RAPP_UID || u[3] == RAPP_UID))
			alive = 1;
	}
	closedir(d);
	return alive;
}

static int reap(void)
{
	struct timespec pause = { 0, 100 * 1000 * 1000 };
	int round;
	for (round = 0; round < 30; round++) {
		pid_t pid;
		int st = 0;
		if (!app_user_alive())
			return 0;
		pid = fork();
		if (pid < 0)
			die(79, "fork");
		if (pid == 0) {
			drop_to_app_user(0, NULL);
			kill(-1, SIGKILL);       /* every process this user may signal: its own */
			_exit(0);
		}
		while (waitpid(pid, &st, 0) < 0)
			if (errno != EINTR)
				die(79, "waitpid");
		if (!WIFEXITED(st) || WEXITSTATUS(st) != 0) {
			fprintf(stderr, "rapp-run: the reaper could not drop to the app user\n");
			return WIFEXITED(st) ? WEXITSTATUS(st) : 79;
		}
		nanosleep(&pause, NULL);
	}
	fprintf(stderr, "rapp-run: processes of the app user are still running\n");
	return 1;
}

/* closes every fd from 'first' up, whatever the fd limit was (the /proc list, else up to the
 * limit the launcher was started with) */
static void close_from(int first, rlim_t start_limit)
{
	DIR *d = opendir("/proc/self/fd");
	struct dirent *de;
	long i, top;
	if (d != NULL) {
		int self = dirfd(d);
		while ((de = readdir(d)) != NULL) {
			long fd = strtol(de->d_name, NULL, 10);
			if (de->d_name[0] >= '0' && de->d_name[0] <= '9' && fd >= first && fd != self)
				close((int)fd);
		}
		closedir(d);
		return;
	}
	top = (start_limit == RLIM_INFINITY || start_limit > (1 << 20)) ? (1 << 20) : (long)start_limit;
	for (i = first; i < top; i++)
		close((int)i);
}

static void limit(int res, rlim_t v, const char *name)
{
	struct rlimit r;
	r.rlim_cur = r.rlim_max = v;
	errno = 0;
	if (setrlimit(res, &r) != 0)
		die(73, name);
}

/* the card= and device= lines of the image's mixer file (checked root-owned): 0 = found */
static int mixer_card_device(int *card, int *device)
{
	char line[256];
	int c = -1, d = -1;
	FILE *f = fopen(RAPP_MIXER, "re");
	if (f == NULL)
		return -1;
	while (fgets(line, sizeof(line), f)) {
		char *end;
		long v;
		int *to = strncmp(line, "card=", 5) == 0 ? &c : strncmp(line, "device=", 7) == 0 ? &d : NULL;
		const char *num = to == &c ? line + 5 : line + 7;
		if (to == NULL || *to >= 0 || *num < '0' || *num > '9')
			continue;
		v = strtol(num, &end, 10);
		while (*end == ' ' || *end == '\t' || *end == '\r' || *end == '\n')
			end++;
		if (*end == 0 && v >= 0 && v <= (to == &c ? 7 : 63))
			*to = (int)v;
	}
	fclose(f);
	if (c < 0 || d < 0)
		return -1;
	*card = c;
	*device = d;
	return 0;
}

/* the playback device for the player, opened as root: a character device, never a symlink */
static int open_pcm(void)
{
	char dev[128];
	struct stat st;
	int card, device, fd;
	if (mixer_card_device(&card, &device) != 0) {
		fprintf(stderr, "rapp-run: the mixer file names no card= and device=: no sound\n");
		return -1;
	}
	snprintf(dev, sizeof(dev), "%s/pcmC%dD%dp", RAPP_SND_DIR, card, device);
	fd = open(dev, O_RDWR | O_NONBLOCK | O_NOFOLLOW | O_NOCTTY | O_CLOEXEC);
	if (fd < 0 || fstat(fd, &st) != 0 || !S_ISCHR(st.st_mode)) {
		fprintf(stderr, "rapp-run: cannot open %s: no sound\n", dev);
		if (fd >= 0)
			close(fd);
		return -1;
	}
	return fd;
}

/* ------------------------------------------------------------------ media files (videos) */

static int media_name_ok(const char *n)
{
	size_t l = strlen(n), i;
	const char *dot;
	if (l == 0 || l > 120 || n[0] == '.' || n[0] == '-')
		return 0;
	for (i = 0; i < l; i++) {
		char c = n[i];
		if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || strchr(" ._()+,-", c)))
			return 0;
	}
	dot = strrchr(n, '.');
	if (dot == NULL)
		return 0;
	for (i = 0; i < sizeof(media_ext) / sizeof(media_ext[0]); i++)
		if (strcasecmp(dot + 1, media_ext[i]) == 0)
			return 1;
	return 0;
}

/* looks like a media file (by its extension), whatever its name: counted when skipped */
static int media_like(const char *n)
{
	const char *dot = strrchr(n, '.');
	size_t i;
	if (dot == NULL || n[0] == '.')
		return 0;
	for (i = 0; i < sizeof(media_ext) / sizeof(media_ext[0]); i++)
		if (strcasecmp(dot + 1, media_ext[i]) == 0)
			return 1;
	return 0;
}

/* opens an absolute directory path one component at a time, never following a symlink */
static int open_dir_nofollow(const char *path)
{
	char buf[256], *p, *save = NULL;
	int fd;
	if (path[0] != '/' || strlen(path) >= sizeof(buf))
		return -1;
	snprintf(buf, sizeof(buf), "%s", path);
	fd = open("/", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
	for (p = strtok_r(buf, "/", &save); p != NULL && fd >= 0; p = strtok_r(NULL, "/", &save)) {
		int next;
		if (strcmp(p, ".") == 0 || strcmp(p, "..") == 0) {
			close(fd);
			return -1;
		}
		next = openat(fd, p, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
		close(fd);
		fd = next;
	}
	return fd;
}

static int cmp_str(const void *a, const void *b)
{
	return strcmp(*(char *const *)a, *(char *const *)b);
}

struct media_set {
	int fd[RAPP_MAX_MEDIA];
	char where[RAPP_MAX_MEDIA];
	char name[RAPP_MAX_MEDIA][121];
	int n, skipped;
};

/* the media files of one folder (a missing folder is no error) */
static void media_scan(const char *dir, char where, struct media_set *m)
{
	int dfd = open_dir_nofollow(dir), n = 0, i;
	DIR *d;
	struct dirent *de;
	char *names[256];
	if (dfd < 0)
		return;
	d = fdopendir(dup(dfd));
	if (d == NULL) {
		close(dfd);
		return;
	}
	while ((de = readdir(d)) != NULL && n < 256) {
		if (!media_like(de->d_name))
			continue;
		if (!media_name_ok(de->d_name)) {
			m->skipped++;
			continue;
		}
		names[n] = strdup(de->d_name);
		if (names[n] != NULL)
			n++;
	}
	closedir(d);
	qsort(names, (size_t)n, sizeof(names[0]), cmp_str);
	for (i = 0; i < n; i++) {
		struct stat before, after;
		int fd = -1;
		if (m->n < RAPP_MAX_MEDIA && fstatat(dfd, names[i], &before, AT_SYMLINK_NOFOLLOW) == 0 && S_ISREG(before.st_mode))
			fd = openat(dfd, names[i], O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_NOCTTY | O_CLOEXEC);
		if (fd >= 0 && fstat(fd, &after) == 0 && S_ISREG(after.st_mode) && after.st_ino == before.st_ino
		    && after.st_dev == before.st_dev) {
			m->fd[m->n] = fd;
			m->where[m->n] = where;
			snprintf(m->name[m->n], sizeof(m->name[0]), "%s", names[i]);
			m->n++;
		} else {
			if (fd >= 0)
				close(fd);
			m->skipped++;
		}
		free(names[i]);
	}
	close(dfd);
}

int main(int argc, char **argv)
{
	const struct app *a = NULL;
	const char *refresh = "auto";
	char path[256], env_fds[64], env_refresh[32], env_mfds[RAPP_MAX_MEDIA * 4 + 32];
	char env_mnames[RAPP_MAX_MEDIA * 124 + 32], env_skipped[48], env_pcm[32];
	char *nargv[8], *nenv[16];
	int fds[1 + RAPP_MAX_INPUT + RAPP_MAX_MEDIA + 1], n = 0, n_screen = 0, i, ne = 0, na = 0, pcm_at = -1;
	int opt_sd = 0, opt_audio = 0, opt_refresh = 0;
	const char *opt_mixer = NULL;   /* mixer: --check, --apply or --restore */
	gid_t groups[1];
	size_t ngroups = 0;
	struct media_set *media = NULL;
	struct rlimit start_nofile;
	struct stat st;
	rlim_t as;
	size_t k;

	if (argc < 2 || argc > 5) {
		fprintf(stderr, "usage: rapp-run browser|fbprobe [--refresh=MODE] | videos [--sd] [--audio] [--refresh=MODE] | "
				"probe < FILE | mixer [--check | --apply | --restore < SAVED] | --reap\n");
		return 64;
	}
	if (argc == 2 && strcmp(argv[1], "--reap") == 0) {
		errno = 0;
		if (geteuid() != 0 || getuid() != 0)
			die(71, "must be started by root");
		return reap();
	}
	for (k = 0; k < sizeof(apps) / sizeof(apps[0]); k++)
		if (strcmp(argv[1], apps[k].id) == 0)
			a = &apps[k];
	if (a == NULL) {
		fprintf(stderr, "rapp-run: unknown app\n");
		return 64;
	}
	/* options: fixed words only, each at most once, only for the apps that take them */
	for (i = 2; i < argc; i++) {
		const char *o = argv[i];
		if ((a->what & A_SCREEN) && !opt_refresh
		    && (strcmp(o, "--refresh=auto") == 0 || strcmp(o, "--refresh=flip") == 0 || strcmp(o, "--refresh=pan") == 0
			|| strcmp(o, "--refresh=copy") == 0)) {
			refresh = o + 10;
			opt_refresh = 1;
		} else if ((a->what & A_MEDIA) && !opt_sd && strcmp(o, "--sd") == 0) {
			opt_sd = 1;
		} else if ((a->what & A_MEDIA) && !opt_audio && strcmp(o, "--audio") == 0) {
			opt_audio = 1;
		} else if (strcmp(a->id, "mixer") == 0 && opt_mixer == NULL
			   && (strcmp(o, "--check") == 0 || strcmp(o, "--apply") == 0 || strcmp(o, "--restore") == 0)) {
			opt_mixer = o;
		} else {
			fprintf(stderr, "rapp-run: bad option\n");
			return 64;
		}
	}
	errno = 0;
	if (geteuid() != 0 || getuid() != 0)
		die(71, "must be started by root (it drops to the app user itself)");
	umask(077);

	/* 1. the app and where it comes from */
	check_owned(RAPP_ROOT, S_IFDIR);
	snprintf(path, sizeof(path), "%s/bin", RAPP_ROOT);
	check_owned(path, S_IFDIR);
	snprintf(path, sizeof(path), "%s/%s", RAPP_ROOT, a->path);
	check_owned(path, S_IFREG);
	errno = 0;
	if (lstat(RAPP_HOME, &st) != 0)
		die(70, RAPP_HOME);
	if (!S_ISDIR(st.st_mode) || st.st_uid != RAPP_UID || st.st_gid != RAPP_GID || (st.st_mode & 07777) != 0700) {
		errno = 0;
		die(70, RAPP_HOME " must be a 0700 directory of uid/gid 10000");
	}
	if (opt_audio || opt_mixer)
		check_owned(RAPP_MIXER, S_IFREG);   /* the image's mixer file, not something of the app's */
	if ((a->what & A_STDIN_FILE) || (opt_mixer && strcmp(opt_mixer, "--restore") == 0)) {
		errno = 0;
		if (fstat(0, &st) != 0 || !S_ISREG(st.st_mode)) {
			errno = 0;
			die(70, "standard input must be a plain file");
		}
	}

	/* 2. devices and files, opened while still root (never read here) */
	if (a->what & A_SCREEN) {
		errno = 0;
		fds[0] = open(RAPP_FB_DEV1, O_RDWR | O_CLOEXEC);
		if (fds[0] < 0)
			fds[0] = open(RAPP_FB_DEV2, O_RDWR | O_CLOEXEC);
		if (fds[0] < 0)
			die(72, "cannot open the framebuffer");
		n = 1;
		for (i = 0; i < 32 && n < 1 + RAPP_MAX_INPUT; i++) {
			char dev[64];
			int fd;
			snprintf(dev, sizeof(dev), "%s/event%d", RAPP_INPUT_DIR, i);
			fd = open(dev, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
			if (fd < 0)
				continue;
			if (wanted_input(fd))
				fds[n++] = fd;
			else
				close(fd);
		}
		n_screen = n;
	}
	if (a->what & A_MEDIA) {
		media = calloc(1, sizeof(*media));
		if (media == NULL)
			die(72, "out of memory");
		media_scan(RAPP_MEDIA_RAM, 'm', media);
		if (opt_sd)
			media_scan(RAPP_MEDIA_SD, 's', media);
		for (i = 0; i < media->n; i++)
			fds[n++] = media->fd[i];
	}
	if (opt_audio) {
		int pfd = open_pcm();
		if (pfd >= 0) {
			pcm_at = n;
			fds[n++] = pfd;
		}
	}
	/* move them to 3, 4, ... (first out of the way, then into place, inheritable) */
	for (i = 0; i < n; i++) {
		int hi = fcntl(fds[i], F_DUPFD_CLOEXEC, 200);
		if (hi < 0)
			die(72, "dup");
		close(fds[i]);
		fds[i] = hi;
	}
	for (i = 0; i < n; i++) {
		if (dup2(fds[i], FIRST_FD + i) != FIRST_FD + i)
			die(72, "dup2");
		close(fds[i]);
	}

	/* 3. limits */
	if (getrlimit(RLIMIT_NOFILE, &start_nofile) != 0)
		start_nofile.rlim_cur = RLIM_INFINITY;
	as = app_as_limit(mem_available_kb());
	limit(RLIMIT_AS, as, "RLIMIT_AS");
	limit(RLIMIT_DATA, as, "RLIMIT_DATA");
	limit(RLIMIT_CORE, 0, "RLIMIT_CORE");
	limit(RLIMIT_NPROC, (rlim_t)a->nproc, "RLIMIT_NPROC");
	limit(RLIMIT_NOFILE, 256, "RLIMIT_NOFILE");
	limit(RLIMIT_FSIZE, (rlim_t)64 << 20, "RLIMIT_FSIZE");

	/* 4. drop root, for good */
	if (a->group != 0)
		groups[ngroups++] = a->group;   /* never for the player or the probe, even with sound */
	drop_to_app_user(ngroups, ngroups ? groups : NULL);
	errno = 0;
	if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0 || prctl(PR_GET_NO_NEW_PRIVS, 0, 0, 0, 0) != 1)
		die(76, "PR_SET_NO_NEW_PRIVS");
	if (chdir(RAPP_HOME) != 0 || access(RAPP_HOME, R_OK | W_OK | X_OK) != 0)
		die(77, "HOME not usable by the app user");

	/* 5. nothing else is inherited */
	close_from(FIRST_FD + n, start_nofile.rlim_cur);
	nenv[ne++] = (char *)"PATH=" RAPP_ROOT "/bin";
	nenv[ne++] = (char *)"HOME=" RAPP_HOME;
	nenv[ne++] = (char *)"TMPDIR=" RAPP_HOME;
	nenv[ne++] = (char *)"LANG=C.UTF-8";
	if (strcmp(a->id, "browser") == 0)
		nenv[ne++] = (char *)"NETSURFRES=" RAPP_ROOT "/share/netsurf/";
	if (a->what & A_SCREEN) {
		snprintf(env_fds, sizeof(env_fds), "RAPP_INPUT_FDS=");
		for (i = 1; i < n_screen; i++) {
			size_t l = strlen(env_fds);
			snprintf(env_fds + l, sizeof(env_fds) - l, "%s%d", i > 1 ? "," : "", FIRST_FD + i);
		}
		snprintf(env_refresh, sizeof(env_refresh), "FBKIT_REFRESH=%s", refresh);
		nenv[ne++] = (char *)"RAPP_FB_FD=3";
		nenv[ne++] = env_fds;
		nenv[ne++] = env_refresh;
	}
	if (media != NULL) {
		snprintf(env_mfds, sizeof(env_mfds), "RAPP_MEDIA_FDS=");
		snprintf(env_mnames, sizeof(env_mnames), "RAPP_MEDIA_NAMES=");
		for (i = 0; i < media->n; i++) {
			size_t l = strlen(env_mfds), m = strlen(env_mnames);
			snprintf(env_mfds + l, sizeof(env_mfds) - l, "%s%d", i ? "," : "", FIRST_FD + n_screen + i);
			snprintf(env_mnames + m, sizeof(env_mnames) - m, "%s%c:%s", i ? "/" : "", media->where[i], media->name[i]);
		}
		snprintf(env_skipped, sizeof(env_skipped), "RAPP_MEDIA_SKIPPED=%d", media->skipped);
		nenv[ne++] = env_mfds;
		nenv[ne++] = env_mnames;
		nenv[ne++] = env_skipped;
	}
	if (pcm_at >= 0) {
		snprintf(env_pcm, sizeof(env_pcm), "RAPP_PCM_FD=%d", FIRST_FD + pcm_at);
		nenv[ne++] = env_pcm;
	}
	nenv[ne] = NULL;
	nargv[na++] = path;
	for (k = 0; k < 4 && a->args[k]; k++)
		nargv[na++] = (char *)a->args[k];
	if (pcm_at >= 0) {
		nargv[na++] = (char *)"--audio";
		nargv[na++] = (char *)RAPP_MIXER;
	}
	if (opt_mixer) {
		na = 1;
		nargv[na++] = (char *)(strcmp(opt_mixer, "--check") == 0 ? "--mixer-check"
				       : strcmp(opt_mixer, "--apply") == 0 ? "--mixer-apply" : "--mixer-restore");
		nargv[na++] = (char *)RAPP_MIXER;
	}
	nargv[na] = NULL;
	execve(path, nargv, nenv);
	die(78, "exec");
	return 78;
}
