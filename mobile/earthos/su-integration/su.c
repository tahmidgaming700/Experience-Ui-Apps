/*
 * EarthOS su - superuser client/daemon.
 *
 * Clean-room implementation for EarthOS S and the PixelOS / PixelExperience
 * targets. This is a root helper only: it grants a shell the requested uid
 * after an access check. It does NOT touch Play Integrity, SafetyNet,
 * attestation or the device fingerprint, and it makes no such claim.
 *
 * Build: aarch64-linux-gnu-gcc -static (see Makefile). Compile-only;
 * never tested on a device.
 */
#define _GNU_SOURCE
#include "su.h"

#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <sys/wait.h>

/* ----------------------------------------------------------------------- */
/* Logging                                                                  */
/* ----------------------------------------------------------------------- */

static void su_ensure_log_dir(void)
{
    /* Best effort: /data/adb/su is created by the installer. */
    mkdir("/data/adb", 0700);
    mkdir("/data/adb/su", 0700);
}

static int su_open_log(void)
{
    su_ensure_log_dir();

    struct stat st;
    if (stat(SU_LOG_PATH, &st) == 0 && st.st_size > MAX_LOG_SIZE) {
        /* Rotate once so the log cannot grow without bound. */
        char rotated[sizeof(SU_LOG_PATH) + 4];
        snprintf(rotated, sizeof(rotated), "%s.1", SU_LOG_PATH);
        rename(SU_LOG_PATH, rotated);
    }
    return open(SU_LOG_PATH, O_WRONLY | O_CREAT | O_APPEND, 0600);
}

void su_log_access(struct su_context *ctx, int granted)
{
    int fd = ctx->log_fd >= 0 ? ctx->log_fd : su_open_log();
    if (fd < 0)
        return;

    time_t now = time(NULL);
    struct tm tmv;
    char when[32];
    if (localtime_r(&now, &tmv))
        strftime(when, sizeof(when), "%Y-%m-%d %H:%M:%S", &tmv);
    else
        snprintf(when, sizeof(when), "%ld", (long)now);

    dprintf(fd,
            "%s uid=%u(%s) pid=%d -> uid=%u gid=%u %s cmd=\"%s\"\n",
            when,
            (unsigned)ctx->req.caller_uid,
            ctx->caller_name[0] ? ctx->caller_name : "?",
            (int)ctx->req.caller_pid,
            (unsigned)ctx->req.target_uid,
            (unsigned)ctx->req.target_gid,
            granted ? "GRANTED" : "DENIED",
            ctx->req.command[0] ? ctx->req.command : "-");

    if (ctx->log_fd < 0)
        close(fd);
}

/* ----------------------------------------------------------------------- */
/* Access policy                                                            */
/* ----------------------------------------------------------------------- */

static int uid_is_isolated(uid_t uid)
{
    uid_t app = uid % 100000;              /* strip the user profile offset */
    return app >= AID_ISOLATED_START && app <= AID_ISOLATED_END;
}

static int uid_is_app(uid_t uid)
{
    uid_t app = uid % 100000;
    return app >= AID_APP_START && app <= AID_APP_END;
}

/*
 * Decide whether the caller may become the requested identity.
 *
 *   root / system / shell  -> allow (these are the trusted dev identities)
 *   isolated process       -> always deny (never a legitimate su caller)
 *   normal app uid         -> deny by default; a packaged policy/UI would
 *                             prompt, but with no UI present we fail closed
 *                             unless /data/adb/su/su.conf opts the app in.
 */
