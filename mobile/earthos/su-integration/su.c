/*
 * EarthOS S su binary
 * Manufacturer: Harmony
 *
 * Minimal setuid-root su for EarthOS S.  Cross-compile for aarch64:
 *   aarch64-linux-gnu-gcc -static -O2 -o su su.c
 *
 * Access policy:
 *   - uid 0 (root), 1000 (system), 2000 (shell): always allowed
 *   - App UIDs 10000-19999: allowed if listed in /data/su/su.conf,
 *     or if persist.sys.root_access >= 1
 *   - All others: denied
 *
 * Logging:
 *   Every access attempt (granted or denied) is appended to
 *   /data/su/su.log with timestamp, caller info, and result.
 *
 * BOOT_TEST_RESULT: Not tested on any phone.  Compiled only.
 */

#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <pwd.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#include "su.h"

static void die(const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    vfprintf(stderr, fmt, ap);
    va_end(ap);
    fprintf(stderr, "\n");
    exit(1);
}

static void ensure_log_dir(void) {
    mkdir("/data/su", 0700);
    if (chown("/data/su", AID_ROOT, AID_ROOT) < 0) {
        /* best-effort; /data may not exist yet */
    }
}

static int open_log(void) {
    ensure_log_dir();
    int fd = open(SU_LOG_PATH, O_WRONLY | O_CREAT | O_APPEND, 0600);
    if (fd < 0)
        return -1;

    /* rotate if too large */
    struct stat st;
    if (fstat(fd, &st) == 0 && st.st_size > MAX_LOG_SIZE) {
        close(fd);
        rename(SU_LOG_PATH, SU_LOG_PATH ".old");
        fd = open(SU_LOG_PATH, O_WRONLY | O_CREAT | O_APPEND, 0600);
    }
    return fd;
}

void su_log_access(struct su_context *ctx, int granted) {
    int fd = open_log();
    if (fd < 0)
        return;

    time_t now = time(NULL);
    struct tm tm;
    localtime_r(&now, &tm);

    char buf[512];
    int n = snprintf(buf, sizeof(buf),
        "%04d-%02d-%02d %02d:%02d:%02d  "
        "uid=%d(%s) pid=%d -> uid=%d  "
        "cmd=\"%s\"  %s\n",
        tm.tm_year + 1900, tm.tm_mon + 1, tm.tm_mday,
        tm.tm_hour, tm.tm_min, tm.tm_sec,
        ctx->req.caller_uid, ctx->caller_name, ctx->req.caller_pid,
        ctx->req.target_uid,
        ctx->req.command ? ctx->req.command : "(shell)",
        granted ? "GRANTED" : "DENIED");

    if (n > 0)
        if (write(fd, buf, (size_t)n) < 0) {
            /* best-effort logging */
        }
    close(fd);
}

int su_resolve_caller(struct su_context *ctx) {
    ctx->req.caller_uid = getuid();
    ctx->req.caller_gid = getgid();
    ctx->req.caller_pid = getpid();

    struct passwd *pw = getpwuid(ctx->req.caller_uid);
    if (pw && pw->pw_name)
        snprintf(ctx->caller_name, sizeof(ctx->caller_name), "%s", pw->pw_name);
    else
        snprintf(ctx->caller_name, sizeof(ctx->caller_name), "%d", ctx->req.caller_uid);

    return 0;
}

static int uid_in_allowlist(uid_t uid) {
    FILE *fp = fopen(SU_CONF_PATH, "r");
    if (!fp)
        return 0;

    char line[256];
    while (fgets(line, sizeof(line), fp)) {
        /* skip comments and blank lines */
        if (line[0] == '#' || line[0] == '\n')
            continue;
        char *nl = strchr(line, '\n');
        if (nl) *nl = '\0';

        /* format: "allow <uid>" or "allow *" */
        if (strncmp(line, "allow ", 6) == 0) {
            const char *val = line + 6;
            if (strcmp(val, "*") == 0) {
                fclose(fp);
                return 1;
            }
            uid_t listed = (uid_t)atoi(val);
            if (listed == uid) {
                fclose(fp);
                return 1;
            }
        }
    }
    fclose(fp);
    return 0;
}

static int get_root_access_prop(void) {
    /* read persist.sys.root_access from /data/property or __system_property_get */
    FILE *fp = fopen("/data/property/persist.sys.root_access", "r");
    if (!fp) {
        /* try /data/local.prop */
        fp = fopen("/data/local.prop", "r");
        if (!fp)
            return 0;
        char line[256];
        while (fgets(line, sizeof(line), fp)) {
            if (strncmp(line, "persist.sys.root_access=", 24) == 0) {
                int val = atoi(line + 24);
                fclose(fp);
                return val;
            }
        }
        fclose(fp);
        return 0;
    }
    char val[16] = {0};
    if (fgets(val, sizeof(val), fp)) {
        /* value read into val */
    }
    fclose(fp);
    return atoi(val);
}

