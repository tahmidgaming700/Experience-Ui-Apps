# EarthOS su - build a static aarch64 superuser binary.
# Override CROSS= to use a different toolchain prefix.
CROSS   ?= aarch64-linux-gnu-
CC      := $(CROSS)gcc
CFLAGS  ?= -O2 -Wall -Wextra -Werror -std=c11
LDFLAGS ?= -static

TARGET  = su
SRC     = su.c
HDR     = su.h

.PHONY: all clean install check

all: $(TARGET)

$(TARGET): $(SRC) $(HDR)
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ $(SRC)

clean:
	rm -f $(TARGET)

# Install to a staged root (DESTDIR). 06755 = setuid+setgid, rwsr-sr-x.
install: $(TARGET)
	install -Dm 6755 $(TARGET) $(DESTDIR)/system/xbin/su
	install -dm 0700 $(DESTDIR)/data/adb/su
	@echo "su installed to $(DESTDIR)/system/xbin/su"

check: $(TARGET)
	file $(TARGET) | grep -q "ELF 64-bit.*aarch64"
	file $(TARGET) | grep -q "statically linked"
	@echo "PASS: $(TARGET) is a static aarch64 binary"
