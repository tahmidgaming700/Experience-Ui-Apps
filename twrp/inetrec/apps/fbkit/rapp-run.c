/* SPDX-License-Identifier: MIT
 *
 * rapp-run: starts one Internet Recovery "Recovery App" (JKM-LX2, unofficial) without root.
 *
 *   rapp-run <app> [--refresh=auto|flip|pan|copy]
 *   rapp-run --reap
 *
 * Run as root by the engine (inetrec app <id>, itself started by TWRP's runapp action). It:
 *   1. checks that the app file and its directories belong to root and are not writable by
 *      others, and that HOME belongs to the app user (10000) with mode 0700;
 *   2. opens the framebuffer and the touch screen / key input nodes (chosen by their
 *      capability bits; no grab) as root and hands them to the app as fds 3, 4, ...;
 *   3. sets resource limits (address space, processes, files, file size, no core dumps);
 *   4. setgroups({3003 inet}) (Android kernels with CONFIG_ANDROID_PARANOID_NETWORK only let
 *      that group open network sockets), setresgid/setresuid(10000), PR_SET_NO_NEW_PRIVS,
 *      and checks that root cannot be regained;
 *   5. closes every other fd and execs the fixed app path with a fixed environment.
 * Any failure stops it with exit status 70-79 BEFORE the app runs: the app never runs as root
 * and never runs half-dropped. The app id is checked against a fixed table; nothing from the
 * command line ends up in a path.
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
#define RAPP_UID 10000
#define RAPP_GID 10000
#define AID_INET 3003            /* Android "inet" group: may open AF_INET/AF_INET6 sockets */
#define RAPP_MAX_INPUT 6
#define FIRST_FD 3
#define APP_NPROC 8              /* processes (and threads) of the app user */
#define KEEP_KB 524288L          /* memory kept for the recovery: 512 MiB */
#define MIN_AS_KB 262144L        /* the app gets at least 256 MiB ... */
#define MAX_AS_KB 1048576L       /* ... and at most 1 GiB of address space */

struct app {
	const char *id;
	const char *path;        /* relative to RAPP_ROOT */
	const char *args[4];
};

static const struct app apps[] = {
	{ "browser", "bin/netsurf-fb", { "-f", "linux", NULL, NULL } },
	{ "fbprobe", "bin/fbprobe", { NULL, NULL, NULL, NULL } },
};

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

int main(int argc, char **argv)
{
	const struct app *a = NULL;
	const char *refresh = "auto";
	char path[256], env_fds[64], env_refresh[32];
	char *nargv[8], *nenv[12];
	int fds[1 + RAPP_MAX_INPUT], n = 0, i, ne = 0, na = 0;
	gid_t groups[1] = { AID_INET };
	struct rlimit start_nofile;
	struct stat st;
	rlim_t as;
	size_t k;

	if (argc < 2 || argc > 3) {
		fprintf(stderr, "usage: rapp-run <app> [--refresh=auto|flip|pan|copy] | rapp-run --reap\n");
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
	if (argc == 3) {
		if (strcmp(argv[2], "--refresh=auto") == 0 || strcmp(argv[2], "--refresh=flip") == 0
		    || strcmp(argv[2], "--refresh=pan") == 0 || strcmp(argv[2], "--refresh=copy") == 0)
			refresh = argv[2] + 10;
		else {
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

	/* 2. devices, opened while still root */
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
	limit(RLIMIT_NPROC, APP_NPROC, "RLIMIT_NPROC");
	limit(RLIMIT_NOFILE, 256, "RLIMIT_NOFILE");
	limit(RLIMIT_FSIZE, (rlim_t)64 << 20, "RLIMIT_FSIZE");

	/* 4. drop root, for good */
	drop_to_app_user(1, groups);
	errno = 0;
	if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0 || prctl(PR_GET_NO_NEW_PRIVS, 0, 0, 0, 0) != 1)
		die(76, "PR_SET_NO_NEW_PRIVS");
	if (chdir(RAPP_HOME) != 0 || access(RAPP_HOME, R_OK | W_OK | X_OK) != 0)
		die(77, "HOME not usable by the app user");

	/* 5. nothing else is inherited */
	close_from(FIRST_FD + n, start_nofile.rlim_cur);
	snprintf(env_fds, sizeof(env_fds), "RAPP_INPUT_FDS=");
	for (i = 1; i < n; i++) {
		size_t l = strlen(env_fds);
		snprintf(env_fds + l, sizeof(env_fds) - l, "%s%d", i > 1 ? "," : "", FIRST_FD + i);
	}
	snprintf(env_refresh, sizeof(env_refresh), "FBKIT_REFRESH=%s", refresh);
	nenv[ne++] = (char *)"PATH=" RAPP_ROOT "/bin";
	nenv[ne++] = (char *)"HOME=" RAPP_HOME;
	nenv[ne++] = (char *)"TMPDIR=" RAPP_HOME;
	nenv[ne++] = (char *)"LANG=C.UTF-8";
	nenv[ne++] = (char *)"NETSURFRES=" RAPP_ROOT "/share/netsurf/";
	nenv[ne++] = (char *)"RAPP_FB_FD=3";
	nenv[ne++] = env_fds;
	nenv[ne++] = env_refresh;
	nenv[ne] = NULL;
	nargv[na++] = path;
	for (k = 0; k < 4 && a->args[k]; k++)
		nargv[na++] = (char *)a->args[k];
	nargv[na] = NULL;
	execve(path, nargv, nenv);
	die(78, "exec");
	return 78;
}
