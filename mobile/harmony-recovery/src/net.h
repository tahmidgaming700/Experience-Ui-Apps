#ifndef HARMONY_NET_H
#define HARMONY_NET_H

/* Harmony Internet Recovery — network bring-up and download orchestration.
 *
 * This module does NOT implement TCP, DHCP or TLS itself. It orchestrates the
 * small static tools carried on the recovery ramdisk (busybox ip/udhcpc,
 * wpa_supplicant, curl) by fork/exec and checks their exit status. That keeps
 * the recovery binary small and the crypto/TLS surface in battle-tested tools.
 *
 * Transport options, in the order the online flow tries them:
 *   1. USB tether  — the phone's usb0 brought up against a host sharing its
 *                    connection (the usual bench setup; no Wi-Fi driver needed).
 *   2. Wi-Fi       — wlan0 via wpa_supplicant + udhcpc, when credentials exist.
 *
 * Compile-only: never run on a device. A headless/offline fallback (set
 * HARMONY_NET_OFFLINE=1, or missing tools) makes every call a no-op that
 * reports "unavailable", so the binary runs in CI without a network.
 */

enum {
    NET_OK = 0,
    NET_UNAVAILABLE = -1, /* offline fallback or tool missing */
    NET_IFACE_FAILED = -2,/* could not bring the interface up / get an address */
    NET_AUTH_FAILED = -3, /* wpa_supplicant association failed */
    NET_DOWNLOAD_FAILED = -4 /* the downloader exited non-zero */
};

/* True when the recovery is offline (CI / bench without a link): the
 * HARMONY_NET_OFFLINE env var is set, or the orchestrated tools are absent. */
int net_offline(void);

/* Bring up a USB-tether link on usb0 (ip link up + udhcpc). */
int net_usb_tether(void);

/* Bring up Wi-Fi on wlan0: write a wpa_supplicant config for (ssid, psk),
 * associate, then udhcpc for an address. psk may be NULL for an open network. */
int net_wifi_connect(const char *ssid, const char *psk);

/* Try USB tether first, then Wi-Fi if ssid is non-NULL. Returns NET_OK on the
 * first transport that comes up. */
int net_bring_up(const char *wifi_ssid, const char *wifi_psk);

/* Download url to dest with the bundled curl (fallback wget). Returns NET_OK
 * only when the tool exits 0 and dest is non-empty. Never partially "succeeds":
 * a failed transfer leaves NET_DOWNLOAD_FAILED and dest is removed. */
int net_download(const char *url, const char *dest);

#endif
