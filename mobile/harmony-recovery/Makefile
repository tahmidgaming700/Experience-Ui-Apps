# Harmony Recovery — static aarch64 build.
# Not TWRP-derived. Compile-only; never boot-tested on a device.

CROSS   ?= aarch64-linux-gnu-
CC      := $(CROSS)gcc
CFLAGS  := -std=c11 -O2 -Wall -Wextra -D_GNU_SOURCE \
	-ffunction-sections -fdata-sections
LDFLAGS := -static -Wl,--gc-sections

SRCDIR  := src
BUILD   := build
BIN     := $(BUILD)/harmony-recovery

SRCS := \
	$(SRCDIR)/recovery_main.c \
	$(SRCDIR)/framebuffer.c \
	$(SRCDIR)/font8x16.c \
	$(SRCDIR)/input.c \
	$(SRCDIR)/ui.c \
	$(SRCDIR)/volumes.c \
	$(SRCDIR)/package.c \
	$(SRCDIR)/sideload.c \
	$(SRCDIR)/snapshot.c \
	$(SRCDIR)/sha256.c

OBJS := $(patsubst $(SRCDIR)/%.c,$(BUILD)/%.o,$(SRCS))

.PHONY: all clean
all: $(BIN)

$(BUILD):
	mkdir -p $(BUILD)

$(BUILD)/%.o: $(SRCDIR)/%.c | $(BUILD)
	$(CC) $(CFLAGS) -c $< -o $@

$(BIN): $(OBJS)
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ $(OBJS)

clean:
	rm -rf $(BUILD)
