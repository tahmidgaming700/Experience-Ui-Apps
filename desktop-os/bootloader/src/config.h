#ifndef HARMONY_BOOT_CONFIG_H
#define HARMONY_BOOT_CONFIG_H

#include <efi.h>

#define HARMONY_VERSION       L"1.0"
#define CONFIG_PATH           L"\\EFI\\harmony\\boot.cfg"
#define MAX_ENTRIES           16
#define MAX_TITLE_LEN         128
#define MAX_PATH_LEN          256
#define MAX_CMDLINE_LEN       1024
#define MAX_LINE_LEN          2048
#define DEFAULT_TIMEOUT       5

#define COLOR_BG_TOP          0x000A1628
#define COLOR_BG_BOTTOM       0x001A2A4A
#define COLOR_HIGHLIGHT       0x00305888
#define COLOR_TEXT_NORMAL      0x00C8D0DC
#define COLOR_TEXT_BRIGHT      0x00FFFFFF
#define COLOR_TEXT_DIM         0x00707888
#define COLOR_ACCENT           0x004A90D9
#define COLOR_ERROR            0x00FF4444

typedef enum {
    ENTRY_KERNEL,
    ENTRY_CHAINLOAD,
    ENTRY_REBOOT,
    ENTRY_SHUTDOWN,
    ENTRY_FIRMWARE
} EntryType;

typedef struct {
    CHAR16  title[MAX_TITLE_LEN];
    CHAR16  kernel[MAX_PATH_LEN];
    CHAR16  initrd[MAX_PATH_LEN];
    CHAR16  cmdline[MAX_CMDLINE_LEN];
    CHAR16  chainload[MAX_PATH_LEN];
    EntryType type;
} BootEntry;

typedef struct {
    UINTN       timeout;
    UINTN       default_entry;
    UINTN       entry_count;
    BootEntry   entries[MAX_ENTRIES];
} BootConfig;

#endif
