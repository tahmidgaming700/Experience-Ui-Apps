/*
 * EarthOS su - superuser (root) client/daemon for Android ROMs.
 *
 * Clean-room implementation. Compile-only; never tested on a device.
 *
 * Model: a root daemon (started by init as "su --daemon") listens on a
 * unix socket and authenticates callers with SO_PASSCRED/SCM_CREDENTIALS
 * (the kernel fills in the real uid/gid/pid, so a caller cannot forge it).
 * The short-lived "su" client connects, hands over its request, and the
 * daemon forks a child that drops to the requested identity and execs the
 * shell. When no daemon is reachable the client falls back to doing the
 * identity switch itself (useful for a root-owned adb shell).
 */
#ifndef EARTHOS_SU_H
#define EARTHOS_SU_H

#include <sys/types.h>

#define SU_VERSION        "2.0"
#define SU_VERSION_CODE   2

#define SU_LOG_PATH       "/data/adb/su/su.log"
#define SU_CONF_PATH      "/data/adb/su/su.conf"
#define SU_SOCKET_PATH    "/dev/socket/earthos_su"

/* Android application id (AID) ranges we reason about. */
#define AID_ROOT          0
#define AID_SYSTEM        1000
#define AID_SHELL         2000
#define AID_APP_START     10000
#define AID_APP_END       19999
#define AID_ISOLATED_START 99000
#define AID_ISOLATED_END   99999
/* Legacy alias kept so older references still resolve. */
#define AID_ISOLATED      AID_ISOLATED_START

/* Access decisions. */
#define SU_ALLOW          0
#define SU_DENY           1
#define SU_PROMPT         2

#define MAX_LOG_SIZE      (1024 * 1024)
#define SU_MAX_CMD        4096

/* Supported ROM targets (see *.conf and install-su.sh).
 * SU integrates into every EarthOS-supported ROM, not just the Pixel
 * family: EarthOS Mobile and Altura OS Mobile are first-class targets. */
enum su_rom {
    SU_ROM_UNKNOWN = 0,
    SU_ROM_PIXELOS12,
    SU_ROM_PIXELOS13,
    SU_ROM_PIXELEXPERIENCE12,
    SU_ROM_PIXELEXPERIENCE13,
    SU_ROM_EARTHOS_MOBILE,
    SU_ROM_ALTURA_MOBILE
};

struct su_request {
    uid_t  caller_uid;
    gid_t  caller_gid;
    pid_t  caller_pid;
    uid_t  target_uid;
    gid_t  target_gid;
    int    preserve_env;
    int    login_shell;
    char   shell[256];
    char   command[SU_MAX_CMD];
};

struct su_context {
    struct su_request req;
    int  access;
    int  log_fd;
    char caller_name[256];
};

/* Core logic (shared by client fallback and daemon). */
int  su_check_access(struct su_context *ctx);
void su_log_access(struct su_context *ctx, int granted);
int  su_resolve_caller(struct su_context *ctx);
int  su_exec(struct su_context *ctx);

/* Daemon entry point ("su --daemon"). */
int  su_daemon_main(void);

#endif /* EARTHOS_SU_H */