int su_check_access(struct su_context *ctx) {
    uid_t uid = ctx->req.caller_uid;

    /* root, system, shell: always allowed */
    if (uid == AID_ROOT || uid == AID_SYSTEM || uid == AID_SHELL)
        return SU_ALLOW;

    /* isolated processes: always denied */
    if (uid >= AID_ISOLATED)
        return SU_DENY;

    /* app UIDs: check allowlist then system property */
    if (uid >= AID_APP_START && uid <= AID_APP_END) {
        if (uid_in_allowlist(uid))
            return SU_ALLOW;
        if (get_root_access_prop() >= 1)
            return SU_ALLOW;
    }

    return SU_DENY;
}

int su_exec(struct su_context *ctx) {
    if (setgid(ctx->req.target_gid) != 0)
        die("su: setgid(%d): %s", ctx->req.target_gid, strerror(errno));
    if (setuid(ctx->req.target_uid) != 0)
        die("su: setuid(%d): %s", ctx->req.target_uid, strerror(errno));

    /* clear supplementary groups when going to root */
    if (ctx->req.target_uid == AID_ROOT)
        setgroups(0, NULL);

    const char *shell = ctx->req.shell;
    if (!shell)
        shell = "/system/bin/sh";

    if (ctx->req.command) {
        execl(shell, shell, "-c", ctx->req.command, (char *)NULL);
    } else if (ctx->req.login_shell) {
        const char *basename = strrchr(shell, '/');
        char login_name[256];
        snprintf(login_name, sizeof(login_name), "-%s",
                 basename ? basename + 1 : shell);
        execl(shell, login_name, (char *)NULL);
    } else {
        execl(shell, shell, (char *)NULL);
    }

    die("su: exec %s: %s", shell, strerror(errno));
    return 1;
}

static void usage(void) {
    fprintf(stderr,
        "EarthOS su v" SU_VERSION "\n"
        "Usage: su [options] [--] [UID [command]]\n"
        "  -c CMD   pass CMD to shell\n"
        "  -s SHELL use SHELL instead of /system/bin/sh\n"
        "  -l       login shell\n"
        "  -p       preserve environment\n"
        "  -v       print version\n"
        "  -h       this help\n"
    );
    exit(1);
}

int main(int argc, char **argv) {
    struct su_context ctx;
    memset(&ctx, 0, sizeof(ctx));
    ctx.req.target_uid = AID_ROOT;
    ctx.req.target_gid = AID_ROOT;

    int opt;
    while ((opt = getopt(argc, argv, "c:s:lpvh")) != -1) {
        switch (opt) {
        case 'c': ctx.req.command = optarg; break;
        case 's': ctx.req.shell = optarg; break;
        case 'l': ctx.req.login_shell = 1; break;
        case 'p': ctx.req.preserve_env = 1; break;
        case 'v':
            printf("EarthOS su v" SU_VERSION " (code %d)\n", SU_VERSION_CODE);
            return 0;
        default: usage();
        }
    }

    /* remaining args: [UID [command...]] */
    if (optind < argc) {
        char *end;
        long uid = strtol(argv[optind], &end, 10);
        if (*end == '\0') {
            ctx.req.target_uid = (uid_t)uid;
            ctx.req.target_gid = (gid_t)uid;
            optind++;
        }
    }
    if (optind < argc && !ctx.req.command) {
        /* join remaining args as command */
        static char cmdbuf[4096];
        cmdbuf[0] = '\0';
        for (int i = optind; i < argc; i++) {
            if (i > optind) strcat(cmdbuf, " ");
            strncat(cmdbuf, argv[i], sizeof(cmdbuf) - strlen(cmdbuf) - 2);
        }
        ctx.req.command = cmdbuf;
    }

    su_resolve_caller(&ctx);

    int access = su_check_access(&ctx);
    su_log_access(&ctx, access == SU_ALLOW);

    if (access != SU_ALLOW) {
        fprintf(stderr, "su: permission denied (uid=%d)\n", ctx.req.caller_uid);
        return 1;
    }

    if (!ctx.req.preserve_env) {
        setenv("HOME", ctx.req.target_uid == AID_ROOT ? "/data" : "/", 1);
        setenv("USER", ctx.req.target_uid == AID_ROOT ? "root" : "shell", 1);
        setenv("LOGNAME", ctx.req.target_uid == AID_ROOT ? "root" : "shell", 1);
    }

    return su_exec(&ctx);
}
