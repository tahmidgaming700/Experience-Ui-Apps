#include "net.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#define WPA_CONF "/tmp/harmony-wpa.conf"

/* Run argv (NULL-terminated) and return its exit code, or -1 if it could not
 * be started. stdout/stderr are left attached to the recovery's console. */
static int run(char *const argv[]) {
    pid_t pid = fork();
    if (pid < 0) return -1;
    if (pid == 0) {
        execvp(argv[0], argv);
        _exit(127); /* exec failed */
    }
    int status = 0;
    if (waitpid(pid, &status, 0) < 0) return -1;
    if (!WIFEXITED(status)) return -1;
    return WEXITSTATUS(status);
}

/* True if `tool` resolves on PATH (exit 0 from `command -v`). */
static int have_tool(const char *tool) {
    char *argv[] = {"sh", "-c", NULL, NULL};
    char buf[128];
    snprintf(buf, sizeof buf, "command -v %s >/dev/null 2>&1", tool);
    argv[2] = buf;
    return run(argv) == 0;
}

int net_offline(void) {
    const char *f = getenv("HARMONY_NET_OFFLINE");
    if (f && f[0] && strcmp(f, "0") != 0) return 1;
    /* No way to transfer anything without a downloader: treat as offline. */
    if (!have_tool("curl") && !have_tool("wget")) return 1;
    return 0;
}

int net_usb_tether(void) {
    if (net_offline()) return NET_UNAVAILABLE;
    char *up[] = {"ip", "link", "set", "usb0", "up", NULL};
    if (run(up) != 0) return NET_IFACE_FAILED;
    char *dhcp[] = {"udhcpc", "-i", "usb0", "-n", "-q", NULL};
    if (run(dhcp) != 0) return NET_IFACE_FAILED;
    return NET_OK;
}

int net_wifi_connect(const char *ssid, const char *psk) {
    if (net_offline()) return NET_UNAVAILABLE;
    if (!ssid || !ssid[0]) return NET_AUTH_FAILED;

    FILE *f = fopen(WPA_CONF, "w");
    if (!f) return NET_IFACE_FAILED;
    fprintf(f, "network={\n\tssid=\"%s\"\n", ssid);
    if (psk && psk[0])
        fprintf(f, "\tpsk=\"%s\"\n", psk);
    else
        fprintf(f, "\tkey_mgmt=NONE\n");
    fprintf(f, "}\n");
    fclose(f);

    char *up[] = {"ip", "link", "set", "wlan0", "up", NULL};
    if (run(up) != 0) return NET_IFACE_FAILED;
    char *wpa[] = {"wpa_supplicant", "-B", "-i", "wlan0", "-c", WPA_CONF, NULL};
    if (run(wpa) != 0) return NET_AUTH_FAILED;
    char *dhcp[] = {"udhcpc", "-i", "wlan0", "-n", "-q", NULL};
    if (run(dhcp) != 0) return NET_IFACE_FAILED;
    return NET_OK;
}

int net_bring_up(const char *wifi_ssid, const char *wifi_psk) {
    if (net_offline()) return NET_UNAVAILABLE;
    if (net_usb_tether() == NET_OK) return NET_OK;
    if (wifi_ssid && wifi_ssid[0])
        return net_wifi_connect(wifi_ssid, wifi_psk);
    return NET_IFACE_FAILED;
}

int net_download(const char *url, const char *dest) {
    if (!url || !url[0] || !dest || !dest[0]) return NET_DOWNLOAD_FAILED;
    if (net_offline()) return NET_UNAVAILABLE;

    int rc;
    if (have_tool("curl")) {
        char *argv[] = {"curl", "-fsSL", "--retry", "3", "-o",
                        (char *)dest,     (char *)url, NULL};
        rc = run(argv);
    } else {
        char *argv[] = {"wget", "-q", "-O", (char *)dest, (char *)url, NULL};
        rc = run(argv);
    }

    if (rc != 0) {
        unlink(dest); /* never leave a half-written file behind */
        return NET_DOWNLOAD_FAILED;
    }
    struct stat st;
    if (stat(dest, &st) != 0 || st.st_size == 0) {
        unlink(dest);
        return NET_DOWNLOAD_FAILED;
    }
    return NET_OK;
}
