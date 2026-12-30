#ifndef HARMONY_SIDELOAD_H
#define HARMONY_SIDELOAD_H

/* Bring up the USB gadget in adb mode and start adbd, then wait for the host to
 * push a package with `adb sideload <zip>`. On success out_path holds the
 * received package path (served from the sideload virtual mount). Returns 0 on
 * success, -1 on error, 1 if the user cancelled. */
int sideload_receive(char *out_path, int out_len);

/* Configure the USB gadget for adb only (functionfs). Exposed for testing the
 * gadget path independently. Returns 0 on success. */
int sideload_configure_gadget(void);

#endif
