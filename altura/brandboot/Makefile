# Altura OS brand-aware glass boot splash.
#
#   make                 build build/altura-brandglass and the theme's static pictures
#   make install         install into $(DESTDIR) (/usr/libexec, /usr/share, /usr/lib/systemd)
#   make check           compile with -Werror (and with ASan/UBSan) and run the tests offline
#
# STATIC=1 links altura-brandglass statically (it then runs in any initramfs regardless of the
# C library of the machine that built it).

CC ?= gcc
CFLAGS ?= -O2
STATIC ?= 0
PYTHON ?= python3
DESTDIR ?=
BUILD ?= build
BRANDING ?= ../branding
MARK := $(BRANDING)/altura-mark-512.png

THEME_DIR := /usr/share/plymouth/themes/altura-glass
LIBEXEC := /usr/libexec/altura
SHARE := /usr/share/altura/brandboot
UNIT_DIR := /usr/lib/systemd/system
POLKIT_DIR := /usr/share/polkit-1/actions
IRFS := /usr/share/initramfs-tools

WARN := -std=c11 -Wall -Wextra -Werror
LDLIBS := -lm
ifeq ($(STATIC),1)
LDSTATIC := -static
endif

BIN := $(BUILD)/altura-brandglass
STATIC_STAMP := $(BUILD)/static/.done

.PHONY: all install check clean

all: $(BIN) $(STATIC_STAMP)

$(BIN): src/altura-brandglass.c
	mkdir -p $(BUILD)
	$(CC) $(WARN) $(CFLAGS) $(CPPFLAGS) $(LDFLAGS) $(LDSTATIC) -o $@ $< $(LDLIBS)

# Static copies of the pictures, used by the theme only when /run/altura/plymouth is missing:
# rendered by the same program with the Altura OS mark, 1280x720, 12 sheen frames.
$(STATIC_STAMP): $(BIN) $(MARK)
	rm -rf $(BUILD)/static $(BUILD)/static-out
	mkdir -p $(BUILD)/static-out
	$(BIN) --quiet --no-bgrt --no-user-logo --no-name --bgrt-dir /nonexistent --dmi-dir /nonexistent --drm-dir /nonexistent \
		--fb-dir /nonexistent --fallback $(MARK) --width 1280 --height 720 --frames 12 \
		--out-dir $(BUILD)/static-out
	mv $(BUILD)/static-out/plymouth $(BUILD)/static
	rm -f $(BUILD)/static/label.txt
	rm -rf $(BUILD)/static-out
	touch $@

install: all
	install -d $(DESTDIR)$(LIBEXEC) $(DESTDIR)$(SHARE) $(DESTDIR)$(THEME_DIR)/static \
		$(DESTDIR)$(UNIT_DIR) $(DESTDIR)$(IRFS)/hooks $(DESTDIR)$(IRFS)/scripts/init-top \
		$(DESTDIR)$(IRFS)/scripts/init-premount $(DESTDIR)/usr/share/doc/altura-brandboot $(DESTDIR)$(POLKIT_DIR)
	install -m 0755 $(BIN) $(DESTDIR)$(LIBEXEC)/altura-brandglass
	install -m 0755 libexec/altura-splash-label $(DESTDIR)$(LIBEXEC)/altura-splash-label
	install -m 0755 libexec/altura-set-boot-logo $(DESTDIR)$(LIBEXEC)/altura-set-boot-logo
	install -m 0644 data/org.altura.bootlogo.policy $(DESTDIR)$(POLKIT_DIR)/org.altura.bootlogo.policy
	install -m 0644 $(MARK) $(DESTDIR)$(SHARE)/altura-mark.png
	install -m 0755 install-hook.sh $(DESTDIR)$(SHARE)/install-hook.sh
	install -m 0644 plymouth/altura-glass.plymouth plymouth/altura-glass.script $(DESTDIR)$(THEME_DIR)/
	install -m 0644 $(BUILD)/static/*.png $(DESTDIR)$(THEME_DIR)/static/
	install -m 0644 systemd/altura-brandglass.service systemd/altura-splash-label.service $(DESTDIR)$(UNIT_DIR)/
	install -m 0755 initramfs/hooks/altura-brandglass $(DESTDIR)$(IRFS)/hooks/altura-brandglass
	install -m 0755 initramfs/scripts/init-top/altura-brandglass $(DESTDIR)$(IRFS)/scripts/init-top/altura-brandglass
	install -m 0755 initramfs/scripts/init-premount/altura-brandglass-label \
		$(DESTDIR)$(IRFS)/scripts/init-premount/altura-brandglass-label
	install -m 0644 README.md $(DESTDIR)/usr/share/doc/altura-brandboot/README.md

check:
	cd ../.. && $(PYTHON) -m unittest discover -s tests/altura -p 'test_brandboot*.py' -v

clean:
	rm -rf $(BUILD)
