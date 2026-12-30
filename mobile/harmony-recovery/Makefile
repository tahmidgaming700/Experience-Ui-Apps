# Harmony Recovery + Harmony Internet Recovery — static aarch64 builds.
# Not TWRP-derived. Compile-only; never boot-tested on a device.

CROSS   ?= aarch64-linux-gnu-
CC      := $(CROSS)gcc
CFLAGS  := -std=c11 -O2 -Wall -Wextra -D_GNU_SOURCE \
	-ffunction-sections -fdata-sections
LDFLAGS := -static -Wl,--gc-sections

SRCDIR  := src
BUILD   := build
BIN         := $(BUILD)/harmony-recovery
INETREC_BIN := $(BUILD)/harmony-inetrec
RINIT       := $(BUILD)/rinit

# Shared engine: UI, device profiles, the signature verifier, the signed ZIP
# installer and partition flasher, backup/restore. Both binaries link these.
ENGINE_SRCS := \
	$(SRCDIR)/framebuffer.c \
	$(SRCDIR)/font8x16.c \
	$(SRCDIR)/input.c \
	$(SRCDIR)/theme.c \
	$(SRCDIR)/ui.c \
	$(SRCDIR)/volumes.c \
	$(SRCDIR)/package.c \
	$(SRCDIR)/verify.c \
	$(SRCDIR)/flash.c \
	$(SRCDIR)/devices.c \
	$(SRCDIR)/sideload.c \
	$(SRCDIR)/snapshot.c \
	$(SRCDIR)/sha256.c

# harmony-recovery: engine + on-disk recovery entry point + OTA command reader.
RECOVERY_SRCS := $(SRCDIR)/recovery_main.c $(SRCDIR)/command.c

# harmony-inetrec: engine + network layer + online OS catalog + its entry point.
INETREC_SRCS := \
	$(SRCDIR)/inetrec_main.c \
	$(SRCDIR)/net.c \
	$(SRCDIR)/online.c

ENGINE_OBJS   := $(patsubst $(SRCDIR)/%.c,$(BUILD)/%.o,$(ENGINE_SRCS))
RECOVERY_OBJS := $(patsubst $(SRCDIR)/%.c,$(BUILD)/%.o,$(RECOVERY_SRCS))
INETREC_OBJS  := $(patsubst $(SRCDIR)/%.c,$(BUILD)/%.o,$(INETREC_SRCS))

.PHONY: all recovery inetrec rinit clean
all: $(BIN) $(INETREC_BIN) $(RINIT)
recovery: $(BIN)
inetrec: $(INETREC_BIN)
rinit: $(RINIT)

# Alias so `make harmony-inetrec` works as named.
.PHONY: harmony-recovery harmony-inetrec
harmony-recovery: $(BIN)
harmony-inetrec: $(INETREC_BIN)

$(BUILD):
	mkdir -p $(BUILD)

$(BUILD)/%.o: $(SRCDIR)/%.c | $(BUILD)
	$(CC) $(CFLAGS) -c $< -o $@

$(BIN): $(ENGINE_OBJS) $(RECOVERY_OBJS)
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ $^

$(INETREC_BIN): $(ENGINE_OBJS) $(INETREC_OBJS)
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ $^

# Minimal static PID-1 init for the recovery ramdisk (standalone, no engine).
$(RINIT): $(SRCDIR)/rinit.c | $(BUILD)
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ $<

clean:
	rm -rf $(BUILD)