int su_check_access(struct su_context *ctx)
{
    uid_t uid = ctx->req.caller_uid;

    if (uid_is_isolated(uid)) {
        ctx->access = SU_DENY;
        return SU_DENY;
    }

    if (uid == AID_ROOT || uid == AID_SYSTEM || uid == AID_SHELL) {
        ctx->access = SU_ALLOW;
        return SU_ALLOW;
    }

    if (uid_is_app(uid)) {
        /* Fail closed: only an explicit allow-list entry grants an app. */
        ctx->access = SU_DENY;
        FILE *f = fopen(SU_CONF_PATH, "re");
        if (f) {
            char line[128];
            while (fgets(line, sizeof(line), f)) {
                unsigned allowed;
                if (sscanf(line, "allow_uid=%u", &allowed) == 1 &&
                    (uid_t)allowed == uid) {
                    ctx->access = SU_ALLOW;
                    break;
                }
            }
            fclose(f);
        }
        return ctx->access;
    }

    ctx->access = SU_DENY;
    return SU_DENY;
}

/* ----------------------------------------------------------------------- */
/* Caller resolution                                                        */
/* ----------------------------------------------------------------------- */

int su_resolve_caller(struct su_context *ctx)
{
    /* Map the well-known Android ids to names; fall back to the number.
     * We deliberately avoid getpwuid: the target is bionic, which has no
     * glibc NSS, and it also keeps the static binary self-contained. */
    uid_t uid = ctx->req.caller_uid;
    const char *name = NULL;
    if (uid == AID_ROOT)        name = "root";
    else if (uid == AID_SYSTEM) name = "system";
    else if (uid == AID_SHELL)  name = "shell";

    if (name)
        snprintf(ctx->caller_name, sizeof(ctx->caller_name), "%s", name);
    else
        snprintf(ctx->caller_name, sizeof(ctx->caller_name), "%u",
                 (unsigned)uid);
    return 0;
}

/* ----------------------------------------------------------------------- */
/* Identity switch + exec                                                   */
/* ----------------------------------------------------------------------- */

int su_exec(struct su_context *ctx)
{
    gid_t gid = ctx->req.target_gid;
    uid_t uid = ctx->req.target_uid;

    if (setgroups(0, NULL) != 0 && getuid() == 0)
        return -1;
    if (setgid(gid) != 0)
        return -1;
    if (setuid(uid) != 0)
        return -1;

    const char *shell = ctx->req.shell[0] ? ctx->req.shell : "/system/bin/sh";

    if (ctx->req.login_shell)
        setenv("HOME", uid == AID_ROOT ? "/root" : "/data", 1);
    setenv("SHELL", shell, 1);

    char arg0[260];
    snprintf(arg0, sizeof(arg0), "%s%s",
             ctx->req.login_shell ? "-" : "", shell);

    if (ctx->req.command[0])
        execl(shell, arg0, "-c", ctx->req.command, (char *)NULL);
    else
        execl(shell, arg0, (char *)NULL);

    /* execl only returns on failure. */
    fprintf(stderr, "su: cannot exec %s: %s\n", shell, strerror(errno));
    return -1;
}

/* ----------------------------------------------------------------------- */
/* Daemon: authenticate callers via SCM_CREDENTIALS                         */
/* ----------------------------------------------------------------------- */

static int recv_request(int conn, struct su_request *req, struct ucred *cred)
{
    struct msghdr msg;
    struct iovec iov;
    char cbuf[CMSG_SPACE(sizeof(struct ucred))];

    memset(&msg, 0, sizeof(msg));
    iov.iov_base = req;
    iov.iov_len  = sizeof(*req);
    msg.msg_iov    = &iov;
    msg.msg_iovlen = 1;
    msg.msg_control    = cbuf;
    msg.msg_controllen = sizeof(cbuf);

    ssize_t n = recvmsg(conn, &msg, 0);
    if (n != (ssize_t)sizeof(*req))
        return -1;

    struct cmsghdr *c = CMSG_FIRSTHDR(&msg);
    if (!c || c->cmsg_level != SOL_SOCKET || c->cmsg_type != SCM_CREDENTIALS)
        return -1;

    memcpy(cred, CMSG_DATA(c), sizeof(*cred));
    return 0;
}

