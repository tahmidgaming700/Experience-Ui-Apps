#ifndef EARTHOS_SU_H
#define EARTHOS_SU_H

#include <sys/types.h>

#define SU_VERSION        "1.0"
#define SU_VERSION_CODE   1

#define SU_LOG_PATH       "/data/su/su.log"
#define SU_CONF_PATH      "/data/su/su.conf"
#define SU_SOCKET_PATH    "/dev/socket/su_daemon"

#define AID_ROOT          0
#define AID_SYSTEM        1000
#define AID_SHELL         2000
#define AID_APP_START     10000
#define AID_APP_END       19999
#define AID_ISOLATED      99000

#define SU_ALLOW          0
#define SU_DENY           1
#define SU_PROMPT         2

#define MAX_LOG_SIZE      (1024 * 1024)

struct su_request {
    uid_t caller_uid;
    gid_t caller_gid;
    pid_t caller_pid;
    uid_t target_uid;
    gid_t target_gid;
    const char *command;
    const char *shell;
    int preserve_env;
    int login_shell;
};

struct su_context {
    struct su_request req;
    int access;
    int log_fd;
    char caller_name[256];
};

int  su_check_access(struct su_context *ctx);
void su_log_access(struct su_context *ctx, int granted);
int  su_resolve_caller(struct su_context *ctx);
int  su_exec(struct su_context *ctx);

#endif
