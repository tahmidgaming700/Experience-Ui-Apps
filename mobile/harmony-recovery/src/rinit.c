/* Harmony Recovery minimal init (PID 1) for the recovery ramdisk.
 *
 * Mounts the pseudo-filesystems and execs the recovery binary at /sbin/recovery
 * (pack-ramdisk.sh symlinks the chosen binary there). devtmpfs populates /dev
 * (fb0 and the input nodes) so no ueventd is needed for the framebuffer UI.
 *
 * This is the only init the ramdisk needs; init.rc is carried for reference.
 * Compile-only; never booted on a device (boot_tested=false).
 */
#include <stdio.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <unistd.h>

static void mnt(const char *dir, const char *src, const char *type) {
    mkdir(dir, 0755);
    mount(src, dir, type, 0, NULL);
}

int main(void) {
    mnt("/proc", "proc", "proc");
    mnt("/sys", "sysfs", "sysfs");
    mnt("/dev", "devtmpfs", "devtmpfs");
    mkdir("/tmp", 0770);
    mount("tmpfs", "/tmp", "tmpfs", 0, NULL);
    mkdir("/sideload", 0755);

    char *const argv[] = {"/sbin/recovery", NULL};
    char *const envp[] = {"PATH=/sbin:/system/bin", NULL};
    execve("/sbin/recovery", argv, envp);

    /* PID 1 must never return (the kernel panics if it does). */
    perror("harmony-rinit: exec /sbin/recovery failed");
    for (;;) pause();
    return 1;
}
