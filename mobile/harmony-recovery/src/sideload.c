#include "sideload.h"

#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define SIDELOAD_MOUNT "/sideload"
#define SIDELOAD_PACKAGE SIDELOAD_MOUNT "/package.zip"
#define GADGET "/sys/class/android_usb/android0"

/* Write a one-line value into a sysfs/configfs node. */
static int sysfs_write(const char *path, const char *value) {
    int fd = open(path, O_WRONLY);
    if (fd < 0) return -1;
    ssize_t n = write(fd, value, strlen(value));
    close(fd);
    return n == (ssize_t)strlen(value) ? 0 : -1;
}

int sideload_configure_gadget(void) {
    /* Legacy android_usb path first; many recovery kernels still expose it. */
    if (sysfs_write(GADGET "/enable", "0") == 0) {
        sysfs_write(GADGET "/idVendor", "18d1");    /* generic adb vendor */
        sysfs_write(GADGET "/idProduct", "d001");
        sysfs_write(GADGET "/functions", "adb");
        sysfs_write(GADGET "/iManufacturer", "Harmony");
        sysfs_write(GADGET "/iProduct", "Recovery");
        return sysfs_write(GADGET "/enable", "1");
    }
    /* configfs gadget fallback. */
    if (access("/config/usb_gadget", F_OK) == 0) {
        sysfs_write("/config/usb_gadget/g1/UDC", "");
        return sysfs_write("/config/usb_gadget/g1/functions/ffs.adb/../../UDC",
                           "");
    }
    return -1;
}

int sideload_receive(char *out_path, int out_len) {
    mkdir(SIDELOAD_MOUNT, 0755);
    if (sideload_configure_gadget() != 0) {
        /* Carry on anyway: adbd itself may own the gadget on some kernels. */
    }

    /* adbd in sideload mode serves a single package into the virtual mount. */
    setenv("ADB_SIDELOAD", "1", 1);
    int rc = system("adbd &");
    (void)rc;

    /* Wait for the host to finish the transfer (adbd creates the package). */
    for (int waited = 0; waited < 3600; waited++) {
        struct stat st;
        if (stat(SIDELOAD_PACKAGE, &st) == 0 && st.st_size > 0) {
            snprintf(out_path, out_len, "%s", SIDELOAD_PACKAGE);
            return 0;
        }
        if (access(SIDELOAD_MOUNT "/cancel", F_OK) == 0) return 1;
        sleep(1);
    }
    return -1;
}