static void serve_one(int conn)
{
    struct su_context ctx;
    struct ucred cred;

    memset(&ctx, 0, sizeof(ctx));
    ctx.log_fd = -1;

    if (recv_request(conn, &ctx.req, &cred) != 0) {
        close(conn);
        return;
    }

    /* Trust the kernel-supplied credentials, never the client's claim. */
    ctx.req.caller_uid = cred.uid;
    ctx.req.caller_gid = cred.gid;
    ctx.req.caller_pid = cred.pid;
    ctx.req.command[SU_MAX_CMD - 1] = '\0';
    ctx.req.shell[sizeof(ctx.req.shell) - 1] = '\0';

    su_resolve_caller(&ctx);
    int decision = su_check_access(&ctx);
    su_log_access(&ctx, decision == SU_ALLOW);

    char reply = (decision == SU_ALLOW) ? 'A' : 'D';
    if (write(conn, &reply, 1) != 1 || decision != SU_ALLOW) {
        close(conn);
        return;
    }

    pid_t pid = fork();
    if (pid == 0) {
        su_exec(&ctx);
        _exit(127);
    }
    if (pid > 0) {
        int status = 0;
        waitpid(pid, &status, 0);
    }
    close(conn);
}

int su_daemon_main(void)
{
    if (getuid() != AID_ROOT) {
        fprintf(stderr, "su --daemon: must run as root\n");
        return 1;
    }

    int srv = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (srv < 0) {
        perror("su: socket");
        return 1;
    }

    int on = 1;
    setsockopt(srv, SOL_SOCKET, SO_PASSCRED, &on, sizeof(on));

    struct sockaddr_un addr;
    memset(&addr, 0, sizeof(addr));
    addr.sun_family = AF_UNIX;
    snprintf(addr.sun_path, sizeof(addr.sun_path), "%s", SU_SOCKET_PATH);
    unlink(SU_SOCKET_PATH);

    if (bind(srv, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        perror("su: bind");
        close(srv);
        return 1;
    }
    chmod(SU_SOCKET_PATH, 0666);

    if (listen(srv, 8) != 0) {
        perror("su: listen");
        close(srv);
        return 1;
    }

    for (;;) {
        int conn = accept(srv, NULL, NULL);
        if (conn < 0) {
            if (errno == EINTR)
                continue;
            break;
        }
        int con = 1;
        setsockopt(conn, SOL_SOCKET, SO_PASSCRED, &con, sizeof(con));
        serve_one(conn);
    }

    close(srv);
    return 0;
}

/* ----------------------------------------------------------------------- */
/* Client                                                                   */
/* ----------------------------------------------------------------------- */

static int try_daemon(struct su_request *req)
{
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0)
        return -1;

    int on = 1;
    setsockopt(fd, SOL_SOCKET, SO_PASSCRED, &on, sizeof(on));

    struct sockaddr_un addr;
    memset(&addr, 0, sizeof(addr));
    addr.sun_family = AF_UNIX;
    snprintf(addr.sun_path, sizeof(addr.sun_path), "%s", SU_SOCKET_PATH);

    if (connect(fd, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        close(fd);
        return -1;
    }

    struct msghdr msg;
    struct iovec iov;
    char cbuf[CMSG_SPACE(sizeof(struct ucred))];
    struct ucred cred = { .pid = getpid(), .uid = getuid(), .gid = getgid() };

    memset(&msg, 0, sizeof(msg));
    iov.iov_base = req;
    iov.iov_len  = sizeof(*req);
    msg.msg_iov    = &iov;
    msg.msg_iovlen = 1;
    msg.msg_control    = cbuf;
    msg.msg_controllen = sizeof(cbuf);

    struct cmsghdr *c = CMSG_FIRSTHDR(&msg);
    c->cmsg_level = SOL_SOCKET;
    c->cmsg_type  = SCM_CREDENTIALS;
    c->cmsg_len   = CMSG_LEN(sizeof(cred));
    memcpy(CMSG_DATA(c), &cred, sizeof(cred));
    msg.msg_controllen = c->cmsg_len;

    if (sendmsg(fd, &msg, 0) != (ssize_t)sizeof(*req)) {
        close(fd);
        return -1;
    }

    char reply = 'D';
    if (read(fd, &reply, 1) != 1 || reply != 'A') {
        close(fd);
        return 1;        /* reached the daemon; it denied us */
    }
    /* The daemon runs the shell on its side; wait for it to finish. */
    char drain;
    while (read(fd, &drain, 1) > 0)
        ;
    close(fd);
    return 0;
}

static void usage(const char *p)
{
    fprintf(stderr,
            "EarthOS su %s\n"
            "usage: %s [OPTIONS] [UID] [-c COMMAND]\n"
            "  -c, --command CMD   run CMD with the target shell\n"
            "  -, -l, --login      start a login shell\n"
            "  -p, --preserve-env  keep the caller environment\n"
            "      --daemon        run the root authentication daemon\n"
            "  -v, --version       print version and exit\n"
            "  -h, --help          show this help\n",
            SU_VERSION, p);
}

int main(int argc, char **argv)
{
    struct su_context ctx;
    memset(&ctx, 0, sizeof(ctx));
    ctx.log_fd = -1;
    ctx.req.target_uid = AID_ROOT;
    ctx.req.target_gid = AID_ROOT;
    snprintf(ctx.req.shell, sizeof(ctx.req.shell), "%s", "/system/bin/sh");

    for (int i = 1; i < argc; i++) {
        const char *a = argv[i];
        if (!strcmp(a, "--daemon")) {
            return su_daemon_main();
        } else if (!strcmp(a, "-v") || !strcmp(a, "--version")) {
            printf("%s\n", SU_VERSION);
            return 0;
        } else if (!strcmp(a, "-h") || !strcmp(a, "--help")) {
            usage(argv[0]);
            return 0;
        } else if (!strcmp(a, "-") || !strcmp(a, "-l") || !strcmp(a, "--login")) {
            ctx.req.login_shell = 1;
        } else if (!strcmp(a, "-p") || !strcmp(a, "--preserve-env")) {
            ctx.req.preserve_env = 1;
        } else if (!strcmp(a, "-c") || !strcmp(a, "--command")) {
            if (i + 1 >= argc) {
                usage(argv[0]);
                return 2;
            }
            snprintf(ctx.req.command, sizeof(ctx.req.command), "%s", argv[++i]);
        } else if (a[0] != '-') {
            char *end = NULL;
            long v = strtol(a, &end, 10);
            if (end && *end == '\0' && v >= 0) {
                ctx.req.target_uid = (uid_t)v;
                ctx.req.target_gid = (gid_t)v;
            }
        } else {
            usage(argv[0]);
            return 2;
        }
    }

    /* Fill in who we are so the local path can decide and log. */
    ctx.req.caller_uid = getuid();
    ctx.req.caller_gid = getgid();
    ctx.req.caller_pid = getpid();
    su_resolve_caller(&ctx);

    /* Preferred path: hand the request to the root daemon. */
    int d = try_daemon(&ctx.req);
    if (d == 0)
        return 0;
    if (d == 1) {
        fprintf(stderr, "su: access denied for uid %u\n",
                (unsigned)ctx.req.caller_uid);
        return 1;
    }

    /* Fallback: no daemon. Only works when we already hold privilege. */
    int decision = su_check_access(&ctx);
    su_log_access(&ctx, decision == SU_ALLOW);
    if (decision != SU_ALLOW) {
        fprintf(stderr, "su: access denied for uid %u\n",
                (unsigned)ctx.req.caller_uid);
        return 1;
    }
    if (su_exec(&ctx) != 0)
        return 1;
    return 0;
}
