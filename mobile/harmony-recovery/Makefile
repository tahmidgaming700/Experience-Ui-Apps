CROSS   ?= aarch64-linux-gnu-
CC       = $(CROSS)gcc
STRIP    = $(CROSS)strip

CFLAGS   = -Wall -Wextra -O2 -std=c11 -D_GNU_SOURCE -Wno-format-truncation -Wno-unused-function
LDFLAGS  = -static

SRC_DIR  = src
BUILD    = build
BIN      = $(BUILD)/harmony-recovery

SOURCES  = $(SRC_DIR)/recovery_main.c \
           $(SRC_DIR)/graphics.c      \
           $(SRC_DIR)/touch.c         \
           $(SRC_DIR)/partition.c     \
           $(SRC_DIR)/installer.c     \
           $(SRC_DIR)/adb_sideload.c  \
           $(SRC_DIR)/backup.c

HEADERS  = $(SRC_DIR)/graphics.h      \
           $(SRC_DIR)/touch.h         \
           $(SRC_DIR)/partition.h     \
           $(SRC_DIR)/installer.h     \
           $(SRC_DIR)/adb_sideload.h  \
           $(SRC_DIR)/backup.h

.PHONY: all clean install

all: $(BIN)

$(BIN): $(SOURCES) $(HEADERS)
	mkdir -p $(BUILD)
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ $(SOURCES) -lm
	$(STRIP) $@

clean:
	rm -rf $(BUILD)

install: $(BIN)
	install -Dm755 $(BIN) $(DESTDIR)/sbin/recovery
	install -Dm644 init.rc $(DESTDIR)/init.rc
	install -Dm644 fstab.harmony $(DESTDIR)/etc/recovery.fstab
